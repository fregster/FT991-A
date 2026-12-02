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
| `scope-layout-s2.toml` | S2 piece (a), images only: repacks the WATER FALL frames 825-832 and derives the 27 state-2 images into the freed space. No code uses them yet; the engine comes in the next pieces. |
| `bench-trace.toml` | **bench only, never released**: the same set with the counter moved onto `tft-waterfall`'s trace-mode byte (0x0C001802), so each scope tap visibly steps the trace (averaged, peak-hold, raw, raw). Build it *instead of* `scope-layout.toml`, with `../tft-waterfall/tft-waterfall.toml`. It sets the settings lock (byte 3 of 0x0C001800), so the frame-0x21 settings refresh skips its copy and the taps stay. Not with `bench-window.toml` or `bench-averaged.toml`: all three write the settings block, so `ft991a build` refuses them together. |

The design, the geometry of all four states, the touch path and the evidence are in
[`analysis/tft/scope_layouts.md`](../../analysis/tft/scope_layouts.md).

## Credit

The compact layout (state 2, S2) follows **M0OAI**'s bench-tested "Patch C" in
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

## What S2 piece (a) adds

`scope-layout-s2.toml` changes only image data, so on its own the radio draws exactly as
stock (no code reads the new images until the S2 engine lands).

- **`[[repack]]`** of the WATER FALL frame images 825-832 (0x0C098A20, 0x4B560 bytes),
  re-encoded as row-RLE with the same pixels; this frees about 0x45000 bytes.
- **27 `[[image]]` records**, row maps of stock images, re-derived at build time (no image
  bytes are committed), from `analysis/tft/layout_state2.md` §4-§5:
  - six meter backgrounds and six meter bars at 30 rows (the label column and the scale
    area drop different rows, as Patch C does);
  - the two 13-row meter overlays (144, 131);
  - box 124 at 118 rows and box 145 at 36 rows;
  - the centre marker lines 152 and 167 at 71 rows;
  - the nine scope frames (825-832 and 159) at 73 rows.
- The row maps lose a few detail rows (rows 11, 26 and 28 of the six meter backgrounds'
  scale area). This is a known cosmetic loss, revisited only if the bench finds it
  unreadable.
- The frames are derived whole, not composed at run time; the pixels are the same and T7
  checks them.

`tests/test_layouts_model.py` checks that every row map follows from the state-2 record.

## Pins (TFT V02-00)

| build | SHA-256 |
|---|---|
| `scope-layout.toml` | `a2f825c608d7fb26c0755bddfaa7077e4ec59dd7451c5b092ef9997f64baa7db` |
| `scope-layout.toml` + `../tft-waterfall/tft-waterfall.toml` | `3c1cae694188379b5799e3f37056d3f72cfa7818cb3195897dfa547bdbfec440` |
| `scope-layout-s2.toml` | `e95bbaa7d9189481a1aa24aacb68fe6c9d76cbf1334bbae10aee94124937d81e` |
| `scope-layout.toml` + `scope-layout-s2.toml` | `1787ad8138a4dd9645bb0d9e987bc5d149288f04060b78ea53c47c2d1a7edb19` |
| `scope-layout.toml` + `scope-layout-s2.toml` + `../tft-waterfall/tft-waterfall.toml` | `a3a129d8f47fd9d62f798fbc7af058511f10144d4a3e58cfa4c92cd5c0ed056e` |
| `bench-trace.toml` + `../tft-waterfall/tft-waterfall.toml` (bench only) | `ffaa40ac6fea19ec215041c780aaaa74f0ca701f51905e5861cf66d8b7e04617` |

The golden test `tests/golden/test_scope_layout.py` checks these pins, and checks the
table against a model of the stock hit test. It also checks that `bench-trace.toml` differs
from `scope-layout.toml` only in the 4-byte state-address literal at 0x0C001C3C.
`tests/golden/test_scope_layout_s2.py` checks the S2 pins, that the diff stays inside the
declared regions, and that every image keeps or derives its pixels.

## Bench

[`docs/bench/scope-layout.md`](../../docs/bench/scope-layout.md) (draft). It confirms that
taps on the scope are caught and that nothing else changes.

## Not yet known

- **Transmit state on the TFT** (needed for S3) is **not verified**. Frame 0x21 stops
  during transmit, and the common block carries no transmit bit (design note §4).
- That the pad is writable at run time is inferred, as for `tft-waterfall`'s settings.
