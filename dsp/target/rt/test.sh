#!/usr/bin/env bash
# Host test for dsp/target/rt: our expf, memset, memcpy and memmove against the host C
# library. Run by dsp/target/build.sh before any image that links the runtime.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
cc=${CC:-cc}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# Compile the runtime under prefixed names (rt_expf, ...) so it cannot clash with libc.
for f in expf string; do
  "$cc" -std=c99 -O2 -Wall -Wextra -Werror -ffp-contract=off -fno-builtin \
    -Dexpf=rt_expf -Dmemset=rt_memset -Dmemcpy=rt_memcpy -Dmemmove=rt_memmove \
    -I"$here/include" -c "$here/$f.c" -o "$tmp/$f.o"
done
"$cc" -std=c99 -O2 -Wall -Wextra -Werror -ffp-contract=off -c "$here/test_rt.c" -o "$tmp/test.o"
"$cc" -o "$tmp/test_rt" "$tmp/test.o" "$tmp/expf.o" "$tmp/string.o" -lm
"$tmp/test_rt"
