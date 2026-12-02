#!/usr/bin/env bash
# Build the GCC C cross-compiler for the FT-991A DSP (TI C674x, tic6x-elf, little-endian)
# from pinned upstream sources, outside the repository (ADR 0007).
#
#   tools/toolchain/build-gcc-tic6x.sh
#
# Needs: the pinned GNU binutils 2.43.1 for tic6x-elf (tools/toolchain/README.md), a host
# C/C++ compiler, make, curl, xz, bzip2 and the zlib headers. Installs into
# $FT991A_TOOLCHAINS/gcc-16.2.0-tic6x (default ~/.cache/ft991a-toolchains). Only the C
# front end and libgcc are built; the build directory is removed afterwards, since a full
# GCC build tree is large.
set -euo pipefail

GCC_VERSION=16.2.0
GCC_SHA256=e6738e29597f733270731aa90600f37ffdc045079dfc27ec7e8192cc81085c3e
# Host libraries, built in-tree. Versions and tarballs are the ones GCC's own
# contrib/download_prerequisites pins; SHA-512s there match these SHA-256s.
GMP=gmp-6.3.0.tar.bz2
GMP_SHA256=ac28211a7cfb609bae2e2c8d6058d66c8fe96434f740cf6fe2e47b000d1c20cb
MPFR=mpfr-4.2.2.tar.bz2
MPFR_SHA256=9ad62c7dc910303cd384ff8f1f4767a655124980bb6d8650fe62c815a231bb7b
MPC=mpc-1.3.1.tar.gz
MPC_SHA256=ab642492f5cf882b74aa0cb730cd410a81edcdbec895183ce930e706c1c759b8

ROOT=${FT991A_TOOLCHAINS:-$HOME/.cache/ft991a-toolchains}
BINUTILS=${FT991A_TOOLCHAIN_BIN:-$ROOT/binutils-2.43.1/bin}
PREFIX=$ROOT/gcc-$GCC_VERSION-tic6x
SRC=$ROOT/src
BUILD=$ROOT/build-gcc-tic6x
JOBS=${JOBS:-8}

for tool in as ld ar ranlib nm objcopy objdump readelf strip; do
  if [ ! -x "$BINUTILS/tic6x-elf-$tool" ]; then
    echo "missing $BINUTILS/tic6x-elf-$tool: build binutils first (tools/toolchain/README.md)" >&2
    exit 1
  fi
done

fetch() {  # fetch <url> <file> <sha256>
  if [ ! -f "$SRC/$2" ]; then
    curl -fL --proto '=https' -o "$SRC/$2.part" "$1"
    mv "$SRC/$2.part" "$SRC/$2"
  fi
  echo "$3  $SRC/$2" | shasum -a 256 -c -
}

mkdir -p "$SRC"
fetch "https://ftp.gnu.org/gnu/gcc/gcc-$GCC_VERSION/gcc-$GCC_VERSION.tar.xz" \
  "gcc-$GCC_VERSION.tar.xz" "$GCC_SHA256"
fetch "https://gcc.gnu.org/pub/gcc/infrastructure/$GMP" "$GMP" "$GMP_SHA256"
fetch "https://gcc.gnu.org/pub/gcc/infrastructure/$MPFR" "$MPFR" "$MPFR_SHA256"
fetch "https://gcc.gnu.org/pub/gcc/infrastructure/$MPC" "$MPC" "$MPC_SHA256"

# Extract only what a C-only cross compiler needs: no testsuite, no other front ends or
# their run-time libraries (saves about 1.5 GB). None of this changes the compiler's output.
# gcc/d and gcc/rust stay: genhooks reads their target-hook definitions even for C only.
G=$SRC/gcc-$GCC_VERSION
if [ ! -d "$G" ]; then
  excludes=()
  for d in testsuite ada go fortran m2 cobol algol68 ga68 objc objcp po; do
    excludes+=("--exclude=gcc-$GCC_VERSION/gcc/$d")
  done
  for d in libstdc++-v3 libgo libgomp libphobos libgfortran libgrust libsanitizer libffi \
           libquadmath libitm libatomic libvtv libgcobol libobjc libgm2 libssp libga68 \
           libada gnattools gotools libcc1 maintainer-scripts; do
    excludes+=("--exclude=gcc-$GCC_VERSION/$d")
  done
  tar -C "$SRC" -xJf "$SRC/gcc-$GCC_VERSION.tar.xz" "${excludes[@]}"
  # The build runs GCC's self-tests, which read this one small testsuite directory.
  tar -C "$SRC" -xJf "$SRC/gcc-$GCC_VERSION.tar.xz" "gcc-$GCC_VERSION/gcc/testsuite/selftests"
fi
for lib in "$GMP" "$MPFR" "$MPC"; do
  dir=${lib%.tar.*}
  [ -d "$SRC/$dir" ] || tar -C "$SRC" -xf "$SRC/$lib"
  ln -sfn "$SRC/$dir" "$G/${dir%%-*}"   # gcc-16.2.0/{gmp,mpfr,mpc}
done

rm -rf "$BUILD"
mkdir -p "$BUILD"
cd "$BUILD"
# One multilib only: little-endian C674x, the FT-991A DSP. No debug info in the compiler
# itself (CFLAGS/CXXFLAGS) to keep the build tree small; it does not affect target code.
# --enable-host-pie is explicit because gcc/ turns it on by itself on macOS but libiberty
# does not, and the link of cc1 then looks for libiberty's missing pic/ archive.
PATH="$BINUTILS:$PATH" \
CFLAGS="-O2" CXXFLAGS="-O2" \
"$G/configure" \
  --target=tic6x-elf --prefix="$PREFIX" \
  --with-arch=c674x --disable-multilib \
  --with-as="$BINUTILS/tic6x-elf-as" --with-ld="$BINUTILS/tic6x-elf-ld" \
  --enable-languages=c --without-headers --with-newlib \
  --disable-nls --disable-shared --disable-threads --disable-lto --disable-plugin \
  --disable-libssp --without-isl --without-zstd --with-system-zlib --enable-host-pie \
  --disable-werror --with-pkgversion="ft991a" --with-bugurl="https://gcc.gnu.org/bugs/"
PATH="$BINUTILS:$PATH" make -j"$JOBS" MAKEINFO=true all-gcc all-target-libgcc
PATH="$BINUTILS:$PATH" make MAKEINFO=true install-strip-gcc install-strip-target-libgcc
cd "$ROOT"
rm -rf "$BUILD"
"$PREFIX/bin/tic6x-elf-gcc" --version | head -1
