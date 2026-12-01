#!/bin/sh
# Disassemble the FTX-1 HiFi4 DSP text image from a given address. Usage: agc_dis.sh START_HEX LEN_HEX
S="${BINUTILS_BUILD_ROOT:?set BINUTILS_BUILD_ROOT to the dir holding build_rt600/ (see README_tools.txt)}"
IMG="$(cd "$(dirname "$0")/.." && pwd)/out/dsp/text_00200000.bin"
$S/build_rt600/binutils/objdump -b binary -m xtensa -EL --adjust-vma=0x00200000 \
  --start-address=0x$1 --stop-address=$(printf '0x%x' $((0x$1 + 0x$2))) -D $IMG | tail -n +8
