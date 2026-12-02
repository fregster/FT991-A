# Toolchains (built outside the repository)

Nothing here is vendored. Toolchains are built from pinned upstream sources into
`~/.cache/ft991a-toolchains/`. To use another location, set `FT991A_TOOLCHAIN_BIN` to the
`bin` directory.

| File | Purpose |
|---|---|
| `assemble.py` | Assembles C674x (`tic6x`), H8SX (`h8300-sx`) or SH-2A (`sh2a`, the TFT CPU) source into the locked `asm` values that patch sets carry (`patches/README.md#values`), and re-checks them. |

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
