# Scope spans 5/10/20 kHz (`patches/scope-spans/`, WS8)

WS8 D8.3 item 1, approved by the maintainer on 2026-12-02. MAIN only.

Stock MAIN V02-07 already holds the menu strings, scope parameters and span tables for
5, 10 and 20 kHz, but menu 116 SCP SPAN FREQ and CAT `EX116` stop at index 3 (50 kHz).
This patch set lowers those two limits to index 0. Evidence:
`analysis/tft/display_options.md` §11 and `analysis/main/menu.md` §3.

| address | stock | patched | what |
|---|---|---|---|
| 0x17F80 | `a8 03 44 02 f8 03` (`cmp.b #3,r0l; bcc +2; mov.b #3,r0l`) | `a8 10 45 02 f8 00` (`cmp.b #0x10,r0l; bcs +2; mov.b #0,r0l`) | menu decrement clamp: stop at 0, and catch the wrap from 0 (0xFF), which a plain `cmp #0` would not |
| 0x1DD2C | `79 23 00 03` (`cmp.w #3,r3`) | `79 23 00 00` (`cmp.w #0,r3`) | `EX116` set accepts `00`–`07` |

The increment clamp (≤ 7), the default (100 kHz) and the `EX116` read are unchanged.
Replacement words are locked GNU binutils 2.43.1 output (`assemble.py check`).

**Known limitation:** the TFT has no span-label bitmaps for 5/10/20 kHz, so both span
labels under the scope are blank at those spans (`display_options.md` §4.4). Markers are
positioned correctly. A label patch is a possible later TFT item.

## Pin

| file | output SHA-256 | size |
|---|---|---|
| `scope-spans.toml` | `29d9cfb3163acbdb03a100e3486e7c482d5ee26c2bdb8bafea50ab12ac0bb7fc` | 716 524 |

`tests/golden/test_scope_spans.py` checks the pin, the evidence links, reproducibility and
that the flash image changes only at the 5 declared bytes that differ (0x17F81, 0x17F82,
0x17F85, 0x1DD2F).

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/scope-spans/scope-spans.toml -o build
```

Flash with the official MAIN updater as described in `docs/bench/scope-spans.md`.
Rollback is the stock `AH067_V0207.SFL` through the same updater.

## CAT manual note

With this set, `EX116` takes `00` (5 kHz), `01` (10 kHz) and `02` (20 kHz) in addition to the
documented `03`–`07`. This is a documented vendor extension of the range, not a new command.
