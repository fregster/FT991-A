# AGC, NB and DNR state for the TFT (`patches/rx-state-bits/`, WS7)

MAIN side of issue #99. WS8's New-layout tiles need to show AGC, NB and DNR. The stock
common status block (frame 0x20 and the other frames that carry it) has no field for them;
they appear only on a SWAP soft key the operator has assigned (`analysis/tft/status_block.md`
§2.4). This set writes them into bits that the stock TFT never reads and the stock builder
never writes (WS8's census, `status_block.md` §4):

| frame byte | bits | content | MAIN source |
|---|---|---|---|
| 35 | 2–0 | AGC as applied: 1 FAST, 2 MID, 3 SLOW, **4 OFF**, 5 AUTO-FAST, 6 AUTO-MID, 7 AUTO-SLOW; **0 = no data** (stock MAIN) | 0xFF2044 bits 2–0, with OFF (000) sent as 4 |
| 38 | 5 | NB on | 0xFF206C bit 1 |
| 38 | 4 | DNR on | 0xFF2070 bit 4 |

Byte 37 bit 5, which the census also found free, is the extended-TX indicator (#53), written
by `patches/ext-tx/`. A stock TFT shows nothing new. MAIN resends frame 0x20 when any byte of it changes, so a new
AGC, NB or DNR state reaches the TFT at once.

## How it works [verified]

The evidence is in `analysis/main/rx_state.md`:

- **AGC** (§1). 0xFF2044 bits 2–0 are written only by the AGC sender 0x66D6. The CAT `GT`
  read and the auto-information watcher decode them, so they are the AGC actually in force,
  including AM's fixed SLOW, FM's fixed FAST and the states where MAIN forces FAST. 0xFF2044 is
  never 100 (4), so the patch sends OFF (000) as 4 and keeps 0 for "no data" (agreed with WS8
  on #99 and #53).
- **NB and DNR** (§2) are the bits the CAT `NB` and `NR` reads test. They live in the working
  copy of the VFO record, which the builder refreshes first, so the frame carries the
  receive VFO in receive and the transmit VFO in transmit. In FM, DATA-FM and C4FM the DNR
  bit can be 1 even though CAT refuses `NR` there. The TFT may want to grey the tile in
  those modes; frame byte 9 holds the mode.
- **Hook** (§3). `mov.b r0l,@er2; inc.l #1,er2` at 0x2D270 stores frame byte 39, after bytes
  35–38 are complete. It becomes `jsr 0x40600`. The routine stores byte 39, then reads,
  changes and writes back bytes 35 and 38 at er2 − 4 and − 1. Each bit is written
  both ways (`bld`/`bst`), so a reused buffer never keeps a stale value. Last, it does the
  `inc.l` and returns.
  - It uses only r0l, which 0x2D274 reloads, and the flags. C is next read only after 0x9858,
    which sets it on every return.
  - Code: 0x40600–0x40663.

## Pin

`tests/golden/test_rx_state_bits.py` runs the hook in the stock and the patched image from
the same state. It covers every AGC byte value, NB and DNR off and on, and four patterns
already in the buffer. It checks:

- every other byte and register is as stock;
- the three fields are exactly the source bits, OFF as 4;
- r0l and C are dead after the hook (from the stock bytes).

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/rx-state-bits/rx-state-bits.toml -o build-R
```

Bench: [`docs/bench/rx-state-bits.md`](../../docs/bench/rx-state-bits.md) (stock TFT: nothing
changes). In the bench round it runs as `round-a-stock` 5.1 step 7 (the stock reference)
and `round-c-main` 5.4 step 4 (the final MAIN). The values themselves are checked by WS8's
tile procedure, with the TFT image that reads them.
