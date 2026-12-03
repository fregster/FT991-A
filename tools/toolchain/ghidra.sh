#!/usr/bin/env bash
# Install the pinned Ghidra and import a raw firmware image with its headless analyser.
#
#   tools/toolchain/ghidra.sh install
#   tools/toolchain/ghidra.sh languages [PATTERN]
#   tools/toolchain/ghidra.sh import [options] FILE
#
# import options:
#   --preset NAME       processor and load address for a known image (see below)
#   --processor ID      a Ghidra language ID, for example SuperH:BE:32:SH-2A
#   --base ADDR         load address of the first byte of FILE (hex, 0x...)
#   --name NAME         program name in the project (default: FILE's base name)
#   --project DIR       Ghidra project directory (default: $FT991A_TOOLCHAINS/ghidra-projects)
#   --functions CSV     after analysis, write address,name,size of every function to CSV
#   --no-analysis       import only
#
# Presets:
#   tft   FT-991A TFT display image (TFT_AH067M_*.bin): SH-2A big-endian at 0x0C000000
#
# Ghidra has no H8SX or TI C6000 processor, so the FT-991A MAIN and DSP are read with
# binutils (build-binutils.sh) instead. Raw images only: decode a .SFL or split a DSP .dat
# first. Ghidra reads the file; nothing in it is executed (CLAUDE.md rule 2).
#
# Ghidra goes under $FT991A_TOOLCHAINS (default ~/.cache/ft991a-toolchains), next to
# binutils: the release zip in src/ (checked against the SHA-256 pinned below), the
# install in ghidra-<version>/. Projects and exports derived from firmware must stay out of
# the repository (CLAUDE.md rule 1): an output path that git would track is refused.
#
# Needs: bash, curl, unzip and the JDK that Ghidra 12.2 requires: 25 or later (JAVA_HOME,
# or java on PATH). It is checked before Ghidra starts, so Ghidra never stops to ask for one.

set -euo pipefail

GHIDRA_VERSION=12.2
GHIDRA_ZIP=ghidra_${GHIDRA_VERSION}_PUBLIC_20261016.zip
GHIDRA_URL="https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_${GHIDRA_VERSION}_build/${GHIDRA_ZIP}"
# The SHA-256 published in the release notes (and as the GitHub asset digest).
GHIDRA_SHA256=2c2cd776db3c1f6a097ba418922378ac3649cadd5e844a6f5f088ae628a7be67

ROOT="${FT991A_TOOLCHAINS:-${HOME}/.cache/ft991a-toolchains}"
HOME_DIR="${ROOT}/ghidra-${GHIDRA_VERSION}"
SRC="${ROOT}/src"
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SCRIPTS="${HERE}/ghidra"

usage() {
  sed -n '2,/^$/s/^# \{0,1\}//p' "$0"
  exit "${1:-0}"
}

die() {
  echo "ghidra: $*" >&2
  exit 1
}

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | cut -d' ' -f1
  else
    shasum -a 256 "$1" | cut -d' ' -f1
  fi
}

install_ghidra() {
  local zip="${SRC}/${GHIDRA_ZIP}" got tmp
  if [[ -x "${HOME_DIR}/support/analyzeHeadless" ]]; then
    echo "already installed: ${HOME_DIR}"
    return
  fi
  mkdir -p "$SRC"
  if [[ ! -f "$zip" || "$(sha256_of "$zip")" != "$GHIDRA_SHA256" ]]; then
    echo "downloading ${GHIDRA_URL}"
    curl --fail --location --silent --show-error --proto '=https' --tlsv1.2 \
      --output "${zip}.part" "$GHIDRA_URL"
    got=$(sha256_of "${zip}.part")
    if [[ "$got" != "$GHIDRA_SHA256" ]]; then
      rm -f "${zip}.part"
      die "SHA-256 mismatch for ${GHIDRA_URL}: got ${got}, pinned ${GHIDRA_SHA256}"
    fi
    mv "${zip}.part" "$zip"
  fi
  tmp=$(mktemp -d "${ROOT}/ghidra-unpack.XXXXXX")
  unzip -q "$zip" -d "$tmp"
  mv "${tmp}/ghidra_${GHIDRA_VERSION}_PUBLIC" "$HOME_DIR"
  rmdir "$tmp"
  echo "installed ${HOME_DIR}"
}

need_ghidra() {
  [[ -x "${HOME_DIR}/support/analyzeHeadless" ]] ||
    die "Ghidra ${GHIDRA_VERSION} is not installed: run '$0 install'"
}

# need_java: a JDK at least as new as Ghidra's application.java.min, found before Ghidra
# starts (an unattended run must not stop at Ghidra's prompt for a JDK path).
need_java() {
  local min java version
  min=$(sed -n 's/^application\.java\.min=//p' "${HOME_DIR}/Ghidra/application.properties")
  if [[ -z "${JAVA_HOME:-}" && -x /usr/libexec/java_home ]]; then
    JAVA_HOME=$(/usr/libexec/java_home -v "${min}+" 2>/dev/null) || JAVA_HOME=""
  fi
  java=${JAVA_HOME:+${JAVA_HOME}/bin/}java
  command -v "$java" >/dev/null 2>&1 || die "no java found: set JAVA_HOME to a JDK ${min} or later"
  version=$("$java" -XshowSettings:properties -version 2>&1 |
    sed -n 's/^ *java\.specification\.version = //p')
  [[ "${version%%.*}" -ge "$min" ]] ||
    die "${java} is Java ${version}; Ghidra ${GHIDRA_VERSION} needs ${min} or later (set JAVA_HOME)"
  [[ -z "${JAVA_HOME:-}" ]] || export JAVA_HOME
}

# refuse_tracked PATH: firmware-derived output may not land where git would commit it.
# Checked from the nearest existing parent, so nothing is created for a refused path.
refuse_tracked() {
  local path=$1 parent
  [[ $path == /* ]] || path="${PWD}/${path}"
  parent=$(dirname "$path")
  while [[ ! -d "$parent" ]]; do
    parent=$(dirname "$parent")
  done
  if git -C "$parent" rev-parse --is-inside-work-tree >/dev/null 2>&1 &&
    ! git -C "$parent" check-ignore -q --no-index "$path"; then
    die "${path} is inside a git work tree and not ignored; write it outside the repository"
  fi
}

languages() {
  need_ghidra
  local pattern=${1:-.}
  find "${HOME_DIR}/Ghidra/Processors" -name '*.ldefs' -print0 |
    xargs -0 grep -ho 'id="[^"]*"' | sed 's/^id="//; s/"$//' | sort -u | grep -i -- "$pattern"
}

import_image() {
  local processor="" base="" name="" project="${ROOT}/ghidra-projects" functions=""
  local analysis=1 file=""
  while (($#)); do
    case $1 in
      --preset)
        [[ $# -ge 2 ]] || die "--preset needs a name"
        case $2 in
          tft) processor=SuperH:BE:32:SH-2A base=0x0C000000 ;;
          *) die "unknown preset $2 (see --help)" ;;
        esac
        shift
        ;;
      --processor | --base | --name | --project | --functions)
        [[ $# -ge 2 ]] || die "$1 needs a value"
        case $1 in
          --processor) processor=$2 ;;
          --base) base=$2 ;;
          --name) name=$2 ;;
          --project) project=$2 ;;
          --functions) functions=$2 ;;
        esac
        shift
        ;;
      --no-analysis) analysis=0 ;;
      -h | --help) usage ;;
      -*) die "unknown option $1 (see --help)" ;;
      *)
        [[ -z "$file" ]] || die "one FILE only"
        file=$1
        ;;
    esac
    shift
  done
  [[ -n "$file" ]] || die "import needs a FILE"
  [[ -f "$file" ]] || die "${file}: no such file"
  [[ -n "$processor" && -n "$base" ]] || die "give --preset, or --processor and --base"
  [[ $base =~ ^0x[0-9A-Fa-f]{1,8}$ ]] || die "--base must be a hex address (0x...)"
  [[ -z "$functions" || $analysis == 1 ]] || die "--functions needs analysis"
  name=${name:-$(basename "$file")}
  need_ghidra
  refuse_tracked "${project}/ft991a.gpr"
  [[ -z "$functions" ]] || refuse_tracked "$functions"
  need_java
  mkdir -p "$project"
  [[ -z "$functions" ]] || mkdir -p "$(dirname "$functions")"

  # BinaryLoader takes the base address as hex without 0x (analyzeHeadlessREADME, -loader).
  local args=(
    "$project" ft991a -import "$file" -overwrite
    -processor "$processor" -loader BinaryLoader -loader-baseAddr "${base#0x}"
    -loader-blockName "$name"
  )
  ((analysis)) || args+=(-noanalysis)
  if [[ -n "$functions" ]]; then
    args+=(-scriptPath "$SCRIPTS" -postScript ExportFunctions.java "$functions")
  fi
  "${HOME_DIR}/support/analyzeHeadless" "${args[@]}"
  [[ -z "$functions" ]] || echo "functions: ${functions}"
}

main() {
  (($#)) || usage 1
  local command=$1
  shift
  case $command in
    install) install_ghidra ;;
    languages) languages "$@" ;;
    import) import_image "$@" ;;
    -h | --help) usage ;;
    *) die "unknown command ${command} (see --help)" ;;
  esac
}

main "$@"
