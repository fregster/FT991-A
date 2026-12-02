#!/usr/bin/env bash
# Build C for the FT-991A DSP (TI C674x, little-endian, C6000 EABI) into raw bytes for a
# patch set, and prove the bytes (ADR 0007; WS6 D6.1, D6.2).
#
#   dsp/target/build.sh [--update] [image]      # image = directory under dsp/target/ (default: spike)
#
# An image is dsp/target/<image>/<image>.ld (the link script) plus its C sources: the files
# listed in <image>/sources (repository-relative, one per line, # comments), or else
# <image>/<image>.c. Optional <image>/cflags adds compiler flags for that image only (one
# per line, # comments; e.g. a -D that selects a bench-only variant). Files under dsp/target/rt/ (our freestanding runtime) are compiled with
# -fno-builtin so they cannot call themselves. libgcc (GCC Runtime Library Exception) is
# linked for the helpers GCC calls, such as unsigned division.
#
# It:
#   1. compiles and links twice, in two different directories, and requires identical
#      object files and bytes (reproducible, and no build path leaks into the output);
#   2. requires the ELF entry to be the first byte of .text;
#   3. extracts the loaded bytes (every section with contents, in address order, from the
#      start of .text; NOLOAD state is not in them): what a patch set's [[section]] carries;
#   4. disassembles the .text part of the raw bytes at its load address with GNU tic6x
#      objdump and requires the listing to equal the linked ELF's .text, word for word,
#      and no instruction to name B14 (the stock firmware's data-page pointer);
#   5. checks the bytes' SHA-256 against <image>/<image>.sha256, and the section layout
#      and symbol map against <image>/<image>.layout (--update rewrites both instead).
#
# Outputs (not committed; build/ is git-ignored): build/dsp-target/<image>/ holds the .s and
# .o files, <image>.{elf,bin,map,lst}. Toolchain: tools/toolchain/build-gcc-tic6x.sh.
set -euo pipefail

GCC_VERSION=16.2.0
BINUTILS_VERSION=2.43.1
ROOT=${FT991A_TOOLCHAINS:-$HOME/.cache/ft991a-toolchains}
GCC_BIN=${FT991A_GCC_BIN:-$ROOT/gcc-$GCC_VERSION-tic6x/bin}
BINUTILS=${FT991A_TOOLCHAIN_BIN:-$ROOT/binutils-$BINUTILS_VERSION/bin}

# Flags that define the code (ADR 0007). Each one matters:
#   -msdata=none    never address our data relative to B14 (DP belongs to the stock image)
#   -ffreestanding  no hosted library; -fno-common: no tentative definitions
#   -fno-*unwind-tables  no .c6xabi.exidx; -fno-ident: no compiler string in .comment
#   -ffp-contract=off  the operation order WS5's host tests assume (the C674x has no FMA)
CFLAGS=(-std=c99 -O2 -march=c674x -mlittle-endian -msdata=none -ffreestanding -fno-common
        -fno-unwind-tables -fno-asynchronous-unwind-tables -fno-ident -ffp-contract=off
        -Wall -Wextra -Werror -Wconversion -Wdouble-promotion)
RT_CFLAGS=(-fno-builtin -fno-tree-loop-distribute-patterns)

update=0
if [ "${1:-}" = "--update" ]; then update=1; shift; fi
kernel=${1:-spike}
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
src=$here/$kernel
pin=$src/$kernel.sha256
layout=$src/$kernel.layout
out=$repo/build/dsp-target/$kernel
INCLUDES=(-I"$here/rt/include" -I"$repo/dsp/kernels/include" -I"$repo/dsp/kernels/src")
LIBGCC=$("$GCC_BIN/tic6x-elf-gcc" "${CFLAGS[@]}" -print-libgcc-file-name)

sources=()
if [ -f "$src/sources" ]; then
  while read -r line; do
    line=${line%%#*}; line=${line//[[:space:]]/}
    [ -n "$line" ] && sources+=("$line")
  done < "$src/sources"
else
  sources=("dsp/target/$kernel/$kernel.c")
fi

image_cflags=()
if [ -f "$src/cflags" ]; then
  while read -r line; do
    line=${line%%#*}; line=${line//[[:space:]]/}
    [ -n "$line" ] && image_cflags+=("$line")
  done < "$src/cflags"
fi

for t in "$GCC_BIN/tic6x-elf-gcc" "$BINUTILS/tic6x-elf-ld" "$BINUTILS/tic6x-elf-objcopy" \
         "$BINUTILS/tic6x-elf-objdump"; do
  [ -x "$t" ] || { echo "missing $t (tools/toolchain/README.md)" >&2; exit 1; }
done
"$GCC_BIN/tic6x-elf-gcc" -dumpfullversion | grep -qx "$GCC_VERSION" \
  || { echo "need GCC $GCC_VERSION" >&2; exit 1; }
"$BINUTILS/tic6x-elf-as" --version | head -1 | grep -q " $BINUTILS_VERSION\$" \
  || { echo "need binutils $BINUTILS_VERSION" >&2; exit 1; }

build() {  # build <dir>: compile, link and extract into <dir>
  local d=$1 s o objs=() extra
  mkdir -p "$d"
  for s in "${sources[@]}"; do
    o=$(basename "$s" .c)
    extra=(${image_cflags[@]+"${image_cflags[@]}"})
    case $s in dsp/target/rt/*) extra+=("${RT_CFLAGS[@]}"); o=rt_$o ;; esac
    # Compiled from the repository root with relative paths, so nothing machine-specific
    # can reach the objects.
    (cd "$repo" &&
      "$GCC_BIN/tic6x-elf-gcc" "${CFLAGS[@]}" ${extra[@]+"${extra[@]}"} "${INCLUDES[@]}" -S -o "$d/$o.s" "$s" &&
      "$GCC_BIN/tic6x-elf-gcc" "${CFLAGS[@]}" ${extra[@]+"${extra[@]}"} "${INCLUDES[@]}" -c -o "$d/$o.o" "$s")
    objs+=("$d/$o.o")
  done
  "$BINUTILS/tic6x-elf-ld" -EL --build-id=none --no-warn-rwx-segments -T "$src/$kernel.ld" \
    -Map "$d/$kernel.map" -o "$d/$kernel.elf" "${objs[@]}" "$LIBGCC"
  "$BINUTILS/tic6x-elf-objcopy" -O binary "$d/$kernel.elf" "$d/$kernel.bin"
}

describe() {  # describe <elf>: the section layout and symbol map that are pinned
  echo "# $kernel: generated by dsp/target/build.sh; do not edit (--update rewrites it)"
  echo "# section address size kind"
  "$BINUTILS/tic6x-elf-objdump" -h "$1" | awk '
    $1 ~ /^[0-9]+$/ && $2 ~ /^\./ { name = $2; size = $3; vma = $4; next }
    name != "" { if ($0 ~ /ALLOC/) {
        kind = ($0 ~ /LOAD/) ? "LOAD" : "NOLOAD"
        if ($0 ~ /CODE/) kind = kind " code"
        print name, "0x" toupper(vma), "0x" toupper(size), kind }
      name = "" }'
  echo "# symbol address size type"
  "$BINUTILS/tic6x-elf-nm" -n -S "$1" | awk '
    NF == 4 && $3 ~ /^[TtDdBbRr]$/ { print $4, "0x" toupper($1), "0x" toupper($2), $3 }
    NF == 3 && $2 ~ /^[TtDdBbRr]$/ { print $3, "0x" toupper($1), "-", $2 }  # libgcc: no size'
}

words() {  # normalise an objdump listing to "address word text" lines
  awk -F'\t' '$1 ~ /^ *[0-9a-f]+:$/ && NF >= 3 {
      addr = $1; gsub(/[ :]/, "", addr); text = $3
      for (i = 4; i <= NF; i++) text = text " " $i
      # the ELF listing names targets ("1181ec74 <f+0x74>"), the raw one does not ("0x1181ec74")
      gsub(/ <[^>]*>/, "", text); gsub(/0x/, "", text)
      gsub(/[ ]+/, " ", text); sub(/ *;.*$/, "", text)
      print addr, $2, text }'
}

case " ${sources[*]} " in
  *" dsp/target/rt/"*) "$here/rt/test.sh" >/dev/null || { echo "runtime host test failed" >&2; exit 1; } ;;
esac

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
build "$tmp/a"
build "$tmp/second-build-in-a-longer-path"
cmp "$tmp/a/$kernel.bin" "$tmp/second-build-in-a-longer-path/$kernel.bin" \
  || { echo "NOT REPRODUCIBLE: two builds differ" >&2; exit 1; }

rm -rf "$out"
mkdir -p "$out"
cp "$tmp/a/"*.s "$tmp/a/"*.o "$tmp/a/$kernel".{elf,bin,map} "$out/"
for o in "$tmp/a/"*.o; do
  cmp "$o" "$tmp/second-build-in-a-longer-path/$(basename "$o")" \
    || { echo "NOT REPRODUCIBLE: $(basename "$o") differs" >&2; exit 1; }
done
addr=$("$BINUTILS/tic6x-elf-objdump" -h "$out/$kernel.elf" \
  | awk '$2 == ".text" { print "0x" $4 }')
entry=$("$BINUTILS/tic6x-elf-readelf" -h "$out/$kernel.elf" | awk '/Entry point/ { print $4 }')
[ $((entry)) -eq $((addr)) ] \
  || { echo "entry $entry is not the start of .text ($addr): see the link script" >&2; exit 1; }
"$BINUTILS/tic6x-elf-objdump" -d -j .text "$out/$kernel.elf" | words > "$out/elf.lst"
text_size=$("$BINUTILS/tic6x-elf-objdump" -h "$out/$kernel.elf" \
  | awk '$2 == ".text" { print "0x" $3 }')
"$BINUTILS/tic6x-elf-objdump" -D -b binary -m tic6x -EL --adjust-vma="$addr" \
  --stop-address=$((addr + text_size)) "$out/$kernel.bin" | words > "$out/$kernel.lst"
diff -u "$out/elf.lst" "$out/$kernel.lst" \
  || { echo "raw-byte disassembly differs from the ELF's" >&2; exit 1; }
# B14 is the stock firmware's data-page pointer: our code must neither use nor change it
# (-msdata=none should guarantee that; this proves it for every instruction).
if awk '{ $1 = ""; $2 = "" } tolower($0) ~ /(^|[^0-9a-z_])b14([^0-9]|$)/' "$out/$kernel.lst" \
    | grep -q .; then
  echo "the code uses B14 (the stock data-page pointer)" >&2; exit 1
fi

# Functions named in <image>/isr (one per line) run in interrupt context: each must be a
# leaf that only returns (b .S2 b3) and never touches the stack (B15), so it cannot call
# anything or pre-empt more than the registers the stock caller already saves.
if [ -f "$src/isr" ]; then
  "$BINUTILS/tic6x-elf-nm" -S "$out/$kernel.elf" > "$out/nm.txt"
  while read -r fn; do
    fn=${fn%%#*}; fn=${fn//[[:space:]]/}
    [ -n "$fn" ] || continue
    read -r start len < <(awk -v f="$fn" '$4 == f { print $1, $2 }' "$out/nm.txt")
    [ -n "${start:-}" ] || { echo "isr: no symbol $fn" >&2; exit 1; }
    # listing addresses are 8 lower-case hex digits, so they compare as strings
    bad=$(awk -v s="$(printf '%08x' $((16#$start)))" -v e="$(printf '%08x' $((16#$start + 16#$len)))" '
      $1 >= s && $1 < e {
        t = tolower($0); sub(/^[^ ]+ +[^ ]+ +/, "", t)
        if (t ~ /(^|[^a-z])(call|callp|callret|addkpc|bnop|b|bpos|bdec|ret|retp)([ .]|$)/ && t !~ /^(\|\| )?b \.s2 b3$/) print
        else if (t ~ /(^|[^0-9a-z_])b15([^0-9]|$)/) print }' "$out/$kernel.lst")
    [ -z "$bad" ] || { echo "isr $fn is not a stack-free leaf:"; echo "$bad"; } >&2
    [ -z "$bad" ] || exit 1
  done < "$src/isr"
fi

size=$(wc -c < "$out/$kernel.bin" | tr -d ' ')
hash=$(shasum -a 256 "$out/$kernel.bin" | cut -d' ' -f1)
line="$hash  $kernel.bin  $size bytes at $addr  gcc $GCC_VERSION binutils $BINUTILS_VERSION"
describe "$out/$kernel.elf" > "$out/$kernel.layout"
if [ "$update" = 1 ]; then
  echo "$line" > "$pin"
  cp "$out/$kernel.layout" "$layout"
  echo "pinned: $line"
elif [ -f "$pin" ] && [ "$(cut -d' ' -f1 "$pin")" = "$hash" ] \
     && diff -u "$layout" "$out/$kernel.layout"; then
  echo "ok (matches pin and layout): $line"
else
  echo "MISMATCH with $pin or $layout: got $line" >&2
  exit 1
fi
