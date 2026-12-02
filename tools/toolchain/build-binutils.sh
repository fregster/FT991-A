#!/usr/bin/env bash
# Build the pinned GNU binutils this project uses, outside the repository.
#
#   tools/toolchain/build-binutils.sh [--jobs N] [--keep-build] [target ...]
#
# Targets (default: all of them):
#   tic6x-elf      FT-991A / FTDX10 DSP (TI C674x)
#   h8300-elf      FT-991A MAIN (Renesas H8SX)
#   sh-elf         FT-991A TFT display (SH-2A)
#   rx-elf         FTX-1 MAIN (Renesas RX)
#   arm-none-eabi  FTX-1 display and IFDSP control cores (ARM / Thumb)
#   xtensa-elf     FTX-1 IFDSP DSP core: built with the NXP RT600 HiFi4 core
#                  configuration from Zephyr sdk-ng, so it decodes only that core
#
# Everything goes under $FT991A_TOOLCHAINS (default ~/.cache/ft991a-toolchains):
# downloads and sources in src/, the programs in binutils-<version>/bin, which is where
# tools/toolchain/assemble.py looks. Every download is checked against the SHA-256 pinned
# below before it is used. A target that is already installed at this version is skipped.
# Build trees are deleted after a successful install unless --keep-build is given.
#
# Needs: bash, curl, tar with xz support, make, a C compiler, and zlib headers
# (macOS: the Xcode command-line tools; Debian/Ubuntu: build-essential zlib1g-dev).

set -euo pipefail

BINUTILS_VERSION=2.43.1
BINUTILS_URL="https://ftp.gnu.org/gnu/binutils/binutils-${BINUTILS_VERSION}.tar.xz"
# Pinned after checking the GNU signature (key 3A24BC1E8FB409FA9F14371813FCEF89DD9E3C4F).
BINUTILS_SHA256=13f74202a3c4c51118b797a39ea4200d3f6cfbe224da6d1d95bb938480132dfd

# Zephyr sdk-ng (Apache-2.0) core overlay for the NXP i.MX RT600 HiFi4 DSP.
OVERLAY_COMMIT=f476930f661130f14e7e03250abf1d884da5e122
OVERLAY_BASE="https://raw.githubusercontent.com/zephyrproject-rtos/sdk-ng/${OVERLAY_COMMIT}/overlays/xtensa_nxp_rt600_adsp/binutils"
OVERLAY_FILES=(
  "bfd/xtensa-modules.c 9e218b19033b93ad53b042f86a643034033a2322cfd09c138592c6255e53f372"
  "include/xtensa-config.h bcaa9993e9accc74cb80443051c043e4fa2cd38c63227c405a4a8f56f691dfaf"
)
XTENSA_CONFIG="nxp_rt600_adsp (Zephyr sdk-ng ${OVERLAY_COMMIT})"

ALL_TARGETS=(tic6x-elf h8300-elf sh-elf rx-elf arm-none-eabi xtensa-elf)

ROOT="${FT991A_TOOLCHAINS:-${HOME}/.cache/ft991a-toolchains}"
PREFIX="${ROOT}/binutils-${BINUTILS_VERSION}"
SRC="${ROOT}/src"
JOBS=""
KEEP_BUILD=0
TARGETS=()

usage() {
  sed -n '2,/^$/s/^# \{0,1\}//p' "$0"
  exit "${1:-0}"
}

die() {
  echo "build-binutils: $*" >&2
  exit 1
}

cpu_count() {
  getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4
}

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | cut -d' ' -f1
  else
    shasum -a 256 "$1" | cut -d' ' -f1
  fi
}

# fetch URL DEST SHA256: download once, and refuse a file whose hash is not the pinned one.
fetch() {
  local url=$1 dest=$2 want=$3 got
  if [[ -f "$dest" && "$(sha256_of "$dest")" == "$want" ]]; then
    return
  fi
  mkdir -p "$(dirname "$dest")"
  echo "downloading ${url}"
  curl --fail --location --silent --show-error --proto '=https' --tlsv1.2 \
    --output "${dest}.part" "$url"
  got=$(sha256_of "${dest}.part")
  if [[ "$got" != "$want" ]]; then
    rm -f "${dest}.part"
    die "SHA-256 mismatch for ${url}: got ${got}, pinned ${want}"
  fi
  mv "${dest}.part" "$dest"
}

# unpack DIR: a fresh copy of the binutils source in DIR (from the verified tarball).
unpack() {
  local dir=$1 tmp
  rm -rf "$dir"
  tmp=$(mktemp -d "${SRC}/unpack.XXXXXX")
  tar -xJf "${SRC}/binutils-${BINUTILS_VERSION}.tar.xz" -C "$tmp"
  mv "${tmp}/binutils-${BINUTILS_VERSION}" "$dir"
  rmdir "$tmp"
}

installed() {
  local target=$1 objdump="${PREFIX}/bin/${1}-objdump"
  [[ -x "$objdump" ]] || return 1
  "$objdump" --version | head -n 1 | grep -q " ${BINUTILS_VERSION}\$" || return 1
  if [[ "$target" == xtensa-elf ]]; then
    [[ "$(cat "${PREFIX}/share/ft991a/xtensa-elf.config" 2>/dev/null)" == "$XTENSA_CONFIG" ]]
  fi
}

build_target() {
  local target=$1 source="${SRC}/binutils-${BINUTILS_VERSION}" build="${ROOT}/build-${1}"
  local flags=(
    "--target=${target}" "--prefix=${PREFIX}"
    --disable-nls --disable-werror --disable-gdb --disable-gdbserver --disable-gprofng
    --disable-sim --disable-gold --with-system-zlib --without-zstd
  )
  if [[ "$target" == xtensa-elf ]]; then
    # The core configuration is compiled in, so this target gets its own patched source.
    source="${SRC}/binutils-${BINUTILS_VERSION}-xtensa-rt600"
    unpack "$source"
    local entry path sum
    for entry in "${OVERLAY_FILES[@]}"; do
      read -r path sum <<<"$entry"
      fetch "${OVERLAY_BASE}/${path}" "${SRC}/xtensa-rt600-${OVERLAY_COMMIT}/${path}" "$sum"
      cp "${SRC}/xtensa-rt600-${OVERLAY_COMMIT}/${path}" "${source}/${path}"
    done
  elif [[ ! -f "${source}/configure" ]]; then
    unpack "$source"
  fi

  echo "building ${target} (log: ${build}.log)"
  rm -rf "$build"
  mkdir -p "$build"
  (
    cd "$build"
    "${source}/configure" "${flags[@]}"
    make -j"$JOBS" MAKEINFO=true all-gas all-binutils all-ld
    make MAKEINFO=true install-gas install-binutils install-ld
  ) >"${build}.log" 2>&1 || die "${target} failed; see ${build}.log"

  local installed_version
  installed_version=$("${PREFIX}/bin/${target}-objdump" --version | head -n 1)
  [[ "$installed_version" == *" ${BINUTILS_VERSION}" ]] ||
    die "${target}: installed objdump reports '${installed_version}'"
  if [[ "$target" == xtensa-elf ]]; then
    mkdir -p "${PREFIX}/share/ft991a"
    printf '%s\n' "$XTENSA_CONFIG" >"${PREFIX}/share/ft991a/xtensa-elf.config"
    [[ $KEEP_BUILD == 1 ]] || rm -rf "$source"
  fi
  [[ $KEEP_BUILD == 1 ]] || rm -rf "$build"
  echo "installed ${target}: ${installed_version}"
}

main() {
  while (($#)); do
    case $1 in
      -h | --help) usage ;;
      --jobs)
        [[ $# -ge 2 && $2 =~ ^[1-9][0-9]*$ ]] || die "--jobs needs a positive number"
        JOBS=$2
        shift
        ;;
      --keep-build) KEEP_BUILD=1 ;;
      -*) die "unknown option $1 (see --help)" ;;
      *)
        [[ " ${ALL_TARGETS[*]} " == *" $1 "* ]] || die "unknown target $1 (see --help)"
        TARGETS+=("$1")
        ;;
    esac
    shift
  done
  ((${#TARGETS[@]})) || TARGETS=("${ALL_TARGETS[@]}")
  JOBS=${JOBS:-$(cpu_count)}

  mkdir -p "$SRC"
  fetch "$BINUTILS_URL" "${SRC}/binutils-${BINUTILS_VERSION}.tar.xz" "$BINUTILS_SHA256"
  local target
  for target in "${TARGETS[@]}"; do
    if installed "$target"; then
      echo "already installed: ${target} (binutils ${BINUTILS_VERSION})"
    else
      build_target "$target"
    fi
  done
  echo "done: ${PREFIX}/bin"
}

main "$@"
