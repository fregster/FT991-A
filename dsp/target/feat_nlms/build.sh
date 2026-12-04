#!/usr/bin/env bash
# Assemble the WS11 D11.2 NLMS kernel (feat_nlms.s) into raw bytes and check the pin.
#
#   dsp/target/feat_nlms/build.sh [--update] [CODE SCRATCH]
#
# CODE is the link address (a 32-byte fetch-packet boundary) and SCRATCH the address of
# nlms_scratch (8-byte aligned, 2728 bytes). Placement is WS11 D11.3's (with WS6); the
# defaults are the test addresses of tests/golden/test_feat_nlms.py, and only that pair
# is pinned in feat_nlms.pin. The code is position independent except for the
# scratch base (MVKL/MVKH of the symbol). The pin is feat_nlms.pin, not
# feat_nlms.sha256: tools/toolchain/check_sections.py reads <image>/<image>.sha256 as a
# dsp/target/build.sh image, which this kernel becomes only when D11.3 links it.
#
# Outputs (not committed; build/ is git-ignored): build/dsp-target/feat_nlms/feat_nlms.{o,elf,bin,lst}.
# Toolchain: GNU binutils 2.43.1 for tic6x-elf (tools/toolchain/build-binutils.sh).
set -euo pipefail

BINUTILS_VERSION=2.43.1
ROOT=${FT991A_TOOLCHAINS:-$HOME/.cache/ft991a-toolchains}
BIN=${FT991A_TOOLCHAIN_BIN:-$ROOT/binutils-$BINUTILS_VERSION/bin}
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../../.." && pwd)
OUT=$REPO/build/dsp-target/feat_nlms

update=0
if [[ ${1:-} == --update ]]; then
    update=1
    shift
fi
CODE=${1:-0x11840000}
SCRATCH=${2:-0x11841000}

mkdir -p "$OUT"
"$BIN/tic6x-elf-as" -mlittle-endian -march=c674x -o "$OUT/feat_nlms.o" "$HERE/feat_nlms.s"
"$BIN/tic6x-elf-ld" -EL "-Ttext=$CODE" -e "$CODE" "--defsym=nlms_scratch=$SCRATCH" \
    -o "$OUT/feat_nlms.elf" "$OUT/feat_nlms.o"
"$BIN/tic6x-elf-objcopy" -O binary -j .text "$OUT/feat_nlms.elf" "$OUT/feat_nlms.bin"
"$BIN/tic6x-elf-objdump" -D -b binary -m tic6x -EL "--adjust-vma=$CODE" \
    "$OUT/feat_nlms.bin" > "$OUT/feat_nlms.lst"

size=$(wc -c < "$OUT/feat_nlms.bin" | tr -d ' ')
sha=$(shasum -a 256 "$OUT/feat_nlms.bin" | cut -d' ' -f1)
line="$sha $size code=$CODE scratch=$SCRATCH binutils=$BINUTILS_VERSION"
echo "$line"
if [[ $CODE != 0x11840000 || $SCRATCH != 0x11841000 ]]; then
    exit 0  # only the default placement is pinned
fi
if ((update)); then
    echo "$line" > "$HERE/feat_nlms.pin"
elif [[ $(cat "$HERE/feat_nlms.pin") != "$line" ]]; then
    echo "feat_nlms: bytes differ from feat_nlms.pin (use --update after a deliberate change)" >&2
    exit 1
fi
