# Toolchains (built outside the repository)

Nothing here is vendored. Toolchains are built from pinned upstream sources into
`~/.cache/ft991a-toolchains/`. To use another location, set `FT991A_TOOLCHAIN_BIN` to the
`bin` directory.

| File | Purpose |
|---|---|
| `assemble.py` | Assembles C674x (`tic6x`), H8SX (`h8300-sx`) or SH-2A (`sh2a`, the TFT CPU) source into the locked `asm` values that patch sets carry (`patches/README.md#values`), and re-checks them. |
| `build-binutils.sh` | Downloads, checks and builds the pinned GNU binutils for every target the project reads (below). |
| `build-gcc-tic6x.sh` | Builds the GCC C cross-compiler for the DSP (ADR 0007); see [below](#gcc-1620-for-tic6x-c-compiler-for-the-dsp). |
| `ghidra.sh` | Installs the pinned Ghidra and imports a raw image with its headless analyser, optionally exporting the function list (`ghidra/ExportFunctions.java`); see [below](#ghidra-headless-import-optional). |
| `check_sections.py` | Requires every `[[section]]` in the patch sets that is not an `asm` value to be the rebuilt bytes of a `dsp/target` image (at its pinned address and SHA-256) or zero fill. |
| `rebuild-check.sh` | Rebuilds every `dsp/target` image, re-assembles every `asm` value and runs `check_sections.py`: see [below](#rebuilding-the-committed-code-in-ci). |

## Building the toolchains

```sh
tools/toolchain/build-binutils.sh                 # every target
tools/toolchain/build-binutils.sh tic6x-elf sh-elf # only these
tools/toolchain/build-binutils.sh --help
```

| target | CPU it reads |
|---|---|
| `tic6x-elf` | FT-991A and FTDX10 DSP (TI C674x) |
| `h8300-elf` | FT-991A and FTDX10 MAIN (Renesas H8SX) |
| `sh-elf` | FT-991A TFT display (SH-2A) |
| `rx-elf` | FTX-1 MAIN, FTDX10 AF CPU (Renesas RX) |
| `arm-none-eabi` | FTX-1 and FTDX10 display CPUs, FTX-1 IFDSP control core (ARM, Thumb) |
| `xtensa-elf` | FTX-1 IFDSP DSP core (NXP RT600 HiFi4); see below |

Each target gets `as`, `ld`, `objdump` and the other binutils programs, installed as
`<target>-<program>` in `~/.cache/ft991a-toolchains/binutils-2.43.1/bin`. This is where
`assemble.py` looks. Set `FT991A_TOOLCHAINS` to build somewhere else (`build-gcc-tic6x.sh`
reads the same variable); `assemble.py` then needs
`FT991A_TOOLCHAIN_BIN=<root>/binutils-2.43.1/bin`. The script:

- checks every download against the SHA-256 pinned in the script before using it, and stops
  on a mismatch;
- skips a target already installed at this version, so re-running it is cheap;
- deletes each build tree after a successful install (pass `--keep-build` to keep them), and
  writes each target's configure and make output to `<root>/build-<target>.log`;
- never writes inside the repository.

It needs bash, curl, `tar` with xz support, make, a C compiler and the zlib headers. On macOS
these are the Xcode command-line tools. On Debian or Ubuntu, install `build-essential` and
`zlib1g-dev`.

### Pinned sources

| Source | SHA-256 |
|---|---|
| `https://ftp.gnu.org/gnu/binutils/binutils-2.43.1.tar.xz` | `13f74202a3c4c51118b797a39ea4200d3f6cfbe224da6d1d95bb938480132dfd` |
| Zephyr `sdk-ng` at `f476930f661130f14e7e03250abf1d884da5e122`, `overlays/xtensa_nxp_rt600_adsp/binutils/bfd/xtensa-modules.c` | `9e218b19033b93ad53b042f86a643034033a2322cfd09c138592c6255e53f372` |
| the same, `…/binutils/include/xtensa-config.h` | `bcaa9993e9accc74cb80443051c043e4fa2cd38c63227c405a4a8f56f691dfaf` |

The binutils tarball's GNU signature (`.sig`, made with key
`3A24BC1E8FB409FA9F14371813FCEF89DD9E3C4F`, the binutils maintainer) was checked against
`gnu-keyring.gpg` when this hash was pinned. The two overlay files are Apache-2.0 and come
from the Zephyr project, fetched from `raw.githubusercontent.com` at that commit.

### The Xtensa target is one core configuration

Xtensa binutils have the processor configuration compiled in. The script builds `xtensa-elf`
from a separate copy of the source, with the two overlay files above copied over it. The
result decodes the RT600 HiFi4 core only (`analysis/ftx1/scripts/README_tools.txt`
explains how that core was identified). The installed configuration is recorded in
`binutils-2.43.1/share/ft991a/xtensa-elf.config`, and the script rebuilds the target if
that record does not match.

### Fresh-machine run

Run on 2026-12-02 on macOS (arm64, Apple clang) into an empty `FT991A_TOOLCHAINS`. It
downloaded the tarball and overlay files, checked their hashes and built all six targets.
It took 24.5 minutes on a machine that was busy with other work at the time (about 3 to 5
minutes per target). Afterwards it had 123 MB installed and 409 MB in `src/` (the tarball
and the unpacked source, kept for later runs). A second run skipped every target in under
a second. `uv run pytest tests/test_assembler.py`, run against the fresh `bin`, passed
with no skips. `xtensa-elf-objdump -m xtensa` decodes HiFi4 code (`36 41 00` →
`entry a1, 32`). Linux has not been tried.

### Not included

GCC for tic6x is built separately, by `build-gcc-tic6x.sh` (below). Ghidra is optional and
has its own script, `ghidra.sh` (below).

### Notes

- `--with-system-zlib` is required on recent macOS. The bundled zlib does not compile
  against the current SDK.
- `MAKEINFO=true` skips the manuals, so `makeinfo` is not needed.
- After a build, `uv run pytest tests/test_assembler.py` runs the assembler and
  disassembler checks instead of skipping them.

## Ghidra headless import (optional)

`ghidra.sh` wraps Ghidra's headless analyser for the CPUs Ghidra knows. Ghidra has no H8SX
or TI C6000 processor, so the FT-991A MAIN and DSP stay with binutils; Ghidra is useful
for the TFT (SH-2A) and the FTX-1 ARM and Xtensa cores.

```sh
tools/toolchain/ghidra.sh install                  # download, check and unpack Ghidra 12.2
tools/toolchain/ghidra.sh languages 'SH-2A\|xtensa'  # Ghidra language IDs
tools/toolchain/ghidra.sh import --preset tft \
    --functions analysis/tft/out/ghidra-functions.csv firmware/…/TFT_AH067M_V02-00.bin
tools/toolchain/ghidra.sh import --processor ARM:LE:32:Cortex --base 0x08000000 <raw image>
```

| Pinned | SHA-256 |
|---|---|
| `ghidra_12.2_PUBLIC_20261016.zip` from the NationalSecurityAgency/ghidra GitHub release `Ghidra_12.2_build` | `2c2cd776db3c1f6a097ba418922378ac3649cadd5e844a6f5f088ae628a7be67` (the value in the release notes and the asset digest) |

- **Where things go.** Ghidra unpacks to `~/.cache/ft991a-toolchains/ghidra-12.2/` (878 MB;
  the 570 MB zip stays in `src/`). Projects default to
  `~/.cache/ft991a-toolchains/ghidra-projects/`. A project or `--functions` path that git
  would track is refused before anything is written, because both are derived from
  firmware (hard rule 1). The git-ignored `analysis/*/out/` directories are accepted.
- **Raw images only.** The image is loaded with Ghidra's `BinaryLoader` at `--base`.
  `--preset tft` is SH-2A big-endian at 0x0C000000, the TFT image's load address
  (`src/ft991a/tft_images.py`). Decode a `.SFL` or split a DSP `.dat` first.
- **Java.** Ghidra 12.2 needs JDK 25 or later (`application.java.min`). The script checks
  `JAVA_HOME` (or `java` on `PATH`, or macOS `java_home`) before Ghidra starts, so an
  unattended run fails with a message instead of waiting at Ghidra's prompt for a JDK.
- **`--functions CSV`** runs `ghidra/ExportFunctions.java` after analysis and writes
  `address,name,size` for every function, for comparison with the symbol database.
- **Verified so far (2026-12-02, macOS arm64):** download and hash check, unpack, the
  idempotent second `install`, `languages`, every argument and path refusal, the Java check
  (JDK 21 refused, JDK 26 accepted), and `ExportFunctions.java` compiling against Ghidra
  12.2's jars with `javac --release 25`. **Not yet run:** an actual `import`. Ghidra is a
  prebuilt third-party program, and hard rule 2 forbids agents to execute third-party
  binaries, so the first import is a maintainer step (it analyses the image statically;
  nothing in the image runs).

## GCC 16.2.0 for tic6x (C compiler for the DSP)

[ADR 0007](../../docs/adr/0007-dsp-c-compiler.md) chose GCC's C6X back end for WS6's C
kernels. `build-gcc-tic6x.sh` builds it, C only, on top of the binutils above, into
`~/.cache/ft991a-toolchains/gcc-16.2.0-tic6x/` (`FT991A_TOOLCHAINS` moves the root).

| Source | SHA-256 |
|---|---|
| `https://ftp.gnu.org/gnu/gcc/gcc-16.2.0/gcc-16.2.0.tar.xz` | `e6738e29597f733270731aa90600f37ffdc045079dfc27ec7e8192cc81085c3e` |
| `https://gcc.gnu.org/pub/gcc/infrastructure/gmp-6.3.0.tar.bz2` | `ac28211a7cfb609bae2e2c8d6058d66c8fe96434f740cf6fe2e47b000d1c20cb` |
| `https://gcc.gnu.org/pub/gcc/infrastructure/mpfr-4.2.2.tar.bz2` | `9ad62c7dc910303cd384ff8f1f4767a655124980bb6d8650fe62c815a231bb7b` |
| `https://gcc.gnu.org/pub/gcc/infrastructure/mpc-1.3.1.tar.gz` | `ab642492f5cf882b74aa0cb730cd410a81edcdbec895183ce930e706c1c759b8` |

When these hashes were pinned (2026-12-02), the GCC tarball's GNU signature (`.sig`, key
`7F74F97C103468EE5D750B583AB00996FC26A641`, a GCC release manager) was checked with
`gpgv --keyring gnu-keyring.gpg`. The three libraries match the SHA-512s in GCC's own
`contrib/prerequisites.sha512`.

```sh
tools/toolchain/build-gcc-tic6x.sh          # JOBS=<n> sets make's parallelism (default 8)
dsp/target/build.sh spike                   # then: build and check the D6.1 spike
```

Notes:

- Only the C front end and libgcc are built, for one multilib (little-endian, `-march=c674x`).
  The script extracts the source without the testsuite or other front ends, and deletes
  its build directory when done.
- The compiler is built without debug information (`CFLAGS=-O2`). That affects only the
  compiler's size, not the code it generates.
- Verified on macOS (arm64) with Apple clang: 5 min 22 s with `JOBS=10`, 53 MB installed.
  `--enable-host-pie` is needed there (see the script). Linux is untested.

## Rebuilding the committed code in CI

The guard lets a patch set carry hex for our own code: an `asm` value's `bytes` and a
compiled `[[section]]`'s `data` (`src/ft991a/guard.py`). `rebuild-check.sh` proves that hex
comes from our sources:

1. `dsp/target/build.sh` for every image: two identical builds, and bytes, section layout
   and symbol map equal to the committed pins;
2. `assemble.py check` over every patch set: each `asm` value re-assembles to its bytes;
3. `check_sections.py` over every patch set: each `[[section]]` that is not an `asm` value
   is a rebuilt image or zero fill. Anything else is refused, so data tables (pointer
   words, descriptors) are written as `asm` values (`.long`, `.byte`) and re-assembled
   too: every non-zero byte a section carries is rebuilt or re-assembled.

```sh
tools/toolchain/build-binutils.sh tic6x-elf h8300-elf sh-elf
tools/toolchain/build-gcc-tic6x.sh
tools/toolchain/rebuild-check.sh
```

The `Rebuild` workflow (`.github/workflows/rebuild.yml`) runs exactly these on
`ubuntu-latest` for every pull request and for pushes to `integration` and `main`. It caches
the installed `binutils-2.43.1` and `gcc-16.2.0-tic6x` directories under a key that names
both versions and hashes both build scripts (which hold every source URL and SHA-256), so a
changed pin or script builds afresh. A run that misses the cache builds the toolchains
first; restore and save are separate steps, so a fresh build is kept even if the check
then fails.
