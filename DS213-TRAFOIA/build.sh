#!/usr/bin/env bash
# Build the DS213 factory oscilloscope app from OEM source on Linux.
#
# This is the recommended firmware line (see docs/DESIGN.md): the real factory
# scope, built from source, to be extended with a host/LLM control hook.
#
# Two Windows->Linux ports are needed and handled here:
#   1. Makefile include paths use backslashes      -> fixed in the committed Makefile.
#   2. #include uses different header case than the -> case-fix symlinks, created
#      on-disk filenames (case-insensitive on Win)    idempotently below (not committed).
#
# Usage:  ./build.sh          # build -> build/DS213_GCC.{elf,hex,bin}
#         ./build.sh clean    # remove build/ and generated case-fix symlinks
set -euo pipefail
cd "$(dirname "$0")"

CASEFIX_MANIFEST="build/.casefix-symlinks"

if [ "${1:-}" = "clean" ]; then
  # Remove only symlinks recorded by this build script, never every symlink in
  # vendor source trees. Validate each manifest path before unlinking it.
  if [ -f "$CASEFIX_MANIFEST" ]; then
    while IFS= read -r link; do
      case "$link" in Program/*|Libraries/*) [ -L "$link" ] && rm -f -- "$link" ;; esac
    done < "$CASEFIX_MANIFEST"
  fi
  make clean >/dev/null 2>&1 || true
  echo "cleaned."
  exit 0
fi

command -v arm-none-eabi-gcc >/dev/null || { echo "error: arm-none-eabi-gcc not on PATH"; exit 1; }

# Case aliases are needed only on case-sensitive filesystems. MINGW/MSYS are
# case-insensitive; creating aliases there can point back to the same file.
case "$(uname -s 2>/dev/null || echo unknown)" in
  MINGW*|MSYS*) ;;
  *)
    mkdir -p build
    touch "$CASEFIX_MANIFEST"
    inc_names=$(grep -rho '#include[[:space:]]*"[^"]*"' --include=*.c --include=*.h Program Libraries \
      | sed 's/.*"\(.*\)"/\1/' | sort -u)
    made=0
    for n in $inc_names; do
      base=$(basename "$n")
      find Program Libraries -type f -name "$base" | grep -q . && continue
      match=$(find Program Libraries -type f -iname "$base" | head -1)
      [ -z "$match" ] && continue
      target="$(dirname "$match")/$base"
      if [ -e "$target" ] || [ -L "$target" ]; then continue; fi
      if ln -s "$(basename "$match")" "$target"; then
        printf '%s\n' "$target" >> "$CASEFIX_MANIFEST"
        made=$((made+1))
      fi
    done
    [ "$made" -gt 0 ] && echo "case-fix symlinks created: $made"
    ;;
esac

make
echo
echo "artifacts:"
ls -la build/DS213_GCC.elf build/DS213_GCC.hex build/DS213_GCC.bin
