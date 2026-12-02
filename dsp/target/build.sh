#!/usr/bin/env bash
# Build a C kernel for the FT-991A DSP (TI C674x, little-endian, C6000 EABI) into raw bytes
# for a patch set, and prove the bytes (ADR 0007, WS6 D6.1).
#
#   dsp/target/build.sh [--update] [kernel]     # kernel = directory under dsp/target/ (default: spike)
#
# For dsp/target/<kernel>/{<kernel>.c,<kernel>.ld} it:
#   1. compiles and links twice, in two different directories, and requires identical bytes
#      (reproducible, and no build path leaks into the output);
#   2. extracts the raw .text bytes (what a patch set's [[section]] carries);
#   3. disassembles the raw bytes at their load address with GNU tic6x objdump and requires the
#      listing to equal the linked ELF's own .text listing, word for word;
#   4. checks the SHA-256 of the bytes against dsp/target/<kernel>/<kernel>.sha256, the
#      committed golden pin (--update rewrites the pin instead).
#
# Outputs (not committed; build/ is git-ignored): build/dsp-target/<kernel>/{.o,.s,.elf,.bin,
# .lst,.map}. Toolchain: tools/toolchain/build-gcc-tic6x.sh and tools/toolchain/README.md.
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
CFLAGS=(-std=c99 -O2 -march=c674x -mlittle-endian -msdata=none -ffreestanding -fno-common
        -fno-unwind-tables -fno-asynchronous-unwind-tables -fno-ident
        -Wall -Wextra -Werror -Wconversion -Wdouble-promotion)

update=0
if [ "${1:-}" = "--update" ]; then update=1; shift; fi
kernel=${1:-spike}
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
src=$here/$kernel
pin=$src/$kernel.sha256
out=$repo/build/dsp-target/$kernel

for t in "$GCC_BIN/tic6x-elf-gcc" "$BINUTILS/tic6x-elf-ld" "$BINUTILS/tic6x-elf-objcopy" \
         "$BINUTILS/tic6x-elf-objdump"; do
  [ -x "$t" ] || { echo "missing $t (tools/toolchain/README.md)" >&2; exit 1; }
done
"$GCC_BIN/tic6x-elf-gcc" -dumpfullversion | grep -qx "$GCC_VERSION" \
  || { echo "need GCC $GCC_VERSION" >&2; exit 1; }
"$BINUTILS/tic6x-elf-as" --version | head -1 | grep -q " $BINUTILS_VERSION\$" \
  || { echo "need binutils $BINUTILS_VERSION" >&2; exit 1; }

build() {  # build <dir>: compile, link and extract into <dir>
  local d=$1
  mkdir -p "$d"
  cp "$src/$kernel.c" "$src/$kernel.ld" "$d/"
  (cd "$d" &&
    "$GCC_BIN/tic6x-elf-gcc" "${CFLAGS[@]}" -S -o "$kernel.s" "$kernel.c" &&
    "$GCC_BIN/tic6x-elf-gcc" "${CFLAGS[@]}" -c -o "$kernel.o" "$kernel.c" &&
    "$BINUTILS/tic6x-elf-ld" -EL --build-id=none -T "$kernel.ld" -Map "$kernel.map" \
      -o "$kernel.elf" "$kernel.o" &&
    "$BINUTILS/tic6x-elf-objcopy" -O binary -j .text "$kernel.elf" "$kernel.bin")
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

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
build "$tmp/a"
build "$tmp/second-build-in-a-longer-path"
cmp "$tmp/a/$kernel.bin" "$tmp/second-build-in-a-longer-path/$kernel.bin" \
  || { echo "NOT REPRODUCIBLE: two builds differ" >&2; exit 1; }
cmp "$tmp/a/$kernel.o" "$tmp/second-build-in-a-longer-path/$kernel.o" \
  || { echo "NOT REPRODUCIBLE: object files differ" >&2; exit 1; }

rm -rf "$out"
mkdir -p "$out"
cp "$tmp/a/$kernel".{s,o,elf,bin,map} "$out/"
addr=$("$BINUTILS/tic6x-elf-objdump" -h "$out/$kernel.elf" \
  | awk '$2 == ".text" { print "0x" $4 }')
entry=$("$BINUTILS/tic6x-elf-readelf" -h "$out/$kernel.elf" | awk '/Entry point/ { print $4 }')
[ $((entry)) -eq $((addr)) ] \
  || { echo "entry $entry is not the start of .text ($addr): see the link script" >&2; exit 1; }
"$BINUTILS/tic6x-elf-objdump" -d -j .text "$out/$kernel.elf" | words > "$out/elf.lst"
"$BINUTILS/tic6x-elf-objdump" -D -b binary -m tic6x -EL --adjust-vma="$addr" "$out/$kernel.bin" \
  | words > "$out/$kernel.lst"
diff -u "$out/elf.lst" "$out/$kernel.lst" \
  || { echo "raw-byte disassembly differs from the ELF's" >&2; exit 1; }

size=$(wc -c < "$out/$kernel.bin" | tr -d ' ')
hash=$(shasum -a 256 "$out/$kernel.bin" | cut -d' ' -f1)
line="$hash  $kernel.bin  $size bytes at $addr  gcc $GCC_VERSION binutils $BINUTILS_VERSION"
if [ "$update" = 1 ]; then
  echo "$line" > "$pin"
  echo "pinned: $line"
elif [ -f "$pin" ] && [ "$(cut -d' ' -f1 "$pin")" = "$hash" ]; then
  echo "ok (matches pin): $line"
else
  echo "MISMATCH with $pin: got $line" >&2
  exit 1
fi
