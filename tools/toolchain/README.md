# Toolchains (built outside the repository)

Nothing here is vendored. Toolchains are built from pinned upstream sources into
`~/.cache/ft991a-toolchains/`. To use another location, set `FT991A_TOOLCHAIN_BIN` to the
`bin` directory.

| File | Purpose |
|---|---|
| `assemble.py` | Assembles C674x (`tic6x`), H8SX (`h8300-sx`) or SH-2A (`sh2a`, the TFT CPU) source into the locked `asm` values that patch sets carry (`patches/README.md#values`), and re-checks them. |
| `build-gcc-tic6x.sh` | Builds the GCC C cross-compiler for the DSP (ADR 0007); see [below](#gcc-1620-for-tic6x-c-compiler-for-the-dsp). |

Scripted builds for every disassembler (tic6x, h8300, rx, arm, xtensa/HiFi4) are WS1
D1.6. Until then, the manual procedure below is the reference.

## GNU binutils 2.43.1 for tic6x, h8300 and sh (assembler, linker, objdump)

| Source | SHA-256 |
|---|---|
| `https://ftp.gnu.org/gnu/binutils/binutils-2.43.1.tar.xz` | `13f74202a3c4c51118b797a39ea4200d3f6cfbe224da6d1d95bb938480132dfd` |

The tarball's GNU signature (`.sig`, made with key `3A24BC1E8FB409FA9F14371813FCEF89DD9E3C4F`,
the binutils maintainer) was checked against `gnu-keyring.gpg` when this hash was pinned.

```sh
R=~/.cache/ft991a-toolchains
mkdir -p "$R/src" && cd "$R/src"
curl -fLO https://ftp.gnu.org/gnu/binutils/binutils-2.43.1.tar.xz
echo "13f74202a3c4c51118b797a39ea4200d3f6cfbe224da6d1d95bb938480132dfd  binutils-2.43.1.tar.xz" \
  | shasum -a 256 -c -
tar xf binutils-2.43.1.tar.xz
for t in tic6x-elf h8300-elf sh-elf; do
  mkdir -p "$R/build-$t" && cd "$R/build-$t"
  ../src/binutils-2.43.1/configure --target=$t --prefix="$R/binutils-2.43.1" \
    --disable-nls --disable-werror --disable-gdb --disable-gprofng --disable-sim \
    --disable-gold --with-system-zlib --without-zstd
  make -j8 MAKEINFO=true all-gas all-binutils all-ld
  make MAKEINFO=true install-gas install-binutils install-ld
done
```

Notes:

- `--with-system-zlib` is required on recent macOS. The bundled zlib does not compile
  against the current SDK.
- `MAKEINFO=true` skips the manuals, so `makeinfo` is not needed.
- Verified on macOS (arm64) with Apple clang. Linux needs a C compiler, `make` and the
  zlib headers.
- Afterwards, `uv run pytest tests/test_assembler.py` runs the assembler/disassembler
  checks instead of skipping them.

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
