"""Fail when a native library does not export exactly the functions on the export list.

The qpdf fork is built with -DQUESTPDF_LIMIT_EXPORTS=ON, so the library exports only the
functions listed in libqpdf/questpdf_exports.txt instead of the whole qpdf API. This check
fails when the library misses a listed function (the managed code could not call it), when it
exports anything else (the limit is not in effect), or when the managed code imports a
function that is not on the list.

Reads the ELF, Mach-O or PE file directly (Python standard library only), so the check does
not depend on the toolchain that built the library. Exits with status 1 and lists every
problem found.

usage: check-exports.py LIBRARY --exports-list FILE.txt [--managed FILE.cs ...]
"""
import argparse
import re
import struct
import sys


def read_exports_list(path):
    """The function names of the export list: one per line, # starts a comment line."""
    with open(path, encoding="utf-8") as f:
        lines = [line.strip() for line in f]
    return [line for line in lines if line and not line.startswith("#")]


def managed_imports(cs_file):
    """Names of the native functions that the managed code imports with [DllImport]."""
    with open(cs_file, encoding="utf-8") as f:
        source = f.read()
    return sorted(set(re.findall(r"static\s+extern\s+[\w\[\]]+\s+(\w+)\s*\(", source)))


def cstring(data, offset):
    return data[offset:data.index(b"\0", offset)].decode("ascii")


def elf_exports(data):
    """Defined, externally visible symbols of the dynamic symbol table (64-bit little-endian ELF)."""
    if data[4] != 2 or data[5] != 1:
        raise ValueError("only 64-bit little-endian ELF files are supported")
    section_offset, = struct.unpack_from("<Q", data, 0x28)
    section_size, section_count = struct.unpack_from("<HH", data, 0x3A)
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, section_offset + i * section_size)
                for i in range(section_count)]
    names = set()
    for _, section_type, _, _, offset, size, link, _, _, entry_size in sections:
        if section_type != 11:  # SHT_DYNSYM
            continue
        strings_offset = sections[link][4]
        for i in range(size // entry_size):
            name, info, other, section_index = struct.unpack_from("<IBBH", data, offset + i * entry_size)
            is_exported_binding = info >> 4 in (1, 2, 10)  # STB_GLOBAL, STB_WEAK, STB_GNU_UNIQUE
            is_visible = other & 3 in (0, 3)  # STV_DEFAULT, STV_PROTECTED
            # SHN_UNDEF: imported. SHN_ABS: the name of the symbol version, not a function.
            if is_exported_binding and is_visible and section_index not in (0, 0xFFF1):
                names.add(cstring(data, strings_offset + name))
    return names


def macho_exports(data):
    """Names in the export trie, which is what dlsym searches (64-bit Mach-O, one architecture)."""
    magic, = struct.unpack_from("<I", data, 0)
    if magic != 0xFEEDFACF:
        raise ValueError("only 64-bit Mach-O files with a single architecture are supported")
    command_count, = struct.unpack_from("<I", data, 16)
    offset = 32
    trie = None
    for _ in range(command_count):
        command, command_size = struct.unpack_from("<II", data, offset)
        if command == 0x80000033:  # LC_DYLD_EXPORTS_TRIE
            trie = struct.unpack_from("<II", data, offset + 8)
        elif command in (0x22, 0x80000022):  # LC_DYLD_INFO, LC_DYLD_INFO_ONLY
            trie = struct.unpack_from("<II", data, offset + 40)
        offset += command_size
    if trie is None:
        raise ValueError("no export trie")
    trie_offset, trie_size = trie
    if trie_size == 0:
        return set()

    def uleb(position):
        value = shift = 0
        while True:
            byte = data[position]
            position += 1
            value |= (byte & 0x7F) << shift
            shift += 7
            if not byte & 0x80:
                return value, position

    names = set()
    pending = [(0, "")]
    while pending:
        node, prefix = pending.pop()
        terminal_size, position = uleb(trie_offset + node)
        if terminal_size:
            names.add(prefix)
        position += terminal_size
        child_count = data[position]
        position += 1
        for _ in range(child_count):
            end = data.index(b"\0", position)
            edge = data[position:end].decode("ascii")
            child, position = uleb(end + 1)
            pending.append((child, prefix + edge))
    # C names carry a leading underscore in Mach-O
    return {name[1:] if name.startswith("_") else name for name in names}


def pe_exports(data):
    """Names of the export directory."""
    pe_offset, = struct.unpack_from("<I", data, 0x3C)
    if data[pe_offset:pe_offset + 4] != b"PE\0\0":
        raise ValueError("not a PE file (no PE signature)")
    coff = pe_offset + 4
    section_count, = struct.unpack_from("<H", data, coff + 2)
    optional_size, = struct.unpack_from("<H", data, coff + 16)
    optional = coff + 20
    magic, = struct.unpack_from("<H", data, optional)
    if magic not in (0x10B, 0x20B):
        raise ValueError(f"unknown optional header magic {magic:#x}")
    directories = optional + (112 if magic == 0x20B else 96)
    export_rva, _ = struct.unpack_from("<II", data, directories)
    if export_rva == 0:
        return set()

    sections = []
    for i in range(section_count):
        section = optional + optional_size + 40 * i
        virtual_size, virtual_address, raw_size, raw_pointer = struct.unpack_from("<IIII", data, section + 8)
        sections.append((virtual_address, max(virtual_size, raw_size), raw_pointer))

    def to_offset(rva):
        for virtual_address, size, raw_pointer in sections:
            if virtual_address <= rva < virtual_address + size:
                return raw_pointer + (rva - virtual_address)
        raise ValueError(f"RVA {rva:#x} is outside all sections")

    export = to_offset(export_rva)
    count, = struct.unpack_from("<I", data, export + 24)
    names_offset = to_offset(struct.unpack_from("<I", data, export + 32)[0])
    return {cstring(data, to_offset(struct.unpack_from("<I", data, names_offset + 4 * i)[0])) for i in range(count)}


def library_exports(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] == b"\x7fELF":
        return "ELF", elf_exports(data)
    if data[:2] == b"MZ":
        return "PE", pe_exports(data)
    if data[:4] in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"):
        return "Mach-O", macho_exports(data)
    raise ValueError("not an ELF, Mach-O or PE file")


def check(args):
    problems = []
    listed = read_exports_list(args.exports_list)
    if not listed:
        problems.append(f"{args.exports_list} lists no functions")
    duplicates = sorted({name for name in listed if listed.count(name) > 1})
    if duplicates:
        problems.append(f"listed more than once: {', '.join(duplicates)}")
    listed = set(listed)

    file_format, exported = library_exports(args.library)
    for name in sorted(listed - exported):
        problems.append(f"not exported: {name}")
    unexpected = sorted(exported - listed)
    for name in unexpected[:20]:
        problems.append(f"exported, but not on the list: {name}")
    if len(unexpected) > 20:
        problems.append(f"... and {len(unexpected) - 20} more exports that are not on the list")

    imported_count = 0
    for cs_file in args.managed:
        imported = managed_imports(cs_file)
        imported_count += len(imported)
        if not imported:
            problems.append(f"no [DllImport] functions found in {cs_file}")
        for name in imported:
            if name not in listed:
                problems.append(f"imported by {cs_file}, but not on the list: {name}")

    print(f"== {args.library}")
    print(f"   format: {file_format}")
    print(f"   exports: {len(exported)}; on the list: {len(listed)}; imported by the managed code: {imported_count}")
    for problem in problems:
        print(f"   FAIL: {problem}")
    print("   result: " + ("FAILED" if problems else "OK"))
    return not problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("library")
    parser.add_argument("--exports-list", required=True,
                        help="the export list of the qpdf fork (libqpdf/questpdf_exports.txt)")
    parser.add_argument("--managed", action="append", default=[],
                        help="C# file whose [DllImport] functions must be on the list; may be repeated")
    args = parser.parse_args()
    try:
        ok = check(args)
    except (OSError, ValueError, IndexError, struct.error) as error:
        print(f"== {args.library}\n   FAIL: cannot check the file: {error}")
        ok = False
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
