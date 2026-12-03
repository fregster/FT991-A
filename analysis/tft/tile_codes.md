# New-layout tap tiles: which stock touch codes MAIN acts on (WS8)

Scope: the four tap tiles of the New layout (ATT, IPO, TUNER, tile 4 = SPLIT or VOX). The
patched TFT may only send MAIN an existing touch frame `[0xE0, type, code, sum]`. This note
records what MAIN V02.07 does with each code, and in which state. Addresses: MAIN is H8SX
(flat), TFT is SH-2A at base 0x0C000000. All analysis is static.

**Bottom line.**
- No stock touch code deterministically means ATT, IPO or VOX on the main screen. They are
  reachable only through an indirection (a user-assigned SWAP soft key, or a stale F-menu
  slot).
- No touch code reaches TUNER or SPLIT at all. Both are physical keys only (plus CAT).
- No touch code can start a tuner tune cycle. One touch-reachable function, MOX (20), does
  key the transmitter.

## 1. What a touch frame becomes in MAIN [verified]

- **Frame.** 0x2FE14 stores the type in 0xFF25E9 and the code in 0xFF25E8. It is the only
  writer of either byte, so the last value **persists** until the next 0xE0 frame.
- **Key image.** Every key-scan pass, 0x155F0 clears 0xFF2456..0xFF2467. If type == 1 and
  code < 0x90, it sets bit (code & 7) of byte 0xFF2456 + (code >> 3); the bit table is at
  0x15716 (01 02 04 … 80). For code ≥ 0x90 it flags a multi-key error instead
  (0xFF2009 bits 1 and 3).
- **Merged with the panel.** 0x1553C–0x155E4 treats 0xFF2450..0xFF2467 as one 24-byte key
  image. The first six bytes are the debounced front-panel matrix (0xFF2482.. → 0xFF2469 →
  0xFF2450, at 0x15444–0x154C4). The lowest set bit becomes the key index in 0xFF2433. So:

  > **key index = 48 + touch code.** Keys 0–47 are front-panel keys. A touch frame can
  > never produce a front-panel key index.

- **Key state machine** (0x152BA, state in 0xFF2431, key in 0xFF2432):

  | event | when | dispatch (192-entry tables after `jsr 0x2C38E`) |
  |---|---|---|
  | press | a new single key | 0x1571E, table 0x1572A |
  | short release | released while the counter 0xFF2434 (starts at 200) is non-zero | 0x15A2A, table 0x15A36 |
  | long | the counter reaches 0 while held | 0x15D36, table 0x15D42 |
  | held/repeat | after long | 0x16042 |
  | multi | a second key joins | 0x1634E |
  | release | every release | 0x1665A |

  Release, long and held are skipped when the press handler set 0xFF2009 bit 0 ("consumed").
- **TFT types** (0x0C01D6CE).
  - Touch-down sends (1, code), at 0x0C01D924 and 0x0C01D988.
  - Sliding onto a *different* key sends (2, newcode), at 0x0C01D7D4 and 0x0C01D832.
  - Lifting sends (0, 0), at 0x0C01D8C4.
  - MAIN treats any type ≠ 1 as "no key" (0x1560A). So type 2 acts as a release in MAIN,
    and the TFT never sends a repeated "held" type.
  - **A long press is purely MAIN's timing** of the interval between (1, code) and (0, 0).
    The tick period of 0xFF2434 is unverified.
- **Skip list.** The 0x0C01BBE8 skip list (0x0C37D3AD) is reset to 0xFF by 0x0C01BB90
  whenever a touch table is selected. Only screens that list 14 items add codes 97–100 to
  it. It does not affect codes 0–3 or 80–87.

## 2. Touch code families and their context gates [verified]

The MAIN press table is dumped from 0x1572A. Touch codes 5–15, 53–63, 88–95, 101–103,
106–111, 122–127, 128 and 130–143 have no handler at all.

| codes | TFT table(s) | MAIN press handler | acts when |
|---|---|---|---|
| 0–3 | 0, 1, 2 (soft-key bar), 12, 15, 18 | 0xC404 / 0xC50C / 0xC60C / 0xC70C | Main-screen path needs 0xFF2048 b7, 0xFF205F/5A/64/65/66 b7, 0xFF201D b6/b2, 0xFF201E b7 and 0xFF2014 b6 all clear. Then function = SWAP slot 0xFFB374 + 4·g + n (g from 0xFF206A & 0xF, 12 cases onto 7 groups). The slot is stored in 0xFF249B and dispatched via the function table 0xE588 (§3). |
| 16–52 | 9–11, 20, 21 (keypad) | 0x1151E.. | keypad/text screens only |
| 64–79 | 3–8, 22–24 | 0x11E54 + 0x6E·k | **Only in a sub-screen state:** 0xFFB315 b6 (band list, 17 values), 0xFFB315 b5 (mode list), 0xFF201E b6 (direct frequency keypad), 0xFF2D81 = 2/3, 0xFF2060 b4, 0xFF2065 b6/b5, 0xFF2066 b7. With none set, the handler reaches `rts` (e.g. 0x11EC0): **a no-op on the main screen.** None of these screens maps to ATT/IPO/TUNER/SPLIT/VOX. |
| 80–87 | 12 (**F menu**: 8 tiles at y 137/173 plus soft keys 0–3) | 0xE506 + 8·i → 0xE544 | **Any context.** The only gates are 0xFF2048 b7 (blocks) and 0xFF201E b0 (SWAP-assign mode: 0x1143C writes the function into a soft-key slot instead of running it). There is **no** check that the F menu is shown. Function = slot 0xFF249D + i, dispatched via 0xE588. |
| 96–100, 104–105, 112–121, 129 | 15–17, 19, 18 | 0x12506.., 0x1269E, 0x12A0C.., 0x12C40 | list and pop-up screens (not examined further) |

**F menu.**
- TFT side: 0x0C008C8C draws the F screen (0x0C00A708, touch table 12) when MAIN's block
  0x30 is present. MAIN builds block 0x30 from the eight slots 0xFF249D..0xFF24A4
  (0x2E33E–0x2E39A).
- The slots are written only at 0x9F58 (an 8-byte copy from a per-mode page table, with the
  page nibble taken from 0xFFB390..0xFFB393). 0x9E98 does this only while 0xFFB315 bit 7 is
  set. That bit is toggled by the short release of front-panel key 0 (0x9BCA), the F key
  [name inferred].
- **So after the F menu closes, the slots keep the last page shown.**

TFT lower-screen page → touch table (0x0C008A04): page 0 → table 0 (0x0C00AA6A), page 1 →
table 6 (0x0C00ADC4), page 2 → table 8 (0x0C00B0AE), page 3 → table 7 (0x0C00AF54). The
purpose of pages 1–3 (band, mode or keypad) is inferred from the MAIN gates above.

## 3. The functions behind ATT, IPO, VOX and MOX [verified]

Function dispatch (press table 0xE58E, 80 entries; short-release 0xE6D4; long 0xE81A). Codes
with bit 7 set (greyed tiles) are out of range and do nothing.

| func | name (TFT label) | press handler | effect (RAM cross-checked against CAT) | rel/long |
|---|---|---|---|---|
| 6 | ATT | 0xEC64 | `bnot #0,@0xFF206D` at 0xECC2. CAT RA writes the same bit (0x23816/0x23824). Gated by 0xECE4 (0xFF2072 & 7 ∈ {0,1}) and by sub-screen flags. | none |
| 7 | IPO | 0xECF4 | 0xFF206F bits 1–0 step 0 → 2 → 3 → 0 (IPO → AMP1 → AMP2), skipping 2 below 1.8 MHz (0xED70). CAT PA writes the same bits (0x22F86..). | none |
| 21 | VOX | 0xFBC8 | `bnot #7,@0xFFB314` at 0xFBCE, gated by 0x304EC | none |
| 20 | MOX | 0xFBAC | `bnot #6,@0xFF2012` at 0xFBBE. CAT MX sets/clears the same bit (0x22C5E/0x22C68): **keys the transmitter.** | none |

No function handler (0xE95A–0x11400) writes SPLIT (0xFFB313 b4) or the tuner bits
(0xFF2016 b0, 0xFF2021 b7, 0xFF2022). **There is no SPLIT or TUNER function code.**

Where each function sits in the F-menu page tables (slot i → touch code 80 + i). The base
table is 0x9F5E; tables for other mode groups are at 0x9FAE, 0x9FFE, 0xA04E, 0xA09E and 0xA0EE:

| page | slot 0 (80) | 1 (81) | 2 | 3 | 4 (84) | 5 (85) | 6 (86) | 7 (87) |
|---|---|---|---|---|---|---|---|---|
| 0 | NAR (8) | NB (9) | AGC (10) | 11 | BACK | **ATT (6)** | **IPO (7)** | FWD |
| 2 | **MOX (20)** | **VOX (21)**, greyed in some groups | … | … | BACK | 18 | 19 | FWD |

Page 0 is identical in all six tables for slots 5 and 6. Slot 0 of page 2 is MOX in all six.

## 4. Front-panel TUNER and SPLIT [verified]

- **Key 9 = TUNER** [name inferred; behaviour verified equal to CAT AC].
  - Press 0xA856 runs the checks (0xA898: tuner present and allowed).
  - Short release 0xA938 toggles tuner on/off. CAT AC0/AC1 call it (0x209C2).
  - **Long 0xAA64 starts a tune cycle.** It sets 0xFF2022 b4 (0xAAA8/0xAAC8), which the tuner
    task turns into 0x33630: `bset #7,@0xFF2021`. Or it calls 0x347DE (0x34820,
    `bset #7,@0xFF2021`). CAT AC2 calls 0xAA64 (0x209C8).
- **Key 26 = SPLIT.**
  - Short release 0xB954 toggles 0xFFB313 b4 (0xB968/0xB972).
  - Long 0xB990 is quick split: it sets the other VFO from 0xFFB3D9 kHz and sets split
    (0xBA5A).
  - CAT FT (0x21AD6/0x21AEA) is the only other writer.
- **Pointer census.** The only images of 0xAA64, 0xA938, 0xB954 and 0xB990 in the binary are
  their key-table slots (0x15D66, 0x15A5A, 0x15A9E, 0x15DAA) and the direct `jsr`s from CAT
  (0x209C2, 0x209C8, 0x237D4).
  - 0xFF2021 bit 7 is set only at 0x33638 and 0x34820 (bit-op census, plus the two
    `mov.b` writes of 0 at 0xA93A/0xAA98).
  - 0x33630 is reached only through 0xFF2022 b4, and 0x347DE only from 0xAAB2.

## 5. Tuner safety [verified for the touch path]

- **No touch frame of any type or code can start a tune cycle.**
  - The tune entry 0xAA64 is reached only from the long-press slot of front-panel key 9 and
    from CAT AC2.
  - Touch codes map to key indices 48–191 (§1).
- Tap versus hold does not matter for touch. On the panel, tap = on/off (0xA938) and
  hold ≈ 200 scan passes = tune (0xAA64).
- **Touch codes that can key the transmitter:** function 20 (MOX), through
  - code 80 while the stale F-menu slots hold page 2 (any mode group), or
  - code n ∈ 0–3 while the user has assigned MOX to SWAP key n for the current mode group.

  Either fires on (1, code) at touch-down (a press handler, no release needed).
- [inferred] Other writers of TX-request bits (0xFF2012 b0–b5/b7, 0xFF200B) lie outside the
  function and touch handlers. We did not follow every subroutine a function handler calls.
- **Stuck-touch hazard** [verified mechanism]. Because type 1 persists in 0xFF25E9, a lost
  (0, 0) release leaves the key "held". MAIN then fires that key's long handler. For codes
  80–87 and for ATT/IPO/VOX/MOX, the handler sets "consumed" (0xFF2009 b0), so nothing
  follows. For a soft key it is whatever the assigned function's long handler does.

## 6. Recommendation per tile

| tile | code to send | touch type | MAIN routine | context condition | tag |
|---|---|---|---|---|---|
| ATT | none deterministic. Option A: soft-key code n (0–3) where SWAP n = ATT. Option B: 85 only if the TFT's last block 0x30 had 0x06 in slot 5. | tap: (1, c) then (0, 0) | 0xC404.. → 0xE588 → 0xEC64 | A: main-screen path of §2. B: any context. | verified mechanism; not usable as a fixed code |
| IPO | Option A: soft-key n where SWAP n = IPO. Option B: 86 if block-0x30 slot 6 = 0x07. | tap | → 0xECF4 | as ATT | same |
| TUNER | **none exists** | — | panel key 9 / CAT AC only | — | verified |
| SPLIT | **none exists** | — | panel key 26 / CAT FT only | — | verified |
| VOX | Option A: soft-key n where SWAP n = VOX. Option B: 81 if slot 1 = 0x15 (page 2). | tap | → 0xFBC8 | as ATT | verified mechanism |

- **Do not ship Option B.**
  - The slots are stale. Code 85 is ATT only if page 0 was the last F page shown; on page 2,
    code 80 is MOX.
  - At power-up the slots are unknown (RAM init not checked) [unverified].
  - The TFT *can* see the slot values in block 0x30 and could disable a tile on mismatch.
    But the tiles would then be dead until the user opens F page 0, and a TFT bug would
    send a TX function.
- **Option A** makes the tiles the four stock SWAP soft keys, re-skinned. The tiles act
  exactly like the stock bar (press on touch-down, same gates). The TFT labels each tile
  from the SWAP value MAIN already sends. The user assigns ATT/IPO/VOX through the stock
  SWAP procedure. Caveat: if the user assigns MOX, the tile keys TX, as on stock.
- **TUNER and SPLIT tiles must be display-only** under the "no new MAIN command" rule. A
  tune tile must never be built; nothing on the touch path can tune today.
- A fixed-function tile set needs a MAIN patch. The smallest one found reuses existing
  handlers through spare key-table slots, without a new command. Example:
  - point unused touch code 5 (key 53) at press 0xA856 and short-release 0xA938 (TUNER
    on/off), with its long slot left null, so no tune;
  - code 6 (key 54) at 0xB8DC / 0xB954 (SPLIT);
  - code 7 at the ATT function via a stub.

  This is a decision for the director/maintainer, not stock behaviour.

## 7. Not verified

- The tick period of the long-press counter 0xFF2434, and so the hold time in ms.
- The meaning of the gate bits 0xFF2048 b7 and 0xFF2014 b6 (probably lock/busy).
- The power-on contents of 0xFF249D..0xFF24A4, and the stock default SWAP assignments at
  0xFFB374.
- Names of the F-menu functions other than 6, 7, 20, 21 (from TFT labels) and of the mode
  groups behind 0xFF206A / 0x281A4.
- That no function handler reaches a TX path through a deeper subroutine (§5, inferred).
- The panel names "F", "TUNER" and "SPLIT" for keys 0, 9 and 26 are inferred from
  behaviour (TUNER and SPLIT match CAT AC/FT exactly).

## 8. Key-table slots for a fixed-function tile patch [verified]

Checked by the WS8 director on the decoded MAIN image. The key dispatchers use the switch
helper 0x2C38E with 192 four-byte entries (count word 0x00BF):

| table | base |
|---|---|
| press | 0x1572A |
| short release | 0x15A36 |
| long | 0x15D42 |
| held | 0x1604E |
| multi | 0x1635A |
| release | 0x16666 |

- **Keys 53–57 (touch codes 5–9).** In all six tables the entries point to 0x15442, which is
  a bare `rts`.
- **Key 9 (TUNER).** Press 0xA856, short release 0xA938, long 0xAA64 (the tune entry). Held,
  multi and release are 0x15442.
- **Key 26 (SPLIT).** Press 0xB8DC, short release 0xB954, long 0xB990 (quick split).
- **Touch keys 48–51 (codes 0–3).** Press 0xC404, 0xC50C, 0xC60C, 0xC70C.
- **0xFF2021 bit 7** (tuning) is set only at 0x33638 and 0x34820.

## 9. The tile-keys patch: what it relies on

Checked by WS8 for `patches/tile-keys/` on the decoded MAIN V02.07 image, statically. This
section resolves the two open questions of `scope_layouts.md` §7.5 ("Tap to toggle").

### 9.1 Key tables and dispatch [verified]

- **Entry format.** Each dispatcher is `mov.b @0xFF2432:32,r0l; jsr @0x2C38E:24`, followed
  by a count word 0x00BF and 192 big-endian 32-bit handler addresses. So key k's entry is
  at base + 4·k, and each table ends at base + 0x300 (0x1572A + 0x300 = 0x15A2A, the next
  dispatcher).
- **Switch helper 0x2C38E.** `mov.b #0,r0h; mov.l @er7+,er1` (pops the table address the
  `jsr` pushed), `mov.w @er1,r2; sub.w r0,r2; bmi` (index above the count: `rts`), then
  er0 = 4·index (e0 cleared), `mov.l @(er0+table),er1; jmp @er1`. A handler is entered by
  `jmp`, with the stack as it was when the dispatcher was entered, and its `rts` returns
  to the dispatcher's caller.
- **Entry registers.** At a handler: er0 = 4·index, er1 = the handler address,
  r2 = 0xBF − index (e2 unchanged), the other registers and the stack as the caller left
  them, CCR N = 0, Z = 0, V = 0, C = 0 (from the last `mov.l` and the `add.l`).
- **Events.** The key state machine 0x152BA (called once per main loop pass, from 0x27920)
  stores the new key 0xFF2433 in 0xFF2432 and clears 0xFF2009 bit 0 before jumping to the
  press dispatcher 0x1571E. Short release (0x15A2A, by `jsr` from 0x153DA) runs only when
  the counter 0xFF2434 is still non-zero **and** the press did not set 0xFF2009 bit 0
  ("consumed"); long (0x15D36) runs when the counter reaches 0, held (0x16042) after that,
  multi (0x1634E) when a second key joins, release (0x1665A) on every release unless
  consumed.
- **Consequence for a hold.** A hold reaches long, so the short-release handler never
  runs. On keys whose action is in short release (TUNER 0xA938, SPLIT 0xB954), a hold with
  `rts` in the long, held, multi and release slots does nothing at all.
- **Stock entries used.** Key 9: press 0xA856, short 0xA938, long 0xAA64. Key 26: press
  0xB8DC, short 0xB954, long 0xB990. Keys 53–57: 0x15442 (`rts`) in all six tables.
- **Nobody else reads the key index.** 0xFF2432 is read only by the six dispatchers and
  written only at 0x15352; 0xFF2433 is written at 0x155DE and read at 0x1534C (byte
  census of the absolute operands `00 FF 24 32` / `00 FF 24 33`). So a handler cannot tell
  key 55 from key 9 through RAM.

### 9.2 Calling the ATT, IPO and VOX handlers directly [verified]

Question 1 of §7.5: can 0xEC64, 0xECF4 and 0xFBC8 be key-press handlers?

- **0xE588 is the same switch.** The function dispatcher is `jsr @0x2C38E:24` with a count
  0x004F and 80 entries (0xE58E; ATT at 0xE5A6, IPO at 0xE5AA, VOX at 0xE5E2). The
  F-menu keys 80–87 reach it from their press handlers 0xE506 + 8·i → 0xE544 → `bra
  0xE588`, and the soft keys 48–51 the same way. So a function handler is already entered
  by `jmp` from the helper, at the same stack depth as a key-press handler, and returns
  with `rts` to the key state machine's caller. The stack contract is identical.
- **Registers.** Between the two entries only er0 (4·function vs 4·key), r2 and the CCR
  differ; e0 is 0 in both, r0h is 0 in both (4·57 < 0x100). A path search over the
  disassembly (every branch, into every callee, push/pop pairs treated as saves) finds no
  read of r0l, r2l, N, Z, V or C before it is overwritten:
  - ATT 0xEC64 and IPO 0xECF4 start with `btst` on RAM, call 0x35BDE (RAM tests only) and
    then 0x9746, which loads er1, er2, r0h and r0l before using them;
  - VOX 0xFBC8 calls 0x304EC, which calls 0x9718 (same loads, through 0x975C/0x976C)
    first.

  The only paths that keep the entry values are the early exits (`bset #0,@0xFF2009; rts`),
  which return them to the main loop exactly as a stock `rts` slot (0x15442) does for the
  same key.
- **What 0xE544 adds.** Before 0xE588 the F-menu path (a) refuses when 0xFF2048 bit 7 is
  set (`bset #0,@0xFF2009; rts`, at 0xE56A), (b) hands the function to the SWAP-assign
  routine 0x1143C when 0xFF201E bit 0 is set, and (c) stores the function in 0xFF249C. The
  store is read only at 0xE576 and 0xE580 (the short-release and long handlers of keys
  80–87), so skipping it changes nothing for keys 53–57. The SWAP-assign mode is entered
  from the F screen, whose touch table (12) has no tiles [inferred]; it is not
  reproduced.
- **Answer.** Direct use is safe for registers and stack, but would skip gate (a). The
  patch therefore uses three stubs that apply gate (a) exactly as 0xE544 does and then
  `jmp` to the handler, which keeps the entry stack untouched.

### 9.3 Lock and gates on the touch path [verified]

Question 2 of §7.5: do the panel lock (0xFFB312 bit 5), 0xFF2048 bit 7 and 0xFF2014 bit 6
block touch keys? None of the three is read in the key state machine, key scan, touch
image and the six tables (0x152BA–0x16966): a byte census of their absolute operands
(`00 FF 20 48`, `00 FF 20 14`, `00 FF B3 12`, and the low words alone) finds none there.
The readers of each are listed below. The tile keys therefore
get exactly the gates of the handlers they call.

- **0xFFB312 bit 5 (lock).** Toggled at 0xBA7C and by CAT LK (0x221F2/0x221FC). Read at
  0x51AE (indicator), 0x13CB6 (a path that also checks the scope and sub-screen flags;
  the dial [inferred]), 0x1EF10/0x1F342/0x1F354 (`bld`, frame building) and 0x22214
  (CAT). The other absolute uses of 0xFFB312 test other bits, apart from 0x8530, which
  points er3 at 0xFFB312 for a two-byte copy through 0x9594 (a settings save
  [inferred]). None is in a key handler used here, so **the lock does not block the panel TUNER and SPLIT keys, and does not block
  the tiles either.**
- **0xFF2048 bit 7.** Set only at 0x14D8 (start-up, when 0xFF2005 & 7 is 0, 2, 3 or 6;
  RAM is zeroed at 0x98A before that), never cleared by a bit operation or byte store. Its meaning is
  [unverified]. It is tested at the start of most panel press handlers, including **TUNER
  0xA856 and SPLIT 0xB8DC**, and by the F-menu (0xE544) and soft-key (0xC404..0xC70C)
  paths, each refusing and setting "consumed". The ATT, IPO and VOX handlers do not test
  it, so the tile-keys stubs do (§9.2). With the bit set, every tile does nothing.
- **0xFF2014 bit 6.** Set at 0x30886 together with a 1000-count timer 0xFF2408, cleared by
  0x3089A (when the timer runs out, and when a handler calls it) and at 0x308C8. Its
  meaning (a timed pop-up) is [inferred]. Only the soft keys refuse while it is set
  (0xC46E). The F-menu path does not test it, and ATT 0xECBE, IPO 0xED54, TUNER 0xA872 and
  SPLIT 0xB940 call 0x3089A, which clears it. The VOX handler 0xFBC8 does not test it
  itself (its callees were not followed for this bit). The tiles
  behave like the F-menu keys and the panel keys here.
- **Gates every key shares.** The press path of the state machine (0x152DA–0x15300) needs
  0xFF2008 bit 3 set, 0xFF2016 bit 7 clear, 0xFF2009 bit 3 set and bit 2 clear. These hold
  for panel keys and tiles alike.

### 9.4 Tune and quick split stay out of reach [verified]

- 0xAA64 (tune) has one 32-bit image, its key-9 long slot 0x15D66, and one `jsr`, CAT AC2
  at 0x209C8. 0xB990 (quick split) has its key-26 long slot 0x15DAA and CAT at 0x237D4.
- 0xA938 (the TUNER tap) writes 0 to 0xFF2021 and 0xFF2022 and sets only bit 7 of 0xFF2022
  (0xA962). The tune request, 0xFF2022 bit 4, is set only at 0xAAA8 and 0xAAC8 inside
  0xAA64. 0xFF2021 bit 7 is set only at 0x33638 (in 0x33630, called only from 0x335CE) and
  0x34820 (in 0x347DE, called only from 0xAAB2 inside 0xAA64). The bit-operation census
  covers every `bset`/`bclr`/`mov.b` to the two bytes.
- So a tile with press 0xA856, short release 0xA938 and `rts` in every other slot cannot
  start a tune cycle, whether it is tapped, held, slid onto or stuck. The golden test
  checks that the patched image still references 0xAA64 and 0xB990 only where stock does.

### 9.5 The patch [verified]

`patches/tile-keys/tile-keys.toml`, MAIN key = 48 + touch code:

| code | key | press (0x1572A + 4·key) | short release (0x15A36 + 4·key) | long, held, multi, release |
|---|---|---|---|---|
| 5 ATT | 53 | 0x157FE → 0x3E240 (stub → 0xEC64) | `rts` | `rts` |
| 6 IPO | 54 | 0x15802 → 0x3E24E (stub → 0xECF4) | `rts` | `rts` |
| 7 TUNER | 55 | 0x15806 → 0xA856 | 0x15B12 → 0xA938 | `rts` |
| 8 SPLIT | 56 | 0x1580A → 0xB8DC | 0x15B16 → 0xB954 | `rts` |
| 9 VOX | 57 | 0x1580E → 0x3E25C (stub → 0xFBC8) | `rts` | `rts` |

The stubs (52 bytes, 0x3E240–0x3E273, WS8's block):

```
3E240  btst #7,@0xFF2048:32 ; bne 0x3E26A ; jmp @0xEC64:24   (ATT)
3E24E  btst #7,@0xFF2048:32 ; bne 0x3E26A ; jmp @0xECF4:24   (IPO)
3E25C  btst #7,@0xFF2048:32 ; bne 0x3E26A ; jmp @0xFBC8:24   (VOX)
3E26A  bset #0,@0xFF2009:32 ; rts                             (refused: consumed)
```

`btst` changes only Z, which every handler overwrites before reading (§9.2). Only codes
5–9 change. On a stock TFT, which never sends them, nothing changes.

What is not verified here: the TFT that sends codes 5–9 does not exist yet, and the run
behaviour is checked by `docs/bench/tile-keys.md`.
