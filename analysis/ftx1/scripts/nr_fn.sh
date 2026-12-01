#!/bin/sh
# Disassemble one HiFi4 function from its exact start address up to N bytes; resolve l32r literals.
# Usage: nr_fn.sh START_HEX [LEN_HEX]   (run from analysis/ftx1/out)
S="${BINUTILS_BUILD_ROOT:?set BINUTILS_BUILD_ROOT to the dir holding build_rt600/ (see README_tools.txt)}"
START=$((0x$1)); LEN=$((0x${2:-600}))
$S/build_rt600/binutils/objdump -b binary -m xtensa -EL --adjust-vma=0x00200000 \
  --start-address=$START --stop-address=$((START+LEN)) -D dsp/text_00200000.bin | sed -n '8,$p' | cut -c1-150
