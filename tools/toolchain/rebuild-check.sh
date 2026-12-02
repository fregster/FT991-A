#!/usr/bin/env bash
# Rebuild every byte of our own code that the patch sets carry, and check it against what
# is committed. The guard (src/ft991a/guard.py) lets a patch set hold hex for assembled
# code and compiled sections; this proves that hex comes from our sources.
#
#   tools/toolchain/rebuild-check.sh
#
# Needs the pinned toolchains (tools/toolchain/README.md): binutils 2.43.1 for tic6x-elf,
# h8300-elf and sh-elf, and GCC 16.2.0 for tic6x-elf. The `rebuild` workflow builds and
# caches them. It:
#   1. builds every image under dsp/target/ with build.sh, which requires two identical
#      builds and the bytes, section layout and symbol map to equal the committed pins;
#   2. re-assembles every `asm` value in the patch sets (assemble.py check);
#   3. requires every [[section]] that is not an asm value to be the rebuilt bytes of an
#      image at its pinned address and SHA-256, or zero fill (check_sections.py).
set -euo pipefail

repo=$(cd "$(dirname "$0")/../.." && pwd)
cd "$repo"

images=()
for dir in dsp/target/*/; do
  name=$(basename "$dir")
  [ -f "$dir$name.ld" ] && images+=("$name")
done
[ "${#images[@]}" -gt 0 ] || { echo "no images under dsp/target/" >&2; exit 1; }
for name in "${images[@]}"; do
  echo "== dsp/target/build.sh $name"
  dsp/target/build.sh "$name"
done

sets=()
while IFS= read -r path; do sets+=("$path"); done < <(git ls-files 'patches/*.toml')
[ "${#sets[@]}" -gt 0 ] || { echo "no patch sets under patches/" >&2; exit 1; }
echo "== assemble.py check (${#sets[@]} patch sets)"
uv run python tools/toolchain/assemble.py check "${sets[@]}"
echo "== check_sections.py"
uv run python tools/toolchain/check_sections.py "${sets[@]}"
echo "rebuild check passed: ${#images[@]} images, ${#sets[@]} patch sets"
