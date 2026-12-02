# DSP target build (WS6)

Our C for the FT-991A DSP (TI C674x, little-endian, C6000 EABI) is compiled here into raw
bytes for patch-set `[[section]]`s. The compiler is GCC 16.2.0 for `tic6x-elf`
([ADR 0007](../../docs/adr/0007-dsp-c-compiler.md)), built outside the repository by
`tools/toolchain/build-gcc-tic6x.sh` on top of the pinned binutils 2.43.1.

| Path | What |
|---|---|
| `build.sh` | Builds one kernel directory and proves its bytes (below). |
| `<kernel>/<kernel>.c` | The C source. Our own code only (CLAUDE.md rule 5). |
| `<kernel>/<kernel>.ld` | Link script: fixed load address in WS2's free L2, stock symbols, and an assertion that nothing but `.text` is emitted. |
| `<kernel>/<kernel>.sha256` | Golden pin: SHA-256, size and load address of the raw `.text` bytes, with the compiler versions. |

```sh
tools/toolchain/build-gcc-tic6x.sh      # once: about 1 GB of disk while it builds
dsp/target/build.sh spike               # build and check against the pin
dsp/target/build.sh --update spike      # after a deliberate change: rewrite the pin
```

`build.sh` fails unless all of these hold:

1. Two builds in different directories give identical object files and bytes.
2. Disassembling the raw bytes at their load address (`objdump -b binary`) gives the same
   listing, word for word, as the linked ELF's `.text`.
3. The ELF's entry point is the first byte of `.text`, so a call site can target the
   section start. An entry that is not the only function goes in `.text.hook`, which the
   link script places first.
4. The bytes' SHA-256 equals the committed pin.

Outputs go to `build/dsp-target/<kernel>/` (git-ignored): the `.s`, `.o`, `.elf`, `.map`,
the raw `.bin` and its listing `.lst`. Never commit them.

CI does not run the compiler. The patch set carries the bytes. The golden tests prove that
those bytes build into the pinned image. This script proves, locally, that the committed C
produces those bytes.

## Kernels

| Kernel | Load address | Purpose |
|---|---|---|
| `spike` | 0x1181EC00 | D6.1 toolchain spike: WS4's v2a wrapper logic in C, to check the compiler against the DNR call-site convention. Not a patch. |
| `noop_hook` | 0x1181EC00 | D6.3 no-op hook: stock DNR, then an empty kernel. Its bytes are the hook section of `patches/dsp-noop-hook/`, and `tests/golden/test_dsp_noop_hook.py` checks them against the pin. |
