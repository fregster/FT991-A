# TX flag in the status frames (`patches/tx-status-bit/`, WS8)

The prerequisite for scope-layout stage S3 (`analysis/tft/scope_layouts.md` §4). MAIN only.

| file | what |
|---|---|
| `tx-status-bit.toml` | copies the transmit flag, RAM 0xFF200B bit 7, into bit 1 of frame byte 2 (byte 1 of the 81-byte common block) in every status frame MAIN sends to the TFT |

Evidence (all verified unless tagged): `analysis/tft/tx_status_bit.md`.

## Why

The scope-layout states 3 and 4 hide the meter, and in transmit they must fall back to
states 1 and 2. The TFT has no transmit signal of its own: frame 0x21 (the scope record)
simply stops in TX. Frame 0x20 carries the common block in receive and transmit, and bit 1
of its byte 2 is never set by stock MAIN and never read by the stock TFT. So the flag goes
there.

## What changes

- 0x2CC74 (`inc.l #1,er2; mov.b #2,r0l`, the end of frame byte 2 in the builder 0x2CBAA)
  becomes `jsr @0x3E220:24`.
- 0x3E220 (18 bytes, in WS8's block 0x3E200-0x3E2FF):
  `bld #7,@0xFF200B:32; bst #1,@er2; inc.l #1,er2; mov.b #2,r0l; rts`. The bit is written
  both ways every time, so a reused buffer never keeps a stale value.
- When the bit changes, frame 0x20 no longer matches MAIN's shadow copy, so MAIN resends it
  at once.

With a stock TFT nothing visible changes. Builds together with `patches/scope-frame/`
(0x3E200-0x3E21F); the two do not overlap.

## Pin

| sets | SHA-256 of the built `AH067_V0207.SFL` |
|---|---|
| `tx-status-bit.toml` | `adabc7141bb1cdef30598dcc017b97c6d13cc1c45d12f64e3dd3907914666674` |

Golden test: `tests/golden/test_tx_status_bit.py`. Bench: `docs/bench/tx-status-bit.md`.

## Not yet known

- That frame 0x20 keeps flowing for the whole of a transmission is [inferred] (no TX gate
  on its path); bench step 5.4 checks it.
- The value of the bit on the wire is checked only once the S3 TFT image reads it.
