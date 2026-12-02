# Scope layouts (`patches/scope-layout/`, WS8)

Tap-to-cycle scope layouts, approved by the maintainer on 2026-12-02. TFT (display) only.
It ships in stages, one pull request each:

- **S1 (this set):** a tap on the scope is caught inside the TFT and cycles a state byte.
  Nothing is drawn differently, and nothing new is sent to MAIN.
- **S2:** a run-time layout engine with state 1 (stock) and state 2 (compact).
- **S3:** states 3 and 4 (full screen), and the meter coming back during transmit.

| file | what |
|---|---|
| `scope-layout.toml` | S1: hit area over the scope, the hit-path filter, and the state byte |
| `bench-trace.toml` | **bench only, never released**: the same set with the counter moved onto `tft-waterfall`'s trace-mode byte (0x0C001802), so each scope tap visibly steps the trace (averaged, peak-hold, raw, raw). Build it *instead of* `scope-layout.toml`, with `../tft-waterfall/tft-waterfall.toml`. Not with the frame-0x21 settings copy (#62), which rewrites that byte every sweep: **`ft991a build` refuses that combination**, because the set claims the pad word 0x0C001290 (tag `S1BT`, never executed) where #62 places its settings refresh. |

The design, the geometry of all four states, the touch path and the evidence are in
[`analysis/tft/scope_layouts.md`](../../analysis/tft/scope_layouts.md).

## Credit

The compact layout (state 2, planned for S2) follows **M0OAI**'s bench-tested "Patch C" in
[FT991A-Waterfall-Envy](https://github.com/M0OAI/FT991A-Waterfall-Envy), MIT licence.

- We used their documentation to find the layout and checked every fact against our own
  disassembly.
- Our code is written from scratch (hard rule 5). None of their code, patch files or
  derived images are in this repository.

## What S1 changes

- **Hit-area table 0** (main screen, 0x0C258E50) gets a fifth entry: code 0xF0 over the
  stock scope frame (x 2…317, y 137…197). Its count at 0x0C258E54 goes from 4 to 5. The
  four soft keys are unchanged, and no other table changes.
- **Hit path of the hit test 0x0C01D9F0** (16 bytes at 0x0C01DB34): it calls a 64-byte
  filter at 0x0C001C00, then returns through the stock epilogue.
  - For any other code, the filter gives exactly the stock hit result.
  - For 0xF0 it gives the stock **miss** result. Both press paths then do what they do on
    stock for a scope tap: nothing is queued for MAIN.
  - On touch-down only, it also advances the state byte at 0x0C001B80 (0 → 1 → 2 → 3 → 0).
    Holding or sliding a finger does not advance it again.
- **State byte 0x0C001B80:** 0 at power-on (state 1, stock). Nothing reads it in S1.
- **Pad allocation:** 0x0C001B80–0x0C001FFF belongs to this set. S1 uses 0x0C001B80 and
  0x0C001C00–0x0C001C3F.

Combined with `tft-waterfall`, no bytes overlap and the order does not matter.

## Pins (TFT V02-00)

| build | SHA-256 |
|---|---|
| `scope-layout.toml` | `a2f825c608d7fb26c0755bddfaa7077e4ec59dd7451c5b092ef9997f64baa7db` |
| `scope-layout.toml` + `../tft-waterfall/tft-waterfall.toml` | `3c1cae694188379b5799e3f37056d3f72cfa7818cb3195897dfa547bdbfec440` |
| `bench-trace.toml` + `../tft-waterfall/tft-waterfall.toml` (bench only) | refused by `ft991a build` since #62 (the frame-0x21 settings refresh rewrites the trace byte) |

The golden test `tests/golden/test_scope_layout.py` checks these pins, and checks the
table against a model of the stock hit test. It also checks that `bench-trace.toml` differs
from `scope-layout.toml` only in the 4-byte state-address literal at 0x0C001C3C.

## Bench

[`docs/bench/scope-layout.md`](../../docs/bench/scope-layout.md) (draft). It confirms that
taps on the scope are caught and that nothing else changes.

## Not yet known

- **Transmit state on the TFT** (needed for S3) is **not verified**. Frame 0x21 stops
  during transmit, and the common block carries no transmit bit (design note §4).
- That the pad is writable at run time is inferred, as for `tft-waterfall`'s settings.
