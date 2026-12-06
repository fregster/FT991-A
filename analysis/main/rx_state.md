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

## 4. DNR and AGC in FM (VHF/UHF question, 2026-12-05)

The question was whether DNR or selectable AGC can be had "on VHF/UHF". Nothing in MAIN
gates these by band; the gates are by **mode**: FM (mode nibble 5), DATA-FM (10) and C4FM
(11). SSB, CW and AM on 2 m / 70 cm get DNR and AGC like HF. [verified for the senders
below: none tests a band]

### 4.1 MAIN [verified]

- **FM test 0x9A5C.** Gets the mode (`jsr 0x28168`, r6l) and returns Z = 1 for 11, 5 or 10.
  Called from 14 sites, including the AGC sender (0x6776), the IF-notch sender (0x6892),
  CAT `NR` (0x22E22) and the main-loop update (0x27D94).
- **DNR key 0xF86C–0xF946.** After the usual busy checks it switches on the mode nibble
  (`jsr 0x281A4`, `and #0xf`) through the inline table helper 0x2C38E. Table at
  0xF8D6: modes 0–4 and 6–9 go to 0xF906 (the toggle path, `bnot #4,@0xFF2070` at
  0xF91E); modes **5, 10 and 11 go to 0xF93E**, the common tail (`bset #0,@0xFF2009; rts`),
  so the key does nothing in FM, DATA-FM or C4FM.
- **What a DNR press does in other modes.** 0xF906 calls 0x14408, which returns the
  current mode group's MULTI-knob item (0x1435E picks the slot from the table at 0x1443A:
  FM and DATA-FM use 0xFFB339, C4FM 0xFFB33A). If that item is not 0x10 (DNR level), the
  press only assigns item 0x10 to the slot (0x1446A, saved through 0x8626) and skips the
  toggle; a second press toggles bit 4. The MULTI dispatcher (0x14212, table at 0x1421C,
  item 0x10 → 0x148E8) and the level handler 0x148E8 have no mode test, so with the key
  table changed the FM path is the same as the SSB one.
- **CAT `NR`** (handler from 0x22E12): `jsr 0x9746; jsr 0x9A5C; beq 0x203FA` at
  0x22E1E–0x22E29 refuses both the read (`NR0;`) and the set (`NR00;`/`NR01;`) in FM,
  DATA-FM and C4FM, before the r3l length test. CAT `RL` (0x23A42, level) has no such
  test: 0x9A5C has no caller in it.
- **The DNR sender 0x5E1C has no mode test.** It sends ID 0x45 = (bit 4 of 0xFF2070 ?
  low nibble : 0) whenever that differs from the shadow 0xFF2C34; its only gate is TX
  (bit 6 of 0xFF200B).
- **No code clears bit 4 of 0xFF2070 on entering FM.** All 22 references to 0xFF2070 are
  the sender, the key, CAT `NR`/`RL`, the MULTI-knob level (0x148E8), the display and
  status builders, and the record copy 0x9232–0x9296 (a default-record load from the ROM
  tables at 0x783C / 0x79D6). None is on a mode-change path.
- **AGC is forced in FM.** 0xF0B2 returns 0x50 (FAST) with C = 0 for modes 5, 10 and 11
  (§1), so the AGC sender 0x66D6 takes its FAST branch 0x6776. There 0x9A5C overrides the
  menu FAST time (0xFFB3B0) with a fixed **20 (0x14)**: ID 0x40 is sent with 20 in FM and
  with the FAST/MID/SLOW menu word (0xFFB3B0 / 0xFFB3B4 / 0xFFB3B8) otherwise, then ID
  0x3F = 1 and ID 0x3C = 1. (The second word, r2, is pushed and popped into r1 but then
  overwritten with 1, so it never reaches the DSP.) That ID 0x40 is the AGC decay time
  is [inferred] from `analysis/dsp/NOTES.md` §12 (+0x08C, default 3000).

### 4.2 DSP [verified]

- The 48-sample chain at 0x11809250 tests the mode register a10 only for stages 1–3
  (`cmpeq 6,a10` at 0x11809264, `cmpeq 5,a10` at 0x11809274; stage 1 on b0). The DNF
  (`callp 0x118072C0` at 0x1180928C) and **DNR (`callp 0x1180DA0C` at 0x11809294) are
  called unconditionally**, so they run in DSP mode 6 (FM) too.
- The DNR body 0x1180DA0C–0x1180DE6F loads only one parameter-block field, 8342 =
  +0x08A (the level at 0x11832096), and never the mode field (+0x06E, 0x1183207A); nor do
  its helpers 0x11811AA8 and 0x1180D900. A read of the mode field through a base pointer
  is not excluded by this scan, but nothing in the code suggests one.

### 4.3 What follows

- **DNR in FM is blocked only by MAIN's user interface.** The DSP runs DNR in FM whenever
  ID 0x45 is non-zero, and the sender will send it. A patch would only need to take modes
  5/10/11 out of the DNR key table at 0xF8D6 (point them at 0xF906) and drop the 0x9A5C
  refusal from CAT `NR`. Done in `patches/fm-dnr/` (pinned by `tests/golden/test_fm_dnr.py`;
  not yet on a radio).
- **Stock may already do it by accident** [unverified]: DNR on in USB, then change the
  same VFO to FM. Bit 4 should stay set and the level should still be sent. Bench check
  for the maintainer: receive a weak, noisy FM signal on 2 m with the squelch open, switch
  DNR on in USB first, change to FM, and listen for the DNR effect (compare with the same
  procedure with DNR off). Not yet done.
- **Selectable AGC in FM** needs two MAIN changes: the 0xF0B2 switch for modes 5/10/11
  (return the per-mode byte with C = 1 instead of the fixed 0x50) and the 0x9A5C override
  at 0x6776. Where the FM per-mode AGC byte would live is open. [inferred]
- Whether either helps: an FM receiver's limiter already removes most of what DNR and AGC
  act on, so the likely gain is only on weak signals near the squelch threshold.
  [inferred; a bench listening test decides]
