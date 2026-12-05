# SWR PROTECT (`patches/swr-protect/`, WS7 D7.7)

A software backstop for a bad match ([ADR 0013](../../docs/adr/0013-swr-protect.md)):
MAIN caps the drive power by the measured reflection and ends a transmission into a
gross mismatch. **Default ON. OFF is stock.** It is not the primary protection of the
radio; [`SAFETY.md`](../../SAFETY.md) says what it does and does not do.

Build together with `menu-ext` (menu item 163), `cat-ext` (the `YS` slot) and
`main-loop-ext` (the stage slot):

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/menu-ext/menu-ext.toml \
    patches/cat-ext/cat-ext.toml patches/main-loop-ext/main-loop-ext.toml \
    patches/swr-protect/swr-protect.toml -o build-swr-protect
```

Without one of the three base sets the matching slot is never read: no menu item, no
`YS`, or (without `main-loop-ext`) no stage, in which case the RAM state stays zero and
every hook behaves as stock.

Evidence tags as in `CLAUDE.md`. Every address below was read in the stock V02.07
disassembly by the D7.7 director; where it confirms or corrects a WS3 note, that is said.

## How it works [verified]

| Part | Where | What |
|---|---|---|
| Cap | 0x31542 → `cap_hook` | the stock tune override 0x31676, then `min(r0l, cap)` |
| Stage | `main-loop-ext` slot 0 → `stage` | one step of the D7.6 model per 10-tick pass |
| Unkey | 0x355C6 → `unkey` | the stock test, or once per trip: clear CAT TX, end TX via 0x356CC |
| Inhibit | 0x35AE4 → `inhibit` | TX frequency "refused" while the trip latch is set |
| Indicator | 0x30B68 → `hiswr` | stock HI-SWR bit cleared as before, then set while the cap bites |
| Menu | `menu-ext` slot 9 | item 163 TX GNRL / SWR PROTECT, ON (default) or OFF |
| CAT | `cat-ext` slot 2 | `YS;` read only |
| Curve | 0x40900 `swr_curve` | the curve and cap as a routine that ignores the menu bit (ADR 0015) |
| Table | code row | 101 bytes, `ft991a.swr_protect.TABLE` (ADR 0013 curve) |

Code: 0x40900–0x40D8D (1,166 bytes) in the row 0x40900–0x40FFF. Each helper returns the
registers and flags its site needs exactly as the stock instruction it replaces (below).

### The stage

On every pass with the feature ON and the stock 10-tick flag set (0xFF2007 bit 0), the
stage runs one step of `ft991a.swr_protect.step` in integer arithmetic:

- **RX** (0xFF200B bit 7 clear): cap released (0 = none), window, settle and trip
  counters cleared, unkey and indicator bits cleared. The trip latch stays set while any
  PTT source still requests TX, and clears once none does.
- **TX**: settle counts passes with RF enable (0xFFFBA4 bit 2) set, saturating at 3. A
  sample is valid only if RF enable is set, the previous settle count was 3, the internal
  ATU is not tuning (0xFF2021 bit 7 clear), ATAS is not tuning (0xFF204E bit 5 clear) and
  FWD (0xFF24CF) ≥ 10. An invalid sample holds everything.
- A valid sample forms ρ = ⌊100 · min(REF, FWD − 1) / FWD⌋ exactly as the stock SWR
  routine 0x310C0 does, counts consecutive samples with ρ ≥ 80, and enters a 5-sample
  ring. Once five valid samples are in, their floor average indexes the table and the cap
  can only fall. 20 consecutive samples at ρ ≥ 80 % set the trip latch, the one-shot
  unkey request and the "tripped since power-on" bit, and record ρ.
- Every TX step sets the indicator bit when the cap is below the effective power the cap
  hook last saw.

With the feature OFF the stage clears its own state (it keeps only the trip history for
`YS`) and calls nothing.

RAM, `0xFFB700`–`0xFFB70F` (zeroed at start-up by 0x98A). 0xFFB500–0xFFB6FF is left whole for the
sweep's 512 B (ADR 0015):

| Byte | Use |
|---|---|
| 0xFFB700 | cap in W; 0 = no cap |
| 0xFFB701 | bit 0 trip latch, bit 1 unkey pending, bit 2 indicator, bit 3 tripped since power-on |
| 0xFFB702 | settle count |
| 0xFFB703 | consecutive samples at ρ ≥ 80 % (saturates at 255) |
| 0xFFB704 | valid samples in the window (0–5) |
| 0xFFB705 | ring index (0–4) |
| 0xFFB706–0xFFB70A | ρ ring |
| 0xFFB70B | effective watts seen by the cap hook (after every stock limit) |
| 0xFFB70C | ρ of the last trip |
| 0xFFB70D–0xFFB70F | spare |

Corrupt values cannot index outside the ring or the table: the index wraps to 0 at 5 and
the average is clamped to 100 before the lookup.

### The curve routine `swr_curve` (ADR 0015)

The SWR sweep (D7.9, later) applies the curve to its own power **even with menu 163 OFF**
(ADR 0015 §2). So the curve lookup and the cap are one routine whose result never depends
on the menu bit; the menu bit gates only its use in normal transmit (the stage and the cap
hook). The stage calls it for every lookup.

- **Entry: 0x40900**, the first instruction of the code row. It stays there in every
  revision of this set; a caller in another patch set uses the absolute address
  (`jsr @0x40900:24`) and builds together with `swr-protect`.
- **In:** r0l = ρ in whole percent (any byte; above 100 counts as 100); r0h = the power
  to cap, in watts.
- **Out:** r0h = the curve cap `ft991a.swr_protect.cap_watts(min(ρ, 100))`; r0l =
  min(r0h in, curve cap); bits 16–31 of er0 are 0.
- **Preserves** er1–er7 and every RAM byte; uses 8 bytes of stack; the flags are
  undefined. Reads no RAM (only the table), so it does not depend on menu 163, on the
  stage's state or on whether the radio is transmitting.
- `tests/golden/test_swr_protect_patch.py::test_curve_routine_is_the_cap_for_every_input`
  runs it for every ρ byte and a spread of powers, with menu 163 ON and OFF, against
  `cap_watts`.

### Differences from the host model, by design

- **Unkey once per trip.** The model reports `end_tx` on every TX tick while latched. If
  MAIN unkeyed on every such tick, a held PTT would re-key and unkey the T/R relay many
  times a second. So the stage requests the stock end-TX path once; if a source still
  requests TX the radio re-keys, and the inhibit keeps RF enable off (as stock does on a
  refused frequency) until every source is released. The latch, cap and counters still
  follow the model step for step (`tests/golden/test_swr_protect_patch.py`).
- REF is one byte in MAIN (below), a subset of the model's range.

## Cap site [verified]

- 0x3151E (power reference; one caller, 0x312BE) calls **0x31676 once, at 0x31542**
  (`5e 03 16 76`); no other `jsr`/`jmp` targets 0x31676, and no branch targets
  0x31543–0x31545.
- 0x31676 returns the effective power in r0l, forced to 10 W while ATAS (0xFF204E bit 5)
  or the internal ATU (0xFF2021 bit 7) tunes.
- After the call, 0x31546 copies r0l to r2l and every path to the interpolation sets r0h,
  r0l and r3h afresh; er1 (the table pointer) is live. `cap_hook` changes only r0l (r1 is
  saved and restored) and the flags, which `mov.b r0l,r2l` sets again.
- The result reaches 0xFF2429/0xFF242B through the band table, then the 5 W floor
  0x3160E (WS3 D3.7 F0.3): a cap lowers both DAC channels exactly as a lower RF PWR
  setting would. The stored power setting and the RF PWR display (0x3140C path) are not on
  this path.

## Unkey [verified]

- In TX state 3 (0x355A2, entry 3 of the sequencer switch at 0x35232), 0x36FC2 returns
  carry set except in one special case (0xFF23D5 = 0x0B with 0xFF2066 bit 5 or 0xFF2052
  bit 6), and `bcs` reaches **0x355C6**: `btst #0,@0xFF2052:32` (`6a 30 00 ff 20 52 73
  00`) then `bne 0x356CC`, the stock end-TX sequence (0x37222, state 4, 0x37150). No
  branch targets 0x355C7–0x355CD.
- `unkey` returns Z = 0 if the stock bit is set (stock), Z = 1 if it is clear and no unkey
  is pending (stock), and, once per trip, clears the request bit, then does what the stock
  PTT-conflict path 0x35692 does to the CAT request: `bclr #7,@0xFF202E` (the CAT `TX`
  bit), `jsr 0x35D12`, `jsr 0x35D62`, and returns Z = 0 so the stock `bne` ends TX. With
  the feature OFF it returns the stock Z whatever RAM holds.
- In the special case above the in-TX checks (stock PTT release included) are skipped by
  stock; the inhibit still holds RF enable off there, because 0x35AC4 runs first in state
  3.

## Inhibit [verified]

- 0x35AC4 (callers 0x35590, 0x355A2, 0x35700, 0x35A8C, 0x35ABE; the first thing state 3
  does) calls **0x35BFC at 0x35AE4** (`5e 03 5b fc`), then `bcc 0x35B9C`, which clears RF
  enable (0xFFFBA4 bit 2) at 0x35BA6. 0x35BFC sets 0xFF2011 bit 5 and carry when the TX
  frequency is permitted, else clears both. No branch targets 0x35AE5–0x35AE7.
- 0xFF2011 bit 5 also drives the PA bit (0xFF23DB bit 4) in the band latch builder
  (0x29CEA), so `inhibit`, while the latch is set and stock said "permitted", clears bit 5
  and the carry: the same state stock leaves for a refused frequency. Otherwise it returns
  stock's carry and bit 5 unchanged. RF enable is set only at 0x35B92, inside this routine,
  so it cannot rise while the latch is set.

## HI-SWR indicator [verified]

- The meter maths 0x30B48 runs on 10-tick passes; it clears 0xFF200D bit 4 at **0x30B68**
  (`bclr #4,@0xFF200D:32`) and bit 3 at 0x30B70, then the SWR routine 0x310C0 (falling
  through to 0x311DC) sets bit 3 per pass and bit 4 after 5 passes.
- Every reader of the indicator reads **bit 4**: CAT `RI` (0x239D4), AI change copies
  (0x1EFE2, 0x1F5A4) and the TFT frame (0x2D010).
- `hiswr` does the stock `bclr`, then sets bit 4 again while the feature is ON and the
  indicator bit (0xFFB701 bit 2) is set. Stock can still set bit 4 later in the same
  pass; nothing clears it. The next instruction (`bclr` at 0x30B70) and the `btst` after it
  do not read the flags `hiswr` leaves.

## Other facts used [verified]

- **Sample gate:** 0x3236A (first in 0x300A4, every pass) clears 0xFF2007 bits 0–3, then
  sets bit 0 when its 10-tick sub-counter 0xFF23FD wraps, so bit 0 is set for exactly the
  passes on which the stock meter maths runs.
- **FWD and REF are bytes:** 0x30A4A writes FWD with `mov.b` to 0xFF24CF; 0x31254 writes
  the calibrated REF with `mov.b` to 0xFF2D80 (the quotient of a `divxu.b`), and 0x310C0
  reads both with `mov.b`. (The D7.6 model allows REF up to 0xFFFF; MAIN never has more
  than 255.)
- **PTT sources** read for the latch release: 0xFF2012 bits 7, 6, 5, 4, 3, 1, 0xFF2013
  bit 1, 0xFF2015 bit 1 and 0xFF202E bit 7 (the list of `f0_facts.md` §2.2; the
  arbiter's own release test at 0x3562A–0x35666 reads a subset of these). Their roles are
  partly inferred there; the design does not depend on the roles, only on "any bit set
  holds the latch", which can only lengthen the inhibit.
- **Setting:** 0xFFB445 bit 0, stored inverted (1 = OFF). Stock writes bits 0–6 only by
  whole-byte copies and every reset writes 0 (WS3 D3.7 F0.1, verified), so every stock
  path gives ON. The ROM default byte (0x74DB) is 0 and is not changed.
- **RAM 0xFFB700–0xFFB70F:** no absolute, `@aa:16` or immediate reference to
  0xFFB500–0xFFB7FF anywhere in the stock disassembly (search repeated for D7.7), and
  0x98A zeroes 0xFF2002–0xFFBFDF at start-up (loop read at 0x98A–0x99C).

## Menu item 163 SWR PROTECT

`163 TX GNRL / SWR PROTECT`, values `OFF` and `ON`. One step up gives ON, one step down
OFF; the default (and "reset to default") is ON. `EX163;` answers `EX1631;` (ON) or
`EX1630;` (OFF); every `EX163` set answers `?;`, so CAT cannot turn it off. A menu reset
or a full reset gives ON. A settings clone carries the state.

## `YS`: SWR PROTECT status (read only)

`YS;` answers `YS P1 P2P2P2 P3 P4P4;` (10 characters):

- P1: `1` ON, `0` OFF;
- P2: the current cap in watts, `005`–`100`; `100` when nothing is capped;
- P3: `0` no trip since power-on, `1` tripped and TX still refused (waiting for every PTT
  source to be released), `2` tripped earlier, now released;
- P4: ρ in percent at the last trip, `00` if none.

Any parameter answers `?;`. Registered in `docs/cat/vendor-commands.md`.

## User guide

> **SWR PROTECT (menu 163, default ON).** When the antenna is badly matched, the radio now
> reduces its transmit power, and stops transmitting into a very bad match:
>
> - Up to about 2:1 nothing changes. From about 2:1 the power is limited so that about
>   12 W at most is reflected (about 48 W at 3:1, 33 W at 4:1), and above 4:1 it falls
>   faster, to 5 W from about 6:1. The HI-SWR indicator lights while power is reduced.
>   Power returns to your setting at the next key-up.
> - Above about 9:1 for about 0.2 s, the radio stops transmitting and will not transmit
>   again until you release PTT (or MOX, or the CAT `TX` request).
> - Readings while the internal tuner or ATAS tunes, just after key-down and at very low
>   output are ignored.
>
> It is a backstop, not a replacement for a good match, the tuner or the radio's own
> protection. The thresholds are provisional until the bench confirms the SWR scale. To
> transmit into a mismatch on purpose (for example to adjust an external tuner), set menu
> 163 to OFF; the radio then behaves exactly as stock. `YS;` reports the state, the
> current cap and the last trip.

## Pins and tests

- `tests/golden/test_swr_protect_patch.py` pins the images built with the three base sets and
  with the whole current `main-final` list, and runs the real bytes in the H8SX
  interpreter (`tests/h8sx_emu.py`):
  - **OFF is stock:** with 0xFFB445 bit 0 set, each of the four hooked sites leaves the
    same registers, flags, RAM and next PC as stock for every combination of the RAM bits
    it reads (including any latch, cap or indicator value left in our RAM);
  - **differential test:** the stage is stepped on SSB, CW, FM and AM envelopes, an ATU
    tune, an open feeder, a slowly rising SWR and random sequences; after every step the
    cap, window count, settle, trip count, latch and indicator equal
    `ft991a.swr_protect.step`, and the cap hook drives `min(user, cap)`;
  - key-up release, ATU tune hold, trip, one-shot unkey with the CAT TX bit cleared,
    inhibit until every PTT source is released;
  - menu item 163 for every value of 0xFFB445 (default ON from a zero byte, ROM default
    0); `YS` answers for every state;
  - the table section equals `ft991a.swr_protect.TABLE`.
- Bench: `docs/bench/swr-protect.md`. No release before it passes (ADR 0013).
