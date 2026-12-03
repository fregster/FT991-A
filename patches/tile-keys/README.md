# Tap-to-toggle tiles (`patches/tile-keys/`, WS8)

The MAIN side of the New scope layout's tap tiles (`analysis/tft/scope_layouts.md` §7.5,
"Tap to toggle"). MAIN only.

| file | what |
|---|---|
| `tile-keys.toml` | touch codes 5–9 (MAIN keys 53–57) run ATT, IPO, TUNER on/off, SPLIT and VOX on a tap; every hold slot stays `rts` |

Evidence (all verified unless tagged): `analysis/tft/tile_codes.md` §9.

## Why

Stock MAIN has no touch code for TUNER or SPLIT, and reaches ATT, IPO and VOX only through
a user-assigned SWAP soft key or the stale F-menu slots (one of which is MOX). Without this
set the New-layout tiles can only display state. A touch frame `[0xE0, 1, code]` becomes
MAIN key 48 + code, and keys 53–57 are a bare `rts` in all six key tables, so the set only
fills spare slots and adds no new command.

## What changes

| code | key | press | short release | long, held, multi, release |
|---|---|---|---|---|
| 5 ATT | 53 | stub 0x3E240 → ATT handler 0xEC64 | `rts` | `rts` |
| 6 IPO | 54 | stub 0x3E24E → IPO handler 0xECF4 | `rts` | `rts` |
| 7 TUNER | 55 | 0xA856 (panel TUNER press) | 0xA938 (tuner on/off) | `rts` |
| 8 SPLIT | 56 | 0xB8DC (panel SPLIT press) | 0xB954 (split on/off) | `rts` |
| 9 VOX | 57 | stub 0x3E25C → VOX handler 0xFBC8 | `rts` | `rts` |

- Seven 32-bit table entries: press 0x157FE–0x15811, short release 0x15B12–0x15B19.
- 0x3E240–0x3E273 (52 bytes, in WS8's block; region 0x3E240–0x3E27F): three gate stubs.
  The F-menu path refuses every function while 0xFF2048 bit 7 is set; the ATT, IPO and
  VOX handlers do not test it themselves, so each stub does
  `btst #7,@0xFF2048:32; bne refused; jmp @handler:24`, and `refused` is
  `bset #0,@0xFF2009:32; rts` (as 0xE56A). The panel TUNER and SPLIT press handlers test
  the bit themselves, so they need no stub.
- **Safety.** A tune transmits. The TUNER tile's long, held, multi and release slots are
  `rts`, and its short release (the on/off toggle) runs only on a short tap, so a hold, a
  slide onto the tile or a lost release can never reach the tune entry 0xAA64. The same
  holds for quick split 0xB990 on the SPLIT tile.

Keys 53–57 behave like panel keys: the panel lock does not block them (it does not block
the panel TUNER and SPLIT keys either), and 0xFF2048 bit 7 blocks all five. With a stock
TFT, which never sends codes 5–9, nothing changes. Builds together with
`patches/tx-status-bit/` (0x3E220–0x3E231) and `patches/scope-frame/` (0x3E200–0x3E21F);
none of them overlap.

## Pins

| sets | SHA-256 of the built `AH067_V0207.SFL` | size |
|---|---|---|
| `tile-keys.toml` | `e3d896849ec820a07db3ff8af256ae5b22d637b07baefbae829b85b13576ebc8` | 716 684 |
| `tile-keys.toml` + `tx-status-bit.toml` + `scope-frame.toml` | `41d6d5548f5ebb0a813a4210aef9cec2f8ab6aeb9f68bb2bc5441bb7996df051` | 716 840 |

Golden test: `tests/golden/test_tile_keys.py`. Bench: `docs/bench/tile-keys.md`.

## Not yet known

- No TFT sends codes 5–9 yet: the New layout is not built. The bench procedure waits for
  it (or for a bench TFT overlay that WS8 will supply).
- The meaning of 0xFF2048 bit 7 is [unverified]; the set copies the F-menu's handling of
  it rather than relying on a meaning.
- The hold time (the tick of the long-press counter 0xFF2434) is [unverified]; the bench
  holds for 5 s.
- That the official updater programs records beyond the stock end is [unverified] until
  `cat-build-id` passes (bench session M1).
