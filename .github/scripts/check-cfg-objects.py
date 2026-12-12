"""Report which COFF objects were compiled with Control Flow Guard.

A compiler that emits CFG metadata (/guard:cf for MSVC and clang-cl, -mguard=cf for MinGW clang)
sets bit 0x800 in the value of the object's @feat.00 symbol. This script reads object files
(.obj) and static libraries (.lib, .a) directly, with the Python standard library only.

Only objects that contain code are counted: an object without code makes no indirect calls.

usage: check-cfg-objects.py [--require-all] FILE...
  --require-all  exit with status 1 unless every object with code is compiled with CFG
"""
import argparse
import struct
import sys

FEAT_GUARD_CF = 0x800
SCN_CNT_CODE = 0x00000020
SCN_MEM_EXECUTE = 0x20000000
BIGOBJ_CLASS_ID = bytes.fromhex("c7a1bad1eebaa94baf20faf66aa4dcb8")


def coff_object_status(data):
    """Returns 'cfg', 'no-cfg', 'no-code' or 'skip' (import stub, bitcode, unknown format)."""
    if len(data) < 20:
        return "skip"
    sig1, sig2 = struct.unpack_from("<HH", data, 0)
    if sig1 == 0 and sig2 == 0xFFFF:
        version = struct.unpack_from("<H", data, 4)[0]
        if version >= 2 and data[12:28] == BIGOBJ_CLASS_ID:
            section_count, symtab, symbol_count = struct.unpack_from("<III", data, 44)
            section_offset, symbol_size, section_field = 56, 20, "<i"
        else:
            return "skip"  # short import object
    elif data[:4] == b"BC\xc0\xde":
        return "skip"  # LLVM bitcode
    else:
        section_count = struct.unpack_from("<H", data, 2)[0]
        symtab, symbol_count = struct.unpack_from("<II", data, 8)
        optional_size = struct.unpack_from("<H", data, 16)[0]
        section_offset, symbol_size, section_field = 20 + optional_size, 18, "<h"

    has_code = False
    for i in range(section_count):
        header = section_offset + 40 * i
        raw_size = struct.unpack_from("<I", data, header + 16)[0]
        characteristics = struct.unpack_from("<I", data, header + 36)[0]
        if raw_size and characteristics & (SCN_CNT_CODE | SCN_MEM_EXECUTE):
            has_code = True

    strings = symtab + symbol_size * symbol_count
    feat = None
    i = 0
    while i < symbol_count:
        entry = symtab + symbol_size * i
        raw_name = data[entry:entry + 8]
        if raw_name[:4] == b"\0\0\0\0":
            offset = struct.unpack_from("<I", raw_name, 4)[0]
            end = data.index(b"\0", strings + offset)
            name = data[strings + offset:end]
        else:
            name = raw_name.rstrip(b"\0")
        value = struct.unpack_from("<I", data, entry + 8)[0]
        aux_count = data[entry + symbol_size - 1]
        if name == b"@feat.00":
            feat = value
            break
        i += 1 + aux_count

    if not has_code:
        return "no-code"
    return "cfg" if feat is not None and feat & FEAT_GUARD_CF else "no-cfg"


def archive_members(data):
    """Yields (name, bytes) for each member of a GNU/MSVC or BSD 'ar' archive."""
    pos = 8
    long_names = b""
    while pos + 60 <= len(data):
        header = data[pos:pos + 60]
        name = header[:16].decode("ascii", "replace").rstrip()
        size = int(header[48:58].decode("ascii").strip())
        body_start = pos + 60
        body = data[body_start:body_start + size]
        if name.startswith("#1/"):  # BSD: the name follows the header
            name_length = int(name[3:])
            name, body = body[:name_length].rstrip(b"\0").decode("ascii", "replace"), body[name_length:]
        elif name == "//":
            long_names = body
            name = None
        elif name in ("/", "/SYM64/") or name.startswith("__.SYMDEF"):
            name = None  # symbol tables
        elif name.startswith("/") and name[1:].isdigit():
            offset = int(name[1:])
            end = min(i for i in (long_names.find(b"\0", offset), long_names.find(b"/\n", offset), len(long_names)) if i >= 0)
            name = long_names[offset:end].decode("ascii", "replace")
        else:
            name = name.rstrip("/")
        if name is not None:
            yield name, body
        pos = body_start + size + (size & 1)


def file_objects(path):
    with open(path, "rb") as f:
        data = f.read()
    if data.startswith(b"!<arch>\n"):
        yield from archive_members(data)
    else:
        yield path, data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--require-all", action="store_true")
    parser.add_argument("--list", action="store_true", help="list the objects with code but without CFG")
    parser.add_argument("files", nargs="+")
    args = parser.parse_args()

    ok = True
    for path in args.files:
        counts = {"cfg": 0, "no-cfg": 0, "no-code": 0, "skip": 0}
        missing = []
        for name, body in file_objects(path):
            try:
                status = coff_object_status(body)
            except (struct.error, ValueError):
                status = "skip"
            counts[status] += 1
            if status == "no-cfg":
                missing.append(name)
        with_code = counts["cfg"] + counts["no-cfg"]
        verdict = "all CFG" if with_code and not counts["no-cfg"] else ("no code" if not with_code else "NOT all CFG")
        print(f"{path}: {counts['cfg']}/{with_code} objects with code compiled with CFG "
              f"({counts['no-code']} without code, {counts['skip']} skipped) -> {verdict}")
        if args.list and missing:
            for name in missing:
                print(f"   without CFG: {name}")
        if args.require_all and (counts["no-cfg"] or not with_code):
            ok = False
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
