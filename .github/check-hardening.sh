# Fails when the built library lacks a security protection that can be seen in the binary.
# Limits: _FORTIFY_SOURCE is not checked, and the macOS and Alpine compilers harden
# by default, so there the checks only catch a protection that was switched off.
# usage: check-hardening.sh <platform> <library>, from the folder that holds the qpdf and zlib builds
set -eo pipefail
has() { grep -rqa "$1" "${2:-info.txt}" || { echo "MISSING: $1 in ${2:-$library}"; exit 1; }; }
library=$2
case "$1" in
  linux-*) readelf -W --dynamic --program-headers --dyn-syms "$2" > info.txt
           has GNU_RELRO; has BIND_NOW; has __stack_chk_fail; has 'GNU_STACK.* RW ' ;;
  win-x64|win-x86|win-arm64)
           llvm-readobj --file-headers --coff-load-config --coff-debug-directory "$2" > info.txt
           has NX_COMPAT; has DYNAMIC_BASE
           has GUARD_CF; has CF_FUNCTION_TABLE_PRESENT  # control flow guard: header flag and its table
           has 'stack smashing detected' "$2"           # the message of the stack protector
           # The DLL passes the checks above even if only qpdf or only zlib was compiled with the
           # protections, so look for the stack protector and control flow guard calls in each.
           for objects in qpdf/build/libqpdf/CMakeFiles zlib-install/lib; do
             has __stack_chk_fail "$objects"; has '__guard_[a-z]*_icall_fptr' "$objects"
           done
           if [ "$1" != win-x86 ]; then has HIGH_ENTROPY_VA; fi  # 64-bit ASLR
           if [ "$1" = win-x64 ]; then has CET_COMPAT; fi
           if [ "$1" = win-x86 ]; then has NO_SEH; fi ;;
  osx-*)   nm -u "$2" > info.txt
           has ___stack_chk_fail ;;
  *)       echo "Unknown platform: $1"; exit 1 ;;
esac
echo "$1 is hardened"
