# AGC, NB and DNR state for the TFT (WS7, issue #99)

Static analysis of MAIN V02.07 (SHA-256 `17e24a1a…22cd`); addresses are MAIN flash. The frame
side (which bits of the common block the TFT never reads) is WS8's census,
`analysis/tft/status_block.md` §4, and is not repeated here.

## 1. AGC: 0xFF2044 bits 2–0 [verified]

- **One writer.** 0x66D6, the AGC sender to the DSP, is the only code that names 0xFF2044
  as a destination (`bclr`/`bset` at 0x66D6–0x67DC; every other reference in the
  disassembly is a `bld` or `btst`). It runs after the VFO copy 0x9746 (callers 0x27C10, 0x27C20). It clears bits 2–0,
  then:
  - **OFF**: if 0xF0B2 returns C = 1 with bit 6 clear (0x6714–0x6718), it leaves 000;
  - **AUTO**: if bits 5–4 of the per-mode value are 00 (0x671A), it sets bit 2 (0x674A) and
    picks the speed from the value 0x2822C returns (0, 1, 4 → SLOW; 6–9 → MID; others →
    FAST; 0x675A–0x6774);
  - **FAST / MID / SLOW**: bits 5–4 = 01 / 10 / 11 give bits 1–0 = 01 (0x6794–0x679C),
    10 (0x67B4–0x67BC), 11 (0x67D4–0x67DC);
  - **forced FAST** when 0xFF2026 bit 1 is set, or 0xFF2020 bit 7 is set with bit 0 clear
    (0x66EE–0x670C → 0x6776). What those flags mean is not known [unverified].
  - So bits 2–0 hold 0 OFF, 1 FAST, 2 MID, 3 SLOW, 5 AUTO-FAST, 6 AUTO-MID, 7 AUTO-SLOW;
    4 cannot occur (bit 2 is set only on the AUTO path, which then sets a speed).
- **Stock readers treat it as the AGC state.** The CAT `GT` read (handler 0x21B1E) decodes
  AUTO from bits 1–0 of 0xFF2044 (0x21BB0–0x21BC6), and the auto-information watcher
  compares bits 2–0 with its shadow and sends `GT0` on a change (`bld` at 0x1FC84–0x1FCDA).
- **Per-mode bytes.** 0xF0B2 returns the per-mode AGC byte `and #0x70` with C = 1 for SSB
  (0xFF2075), CW (0xFF207F), RTTY (0xFF2089) and DATA (0xFF2093), and a fixed value with
  C = 0 for AM (0x70, SLOW) and FM, DATA-FM and C4FM (0x50, FAST) (switch table after
  0xF0B8: mode nibbles 0–1, 2–3, 6–7, 8–9 → the four bytes; 4 → 0xF112; 5, 10, 11 → 0xF116). 0xFF2044 already reflects
  all of that, which is why the patch reads it rather than the per-mode bytes.

## 2. NB and DNR [verified]

- **NB on** is 0xFF206C bit 1: the CAT `NB` read tests it (`btst #1` at 0x22D46); set goes
  through 0xEFE0 / 0xEFEA (`bclr`/`bset #1`) and the record write-back 0x978E.
- **DNR on** is 0xFF2070 bit 4: the CAT `NR` read tests it (`btst #4` at 0x22E7C); set does
  `bclr`/`bset` at 0x22E50 / 0x22E64. CAT refuses `NR` in FM, DATA-FM and C4FM (0x9A5C), but
  the stored bit can still be 1 there.
- Both bytes are in the 0x60-byte working copy at 0xFF206A, which the common-block builder
  refreshes (`jsr 0x970E` at 0x2CBB2) before it writes byte 1, so the frame carries the
  receive VFO's state in receive and the transmit VFO's in transmit.

## 3. Hook site: frame byte 39 at 0x2D270 [verified]

- The builder 0x2CBAA keeps the frame pointer in er2. It finishes frame byte 38 with
  `inc.l #1,er2` at 0x2D268, loads the clock hours (`mov.b @0xFFB3E9,r0l` at 0x2D26A) and
  stores them as byte 39: `mov.b r0l,@er2; inc.l #1,er2` (`68 a8 0b 72`) at 0x2D270–0x2D273.
  At 0x2D270, er2 therefore points at byte 39, and bytes 35, 37 and 38 are at er2 − 4,
  er2 − 2 and er2 − 1, complete.
- 0x2D274 reloads r0l (`mov.b @0xFFB3EA,r0l`), so r0l is dead after the store. The carry is
  dead too: the instructions up to `jsr 0x9858` at 0x2D284 are moves and `inc.l`, which
  leave C alone and read nothing from it, and every return of 0x9858 sets or clears C
  first (`orc #1` at 0x98D8, `andc #0xfe` at 0x98DC) for the `bcc` at 0x2D288.
- No branch or call in the disassembly targets 0x2D270–0x2D273, and no 32-bit literal in the
  image equals any of those addresses.
- The builder sets bytes 35, 37 and 38 with `bset`/`bclr #n,@er2` and never touches byte 35
  bits 2–0, byte 37 bit 5 or byte 38 bits 5–4 (this agrees with WS8's census). Some callers
  reuse a buffer without clearing it (WS8, `status_block.md` §4), so the patch writes every
  bit both ways.
