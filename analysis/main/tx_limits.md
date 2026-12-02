# FT-991A MAIN transmit-limit selection (WS3 D3.5)

Static analysis of MAIN V02-07. Nothing was executed. Claims are tagged **verified**,
**inferred** or **unverified**.

**Scope.** This note documents the selection logic only as deeply as WS7 D7.5 needs to
implement the opt-in, default-off menu flag of `SAFETY.md`, i.e. "wide limits allowed by the
radio's configuration **or** menu flag set". By project policy it does **not** describe how
the radio's configuration word is produced or changed (hardware, EEPROM, service commands);
those details are kept out of this public repository.

`scripts/tx_limits.py MAIN.bin` pins every instruction this note relies on and decodes the
tables. All 12 checks pass on stock V02-07.

## TL;DR

- **TX permission check: 0x2844A** returns carry set if the current TX frequency
  (0xFF23D0) is allowed. It is called when transmit is requested (0x28324, which drops the
  TX request bit 3 of 0xFF2024 on carry clear) and at 0x2834E and 0x28EBA. [verified]
- **Table selector: 0x284C2** returns er2 = pointer to the first range, r4 = range count,
  carry set (or carry clear = no transmit allowed). The ranges are tested by 0x28490 with
  0x291B0 (inclusive [lo, hi], big-endian Hz, upper edge stored as `edge − 1`). [verified]
- **Selection** [verified code]:
  1. If bit 7 of 0xFF201D is set → special table 0x28898. [meaning of that flag unverified]
  2. Band class `c = 0xFF2072 & 7` (or 0xFF20D3 & 7 in some split/TX cases, routine
     0x281FE). `c == 2` → carry clear (no transmit) [class meanings inferred: 3/4 are the
     144/430 MHz classes, 2 a receive-only class].
  3. `c` in {3, 4}: if **bit 3** of the configuration byte 0xFF2005 is set → **wide
     table B** (0x2855E: 137–164, 420–470 MHz).
  4. other classes: if **bit 7** of 0xFF2005 is set → **wide table A** (0x2854C: 1.8–30,
     50–54 MHz).
  5. otherwise → region table `0x2852C[0xFF2005 & 7]` (8 pointers, §2).
- 0xFF2004/0xFF2005 is the radio's **configuration word**, assembled during start-up from
  the factory configuration [verified that it is written during start-up; its sources and
  write paths are intentionally not published].
- **Patch points for D7.5**: the two `btst` instructions at **0x284E8** (bit 7) and
  **0x284FA** (bit 3). Each is 8 bytes; replacing each with a 4-byte `jsr` to a helper plus
  two `nop`s keeps the following `beq` unchanged (§3). With the menu flag clear the helpers
  produce exactly the stock Z flag, so behaviour is identical to stock.

## 1. Code (excerpt, stock V02-07)

```
0x284D4  jsr   @0x281FE          ; r6l = band class
0x284E8  btst  #7,@0xFF2005:32   ; wide-A allowed?
0x284F0  beq   0x2850C           ; no -> region table
0x284F2  mov.l #0x2854C,er2      ; wide table A
0x284FA  btst  #3,@0xFF2005:32   ; wide-B allowed? (classes 3/4)
0x28502  beq   0x2850C
0x28504  mov.l #0x2855E,er2      ; wide table B
0x2850C  mov.b @0xFF2005:32,r2l  ; region index = low 3 bits
```

## 2. Tables [verified data]

Format: big-endian halfword count, then `count` pairs of big-endian longwords
`(low Hz, high Hz − 1)`.

| table | address | ranges (MHz) |
|---|---|---|
| region [0] | 0x28570 | 1.8–2, 3.5–4, 7–7.3, 10.1–10.15, 14–14.35, 18.068–18.168, 21–21.45, 24.89–24.99, 28–29.7, 50–54, 144–148, 430–450 |
| region [1] | 0x285D2 | as [0] but 144–146, 430–440 |
| region [2] | 0x28634 | 13 ranges incl. 5.25–5.4065; 160 m from 1.81; 80 m to 3.8; 40 m to 7.2; 6 m to 52 |
| region [3] | 0x2869E | 13 ranges incl. 5.3515–5.3665; 80 m to 3.8; 40 m to 7.2; 6 m to 52 |
| region [4] | 0x28772 | 12 ranges; 160 m 1.83–1.85; 40 m to 7.1; 6 m to 52 |
| region [5], [6] | 0x287D4, 0x28836 | identical to [0] |
| region [7] | 0x28708 | 13 ranges with ±0.5 MHz-wide HF segments (7–7.5, 10–10.5, …, 28–30) |
| wide A | 0x2854C | 1.8–30, 50–54 |
| wide B | 0x2855E | 137–164, 420–470 |
| special | 0x28898 | 1.8–56, 137–164, 420–470 |

(`tx_limits.py` prints every range.) Which country/version uses which index is not
documented here.

The third-party "TX unlock" (`NOTES.md` §3) NOPs both `beq`s (so wide tables are always
used) and widens table A in place. The project's extended TX must **not** do either: it
selects the existing wide tables only when the opt-in flag is set (`SAFETY.md`).

## 3. Proposed D7.5 patch shape [inferred; for WS7 to implement and bench-test]

- Allocate the flag in a free menu-block bit (`menu.md` §4.2), default 0, so it persists in
  EEPROM with the menu block.
- At 0x284E8 replace `6A 30 00 FF 20 05 73 70` with `5E 03 Ex xx 00 00 00 00`
  (`jsr helperA; nop; nop`); same at 0x284FA with `helperB`.
- `helperA`: `btst #7,@0xFF2005:32; bne done; btst #<bit>,@<flag>:32; done: rts`.
  `helperB` is identical with bit 3. `rts` does not change CCR (stock code already returns
  results in CCR across `rts`, `code_placement.md` §2), so the existing `beq` sees "neither
  set" exactly as before. [verified that `rts` preserves CCR use; helper inferred]
- With the flag clear, helper output equals the stock `btst` result for every value of
  0xFF2005: the golden test for D7.5 should assert this by symbolic/table comparison plus
  `tx_limits.py`'s pinned bytes. A production golden test belongs in `tests/golden/`
  (WS1/WS7); WS3 provides the pins.
- Required UI pieces (confirmation step, on-screen indicator, CAT read-back) are WS7's.

## 4. Open questions

- Meaning of bit 7 of 0xFF201D (special table) and the exact band-class encoding.
- Whether other code paths (e.g. TX power or band-change logic) also consult the
  configuration word; only the frequency permission check was traced. A full xref of
  0xFF2005 exists locally (42 references) and was not published.
