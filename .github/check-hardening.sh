# Fails when the built library lacks a security protection that can be seen in the binary.
# Limits: _FORTIFY_SOURCE is not checked, and the macOS and Alpine compilers harden
# by default, so there the checks only catch a protection that was switched off.
# usage: check-hardening.sh <platform> <library>
set -eo pipefail
has() { grep -qa "$1" "${2:-info.txt}" || { echo "MISSING: $1"; exit 1; }; }
case "$1" in
  linux-*) readelf -W --dynamic --program-headers --dyn-syms "$2" > info.txt
           has GNU_RELRO; has BIND_NOW; has __stack_chk_fail ;;
  win-x64|win-x86|win-arm64)
           llvm-readobj --file-headers --coff-load-config --coff-debug-directory "$2" > info.txt
           has NX_COMPAT; has DYNAMIC_BASE
           has GUARD_CF; has CF_FUNCTION_TABLE_PRESENT  # control flow guard: header flag and its table
           has 'stack smashing detected' "$2"           # the message of the stack protector
           if [ "$1" != win-x86 ]; then has HIGH_ENTROPY_VA; fi  # 64-bit ASLR
           if [ "$1" = win-x64 ]; then has CET_COMPAT; fi
           if [ "$1" = win-x86 ]; then has NO_SEH; fi ;;
  osx-*)   nm -u "$2" > info.txt
           has ___stack_chk_fail ;;
  *)       echo "Unknown platform: $1"; exit 1 ;;
esac
echo "$1 is hardened"
