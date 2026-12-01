Disassembler used: GNU objdump built from binutils-2.43.1 source for --target=tic6x-elf
(no TI tools / capstone C6x support for C674x compact+float ops were available).
  ../binutils-2.43.1/configure --target=tic6x-elf --disable-nls --disable-werror \
     --disable-gdb --disable-gprofng --disable-sim --disable-gold --disable-ld \
     --with-system-zlib --without-zstd
  make MAKEINFO=true all-binutils
Disassemble the flat image:
  objdump -b binary -m tic6x -EL --adjust-vma=0x11800000 \
     --start-address=0x11802000 --stop-address=0x118172E0 -D out/stock/l2_flat_11800000.bin
NOTE: objdump prints "mvk" for MVKL and shows MVKH's operand already shifted
(e.g. 293666816 = 0x11810000). Address = (MVKL imm & 0xFFFF) | MVKH value.
x86 disassembly of FW-DSP.exe used capstone 5.0.7 (pip, isolated venv) and pefile.
