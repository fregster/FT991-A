FTX-1 analysis tooling (all static; nothing from the firmware is executed)

Decoding / validation
  python3 -I sfl2_decode.py OUTDIR FILE.SFL...   decode body, validate ID-line CRC, extract images
  python3 -I solve_salt.py FILE.SFL [IMAGES...]  solve the 4-byte CRC salt and search images for it
  csum_search.c                                  early brute-force (word sums / CRC variants); superseded

Disassemblers
  ARM (DISPLAY, Cortex-A9) and Thumb (IFDSP M33):
     python3 -I mkelf.py IMAGE.bin OUT.elf LOADADDR_HEX       (wrap raw image in a minimal ELF)
     llvm-objdump -d --triple=armv7a --mcpu=cortex-a9 OUT.elf        (Homebrew LLVM 22)
     llvm-objdump -d --triple=thumbv8m.main --mattr=+dsp,+fp-armv8d16sp OUT.elf
  RX (MAIN) / tic6x / generic: GNU binutils 2.43.1 built with
     configure --target=rx-elf --enable-targets=rx-elf,tic6x-elf,arm-none-eabi,xtensa-elf \
       --disable-nls --disable-werror --disable-gdb --disable-gprofng --disable-sim --disable-gold \
       --disable-ld --with-system-zlib --without-zstd ; make MAKEINFO=true all-binutils
     objdump -b binary -m rx:v3 -EL --adjust-vma=0xFFE80000 -D FTX-1_MAIN_V0113_FFE80000.bin
  Xtensa HiFi4 (IFDSP DSP core): same binutils source with the Zephyr sdk-ng core overlay
     overlays/xtensa_nxp_rt600_adsp/binutils/{bfd/xtensa-modules.c,include/xtensa-config.h}
     copied over the source tree, configure --target=xtensa-elf (same flags), then
     objdump -b binary -m xtensa -EL --adjust-vma=0x00200000 -D text_00200000.bin
     (the rt500 (Fusion F1) overlay was also built; it decodes ~7x more illegal opcodes in code
      blocks, which is how the RT600/HiFi4 core was told apart)

Helpers
  pcrel_refs.py   resolve ARM ADR (add/sub rX, pc, #imm) targets in an llvm-objdump listing
  xt_funcs.py     index Xtensa functions (entry), l32r literals (pointers/floats), calls
  float_runs.py   find runs of plausible float32 values
  dump_f32.py     dump float32 tables
  find_twiddles.py search for FFT twiddle constants sin(2pi/N)
  xref_tables.py  find 16-byte float windows of one image inside another (FT-991A vs FTX-1)
