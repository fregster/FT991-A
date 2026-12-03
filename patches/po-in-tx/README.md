# PO in transmit (`patches/po-in-tx/`, WS8)

MAIN side of the New layout's split TX needles (`analysis/tft/scope_layouts.md` §7.8, stage
N3). MAIN only.

| file | what |
|---|---|
| `po-in-tx.toml` | in TX, puts PO (RAM 0xFF242A, the value stock writes to the meter D/A for METER = PO) into the two BCD nibbles of the common block that the stock TFT never reads |

Evidence (all verified unless tagged): `analysis/tft/po_in_tx.md`.

## Why

Stock MAIN sends one meter value only, as an analogue level, so in TX the TFT has PO only when
METER = PO. The common block has no unread whole byte, and its six free flag bits belong to
WS7 (#99). Frame 0x21 stops in TX. The only unread 8 bits are frame byte 10 bits 7–4 (the
1 GHz digit) and frame byte 14 bits 3–0 (the 1 Hz digit): the stock TFT draws the 8 digits
between them, in every state (`analysis/tft/status_block.md` §4).

## What changes

- 0x2CEB2 (`mov.b r0l,@er2+`, the store of frame byte 14 in the builder 0x2CBAA) becomes
  `jsr @0x3E280:24`.
- 0x3E280 (66 bytes, in WS8's block 0x3E280–0x3E2FF) does that store, and only while
  0xFF200B bit 7 (TX) is set writes, with PO7 = 0xFF242A >> 1:
  - frame byte 14 bits 3–0 = PO7 bits 3–0;
  - frame byte 10 bits 7–5 = PO7 bits 6–4, bit 4 = 1 (marker).
- In receive the frame bytes are exactly stock (emulated in the golden test).

The TFT uses the value when frame byte 2 bit 1 (TX, `patches/tx-status-bit/`) **and** frame
byte 10 bit 4 are set; decode `PO7 = ((fb10 >> 5) & 7) << 4 | (fb14 & 0xF)`. With a stock
TFT nothing visible should change (bench). Builds together with `scope-frame` and
`tx-status-bit`.

## Pin

| sets | SHA-256 of the built `AH067_V0207.SFL` |
|---|---|
| `po-in-tx.toml` | `77656f7550f1a27e6b9c95bbaad7fd41c6d6fbde0a53aecede733b5d3d0da628` |

Golden test: `tests/golden/test_po_in_tx.py`. Bench: `docs/bench/po-in-tx.md`.

## Not yet known

- That a stock TFT shows no change (no flicker) when frame 0x20 is resent as PO moves in TX
  [unverified]; bench step 5.4.
- That frame 0x20 keeps flowing in TX [inferred]; `tx-status-bit` step 5.4.
- The TFT-side PO scale [unverified]; checked once the New-layout TFT image reads the field.
