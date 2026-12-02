# ADR 0007: GCC (tic6x-elf) compiles our C for the FT-991A DSP

- Status: accepted (2026-12-02, maintainer)
- Date: 2026-12-02

## Context

WS6 has to run C kernels from WS5 (first the Wiener NR, `dsp/kernels/`) on the
FT-991A's DSP, a TI C674x, little-endian (`analysis/dsp/NOTES.md` §1). We need a C compiler
whose output we can turn into raw bytes for a patch set's `[[section]]` at a fixed L2
address, disassemble with our pinned GNU binutils 2.43.1, and rebuild byte for byte. The
code is called from stock code (`NOTES.md` §8.2): argument 1 in A4, return address in B3,
SP = B15, DP = B14 belongs to the stock image, A10–A15 and B10–B14 are callee-saved.

Hard rules that bear on the choice (`CLAUDE.md`): no vendor binaries are executed (rule 2)
or committed (rule 1, ADR 0001); toolchains are built outside the repository from pinned
sources (`tools/toolchain/README.md`); licensing questions go to the maintainer.

Options (WS6 D6.1 spike, 2026-12-02):

1. **GCC's C6X back end, `--target=tic6x-elf`.** Contributed by CodeSourcery in GCC 4.7
   (2012). It is **still in GCC**: `gcc/config/c6x/` is present in GCC 14, 15, 16 and
   `master` as of 2026-12-02, it is not on `config.gcc`'s obsolete list, and `MAINTAINERS`
   still names a c6x port maintainer. It supports `-march=c674x` and the C6000 EABI
   (ELF), the ABI the binutils tic6x port uses. GPL-3.0 with the GCC Runtime Library
   Exception: output and linked libgcc code carry no licence obligation.
2. **An LLVM C6000 back end.** Upstream LLVM has none. The only public fork found,
   `alexjordan/LLVM-TMS320C64X`, is an LLVM 2.9 branch for C64x (no floating point), last
   pushed in 2019. A 2010 experimental C64x back end (llvm-dev) and a 2012 TI talk
   ("Evaluating LLVM for TI DSPs") went no further in public. TI's own Clang compilers
   target Arm and C29x, not C6000. **Not viable.**
3. **TI C6000 Code Generation Tools (CGT)**, evaluated on paper only (see below). The
   compiler that built the stock image (`NOTES.md` §1).
4. **Hand assembly** with GNU `as` (what WS4 did for the v2a wrapper). Fine for glue,
   not for an FFT Wiener NR.

### TI C6000 CGT: licence facts for the maintainer

Read from TI's public pages on 2026-12-02. Nothing was downloaded, installed or run.

- **Version:** 8.5.0.LTS (released 2025-07-15); the 8.3.x stream stays active until
  July 2027. Installers for Linux x64, Windows x64 and macOS (`.app.zip`).
- **Download:** a `HEAD` request on the Linux installer URL from the tool page
  (`dr-download.ti.com/…/ti_cgt_c6000_8.5.0.LTS_linux-x64_installer.bin`, 43.9 MB)
  answers 200 with no login, cookie or export form. Whether the installer itself asks for
  licence acceptance was not checked, because that would mean running it. **[unverified]**
- **Licence** (the 8.5.x software manifest,
  `software-dl.ti.com/codegen/esd/cgt_public_sw/C6000/8.5.0.LTS/C6000_Code_Generation_Tools_8.5.x_manifest.html`):
  - Compiler binaries (TI, EDG): **"TI Text File" licence.** World-wide, royalty-free,
    non-exclusive. Binary redistribution without modification is allowed if the copyright
    notice and licence are reproduced, but **"any redistribution and use are licensed by
    TI for use only with TI Devices"**, and **"No reverse engineering, decompilation, or
    disassembly of this software is permitted"**.
  - Run-time library: TI's own files BSD-3-Clause (source and binary); EDG files under
    the TI Text File licence, which also restricts **object code compiled from that
    source** to TI devices; plus HP, FreeBSD and OpenBSD files under their own terms
    (an SPDX file lists each file).
  - Export: classified "Publicly Available" (no ECCN).

What accepting it would mean for this project:

- **Running it at all is an exception to hard rule 2** ("never execute vendor binaries").
  Only the maintainer can grant that.
- **Our output:** the TI-devices-only clause covers the compiler and object code built from
  TI's *source* (the RTS), not object code from our own source. The FT-991A DSP is a TI
  device, so even RTS-derived bytes would be used as licensed. But RTS bytes in a
  committed patch set would put third-party code in the repository (rule 1 / ADR 0001)
  and need the BSD-3 notices; we would have to link without the RTS.
- **CI:** the binaries may be redistributed unmodified with the licence, and the download
  is not gated, so CI could fetch and run them. That would make CI execute a vendor
  binary on every run, and make every contributor's build depend on TI keeping the URL.
- **Reproducibility:** closed source; we could pin the installer hash but could not
  rebuild the compiler.

## Decision

Option 1: **GCC 16.2.0, `tic6x-elf`, C only**, built from pinned, signature-checked
sources by `tools/toolchain/build-gcc-tic6x.sh` into `~/.cache/ft991a-toolchains/`, on top
of the pinned binutils 2.43.1. TI CGT is not used. Revisit only with a new ADR, if GCC's
code is too slow for a kernel's cycle budget (`NOTES.md` §11) or the c6x port is
deprecated.

- **Code-defining flags** (in `dsp/target/build.sh`): `-std=c99 -O2 -march=c674x
  -mlittle-endian -msdata=none -ffreestanding -fno-common -fno-unwind-tables
  -fno-asynchronous-unwind-tables -fno-ident`. `-msdata=none` is essential: GCC's default
  addresses small data relative to B14, and B14 holds the stock image's DP.
- **Linking:** `tic6x-elf-ld` with a per-kernel link script that places `.text` at a fixed
  address in WS2's free L2 and fails if anything else is emitted, until D6.2 places data.
  No libc. libgcc only where a kernel needs a helper (for example float division); its
  licence is the GCC Runtime Library Exception.
- **Output to patch set:** the raw `.text` bytes, extracted with `objcopy -O binary`, go
  into a `[[section]]`. `dsp/target/build.sh` builds twice in different directories and
  requires identical bytes, requires the raw-byte disassembly to equal the linked ELF's,
  and checks the bytes' SHA-256 against a committed pin.
- **CI:** the compiler does not run in CI (building it takes about five minutes and
  1 GB). CI checks what it already checks for `asm` values: the committed bytes in the
  patch set build to the golden image (`tests/golden/`). The C source, flags, link script and the bytes' SHA-256
  pin are committed; `dsp/target/build.sh` re-derives the bytes locally and fails on any
  difference. A reviewer who changes the C must rebuild and update the pin and the patch
  set in the same PR. If a CI cache for the toolchain is wanted later, that is a separate,
  shared-file change.
  *Later change (WS1, at the coordinator's request):* the `Rebuild` workflow now builds
  the pinned compiler in CI, caches it, and rebuilds every image and every hex
  `[[section]]` (`tools/toolchain/README.md#rebuilding-the-committed-code-in-ci`). The
  decision itself (GCC 16.2.0, these flags) is unchanged.

## Evidence (D6.1 spike)

All of this was run on 2026-12-02 on macOS 26 (arm64) with Apple clang.

- **The compiler builds.** `tools/toolchain/build-gcc-tic6x.sh` builds GCC 16.2.0
  (`tic6x-elf-gcc (ft991a) 16.2.0`) against binutils 2.43.1 in 5 min 22 s with 10 jobs. It
  needs about 1 GB of disk while building and 53 MB installed. Three host build fixes
  are in the script: keep `gcc/d`, `gcc/rust` and `gcc/testsuite/selftests` when pruning
  the source, and pass `--enable-host-pie`.
- **Kernel:** `dsp/target/spike/spike.c`, which is WS4's v2a wrapper logic in C. It reads
  the DNR level from 0x11832096; at level 0 it only calls `dnr_process`; otherwise it
  scales by 0.31622776, calls `dnr_process` (0x1180DA0C) and scales by 3.1622777. The
  object file is `ELF32, little endian, TMS320C6000`, with `Tag_ISA: C674x` and
  `Tag_ABI_conformance: "1.0"` (C6000 EABI).
- **Fixed address:** it is linked at **0x1181EC00**, just after the v2a wrapper's range
  (0x1181EB24–0x1181EBFF) in WS2's inferred-free gap 0x1181EB24–0x11821FFF
  (`NOTES.md` §7.3, static evidence `dnr_v2a.md` §4.5). The result is 224 bytes, seven
  32-byte fetch packets. There is no `.rodata`, `.data` or `.bss`; the link script asserts
  this.
- **Raw bytes match the ELF.** `objdump -b binary` on the extracted bytes at 0x1181EC00
  gives a listing identical, word for word, to `objdump -d` of the linked ELF (54 words).
- **Reproducible.** Two builds in different directories give identical `.o` and `.bin`. A
  separate run of `dsp/target/build.sh` reproduces the pinned SHA-256
  `2a7ac65aa90c670374ce0162c3d2caf22a77563382341e61d7f51f8efde41888`
  (`dsp/target/spike/spike.sha256`).
- **The calling convention matches the DNR call site** (`NOTES.md` §8.2), both from the
  listing and from GCC's own definition (`gcc/config/c6x/c6x.h`):

  | convention at the call site | GCC c6x | spike listing |
  |---|---|---|
  | argument 1 (buf) in A4 | `argument_registers` = A4, B4, A6, B6, … | buf taken from A4 (`or 0,a4,a7`), passed to `dnr_process` in A4 (`or 0,a7,a4` in the call packet) |
  | return address in B3 | `RETURN_ADDR_REGNO = B3` | B3 saved at entry (`stw b3,*+b15(16)`), the call sets B3 (`addkpc …,b3`), restored before `b .S2 b3` |
  | SP = B15, 8-byte aligned, `*SP` free | `STACK_POINTER_REGNUM = B15`, `STACK_BOUNDARY 64` | 16-byte frame (`sub b15,16,b15` … `addk 16,b15`); writes only at and above the new SP + 8, so `*SP` stays free as the TI convention requires |
  | DP = B14 belongs to the image | B14 fixed (`FIXED_REGISTERS`) | B14 never read or written (`-msdata=none`) |
  | A10–A15, B10–B14 callee-saved | `CALL_USED_REGISTERS` = 0 for A10–A15 and B10–B13 | none of them is written; nothing is held in a register across the call (buf is reloaded from the frame) |
  | interrupt state | — | no `mvc`, `dint` or `rint`: CSR/GIE untouched |

  At level 0 it makes a **tail call**: `b .S1 dnr_process` with B3 and SP restored in the
  delay slots, so `dnr_process` returns straight to `audio_chain`. That is legal in the
  EABI, and it is exactly what the call site expects.
- **Code quality.** GCC did not software-pipeline the 48-sample loops (no `sploop` at
  `-O2`, `-O3` or with `-fmodulo-sched`). Each loop costs about 11 cycles per sample,
  the same as WS4's hand-written loop. The budget (`NOTES.md` §11) leaves about 80–150
  MIPS in the worst mode, which is about 320k cycles per 4 ms block. That is far above
  the about 4k cycles per block that the FTX-1 estimate gives for stage B, even at 10×
  that.

## Consequences

- No vendor binary runs and no licence acceptance is needed; the maintainer's decision is
  only whether to accept this ADR.
- A first-time build of the compiler takes about five minutes and 1 GB of disk while
  building (53 MB installed).
- GCC's c6x scheduling is less tuned than TI's (no software pipelining of the quality TI's
  compiler gets). Kernel cycle counts must be estimated from our own listings (D6.4).
- Kernels that use `expf`, `memset` or `memcpy` (WS5's Wiener NR does) need our own
  freestanding implementations or newlib pieces: decided in D6.4.
