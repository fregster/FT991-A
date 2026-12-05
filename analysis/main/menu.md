# FT-991A MAIN menu system (WS3 D3.2)

Static analysis of MAIN V02-07. Nothing was executed. Every claim is tagged **verified**,
**inferred** or **unverified**. Menu numbers follow the operating manual (001–153); the
index used inside the code is `number − 1` (0–152, max 0x98).

## TL;DR

- **There is no generic descriptor table.** [verified] The menu is spread over:
  - one packed array of **name records**;
  - **seven 153-way switches** (increment, decrement, "is default", set default, format
    value, CAT EX set, CAT EX read);
  - a CAT digit-count table;
  - a **ROM image of the default settings**.

  Storage address, bit field, range, step and default are **immediates inside each item's
  case**, repeated in every switch that needs them.
- **Storage:**
  - menu values live in the RAM block **0xFFB3A6–0xFFB46D** (200 bytes), loaded from and
    saved to EEPROM 0x1BB–0x282;
  - a few items sit in the preceding block 0xFFB310–0xFFB3A5 (EEPROM 0x125);
  - values are packed as nibbles, 2-bit fields and single bits. [verified]
- **Item 116 SCP SPAN FREQ traced end to end** (§3). The 5/10/20 kHz spans still have
  strings, scope parameters and a span table in MAIN. Only **three clamp instructions**
  block them. [verified]
- **Extending a range is an in-place patch** (§4.1).
- **Adding item 154 means relocating** the name array, the seven switch tables and the
  digit table, then patching seven count constants (§4.2).
- **The TFT does not need the item count**: MAIN sends three finished text lines
  [inferred].

## 1. Tables [verified]

| what | where | form |
|---|---|---|
| name records | 0x1A540–0x1BD27, 153 × 40 bytes | `"NNN "` + 12-character group + 24-character name, ASCII and space-padded. The number is literal text. Only reference: `add.l #0x1A540,er1` at 0x2E300 (menu screen builder) |
| generic option strings | 0x1BD28… (AUTO, MANUAL, OFF, …) and per-item 16-byte string tables (e.g. 0x1C858) | they follow the name records with no free space between |
| increment (front panel) | switch at 0x16A06 | `jsr 0x2C38E`, then word 0x0098, then 153 longwords |
| decrement | switch at 0x175F8 | the same |
| "value equals default?" (carry set = equal; drives the per-line marker) | switch at 0x1817E | the same |
| set to default | switch at 0x18C32, entry 0x18C08 | the same. **No static caller was found** [unverified: dead code or a computed call] |
| value → 16-character text | switch at 0x19640 | the same |
| CAT `EX` set | switch at 0x1C968 | the same. The P2 digit count per item is in a byte table at 0x1CBD2 (153 bytes, read at 0x1C94A) |
| CAT `EX` read | switch at 0x1E0A6 | the same |
| default image | ROM 0x73A6–0x7503 = RAM 0xFFB310–0xFFB46D | the menu part is 0x743C–0x7503 |

Entry points [verified]:

- **0x16966.** The dial moves the cursor when not editing. The current item index is
  0xFFB316 and the cursor row on screen is 0xFFB317, both in the EEPROM-backed block, so
  the last position is remembered [inferred]. The index wraps at 0x16978 (`cmp.b #0x99`)
  and 0x169A4 (`mov.b #0x98`).
- **0x169C6.** The dial changes the value in edit mode (bit 5 of 0xFF201D). Bit 2 of
  0xFF2010 selects increment or decrement. Both call 0x202A0 first, which marks the item in
  the auto-information bitmap 0xFF2D82 (1 bit per item, 20 bytes).
- **Menu key 0xA722.** It refuses to edit some items (for example 087) and sends 151 to a
  special editor. When leaving edit with a change it saves the cursor (0x8544) and the menu
  block (**0x8420**, which writes 0xC8 bytes from 0xFFB3A6 to EEPROM 0x1BB).
- **CAT `EX` (0x21854):**
  1. Converts the 3-digit number (0x294E2) and accepts 1–153 (`cmp.w #0x9A` at 0x21896).
  2. A parameter length of 3 means read. Otherwise it checks the length against
     `0x1CBD2[index] + 3` and dispatches the set switch.
  3. A set case returns carry set for OK or carry clear for `?;`. On success the handler
     saves the block (0x8420) and sets refresh flags.
- **Auto-information of menu changes.** 0x2018C–0x2025A loops over the dirty bitmap (to
  index 0x98) and emits `EXnnn…;` through the EX-read code. [verified loop; AI trigger
  inferred]

## 2. Defaults and reset [verified code; key combinations inferred]

Defaults exist **twice**, and the two copies must agree:

1. the ROM default image;
2. the per-item set-default and is-default cases.

The reset routines are:

- **0x82EA, menu reset:** writes the 0xC8 bytes from 0x743C to EEPROM 0x1BB, then runs the
  post-default fix-ups at 0x7082.
- **0x7070, full reset** (inside the sequence at 0x6EFC): writes 0x15E bytes from 0x73A6 to
  EEPROM 0x125.
- **0x82C0–0x82D8:** keeps a few setup bytes across the reset (the time zone among them).
- The fix-ups at 0x7082 are radio-configuration dependent and are not documented here.

## 3. Item 116 SCP SPAN FREQ, fully traced [verified]

| step | detail |
|---|---|
| name | record 0x1B738 `"116 SCOPE       SCP SPAN FREQ"` |
| storage | low nibble of 0xFFB448. Every writer preserves the high nibble |
| default | 4 (100 kHz), in both the ROM image at 0x74DE and the default case 0x19468 (`and.b #0xF0; or.b #0x04`). The is-default test is at 0x18A14 |
| increment | 0x173B8: `+1`, clamped to **≤ 7** |
| decrement | 0x17F6E: `−1`, clamped to **≥ 3** (`cmp.b #3` at 0x17F80, `mov.b #3` at 0x17F84) |
| CAT set | `EX116nn;` at 0x1DD1E: 2 digits (0x1CDD0), rejected if `< 3` (`cmp.w #3` at 0x1DD2C) or `≥ 8` (0x1DD34). Matches the manual (03 = 50 kHz … 07 = 1000 kHz) |
| CAT read | 0x1EA84 → 2 BCD digits + `;`, length 8, `bra 0x2040C` |
| display | formatter 0x1A282: the 16-byte string at 0x1C858 + 16·value. Indices 0–7 are `5kHz`, `10kHz`, `20kHz`, `50kHz`, `100kHz`, `200kHz`, `500kHz`, `1000kHz` |
| consumer | 0x2C2FE indexes three 8-entry tables: span in kHz at 0x2C328 {5, 10, 20, 50, 100, 200, 500, 1000}; words at 0x2C338 {56 … 11102}; longwords at 0x2C348. It is used by the scope engine set-up (0x2C2E4, writing 0xFF9976/7E/80) and by the scope packet to the TFT (0x2F8D2, frame `!` at 0xFF263C). The meaning of the second and third tables is inferred (step and start word, see `analysis/tft/NOTES.md` §3.1) |

**For WS8 (span unlock)** [verified sites; behaviour at 5/10/20 kHz unverified]:

- Lowering the minimum from 3 to 0 needs:
  - the decrement clamp: the immediates at 0x17F80 and 0x17F84;
  - the EX-set check at 0x1DD2C;
  - the CAT manual range for `EX116`.
- Strings, the span table and the scope parameters already cover indices 0–2.
- Whether the TFT axis labels and the synthesiser and detector behave sensibly at those
  spans is untested and needs a bench procedure.

A second item was traced as a cross-check: **001 AGC FAST DELAY**.

- It is a word at 0xFFB3B0 in ms; the ROM default is 300.
- Increment (0x16C70) adds 20 and clamps at 4000.
- EX set (0x1CC6C) accepts 20–4000 and requires a multiple of 20.
- The formatter appends "ms".

## 4. Changing the menu

### 4.1 Extend the range of an existing item (in place)

1. Patch the clamps in **every** switch case that enforces them: increment, decrement and
   EX set. The is-default and default cases only matter if the default changes.
2. Make sure the formatter's string table and the consumer's tables cover the new values.
3. Check for other readers of the storage byte. For item 116, an absolute-reference scan
   finds only the seven switch cases and 0x2C2FE [verified for absolute references;
   indirect access not excluded].

### 4.2 Add a new item (for example 154, an on/off flag)

> **Superseded for this project by §7**, which adds items 154+ through wrappers and a slot
> table and copies no Yaesu table. The relocation plan below is kept as the analysis that
> located the sites.

Every structure that knows the count is fixed-size and packed, so **relocate** into free
flash (`code_placement.md`: 0x3E000 and up):

1. **Name records:** copy the 153 records plus the new one and patch `add.l #0x1A540` at
   0x2E300.
2. **The seven switches** (0x16A06, 0x175F8, 0x1817E, 0x18C32, 0x19640, 0x1C968,
   0x1E0A6):
   - for each, copy the `jsr 0x2C38E` and its table with max = 0x99 and a 154th target to
     the new area;
   - replace the original `jsr 0x2C38E` with a `jmp` to the copy.

   The helper pops its return address as the table pointer (`mov.l @er7+,er1` at 0x2C390),
   and every case ends in `rts` to the switch's caller, so this works [verified helper;
   approach inferred].
3. **Digit table** 0x1CBD2: copy it with one more byte and patch the reference at 0x1C94A.
4. **Count constants** [verified sites]:
   - EX range 0x21896 (`cmp.w #0x9A` → 0x9B);
   - cursor wrap 0x16978 (`cmp.b #0x99`) and 0x169A4 (`mov.b #0x98`);
   - screen builder 0x2E2C6, 0x2E2E4 and 0x2E332;
   - auto-information loop 0x20258.

   The dirty bitmap covers up to 240 items: 0x2028C clears 30 bytes from 0xFF2D82, and
   0xFF2D82 is the only absolute reference into it [verified].
5. **Special-index checks** at 0xA728 and 0xA732 stay valid if the new item is appended at
   the end.
6. **Storage:** use a free bit inside the 200-byte menu block, so the EEPROM save and load
   (0x8420/0x8434) and the reset images need no resizing. Put the default into the ROM
   image byte (0x743C + offset) **and** into the new default and is-default cases.
   Candidates [inferred, both with zero absolute references and ROM default 0]:
   - **bits 0–6 of 0xFFB445** (only bit 7, the waterfall flag, is used);
   - **0xFFB468–0xFFB46D** (the 6 bytes at the end of the block).

   Indexed walks over the block exist (e.g. 0x150AC and 0x1522C), so confirm before use.
7. Write the seven new cases (increment, decrement, is-default, default, format, EX set,
   EX read) and the consumer, for example a parameter sender (`dsp_link.md` §3).
8. **TFT:** the menu screen is built by MAIN at 0xFF2707 (0x2E292, frame `@`). It holds
   the cursor row, a flags byte, and three lines of 40-byte name plus 16-byte value. It is
   sent only when it differs from 0xFF28FB. No item count is sent, so the TFT needs no
   change [inferred; whether a scroll bar uses some other field was not checked].
9. **CAT `EX`:** the digit table and the range constant above make `EX154` work. Document
   it as a vendor extension.

## 5. Discrepancies

- **EX 153 (WIRES DG-ID):** the firmware's digit table says 3 digits, while the CAT manual
  1711-D says 2. The firmware wins [verified]. This should be recorded in
  `analysis/cat/commands.yaml` (left for a CAT-catalogue update).

## 6. Do-not-touch items

Named only, by the publication policy:

- 087 (radio identity);
- 137–140 and 149 (transmit power and emergency transmit);
- 039 (reference-frequency adjustment);
- the post-reset fix-ups at 0x7082.

## 7. Menu extension (mx): wrappers and registry [verified]

`patches/menu-ext/menu-ext.toml` is the one shared set that every menu-item set depends
on. It copies no Yaesu table: every hook keeps stock behaviour for indices 0–152 and
handles 153+ itself. With no slot filled the radio behaves as stock
(`tests/golden/test_menu_ext.py` runs both images through an H8SX interpreter for every
input value).

### 7.1 Hooks [verified sites and contracts]

| Site | Stock bytes | Becomes | Contract it keeps |
|---|---|---|---|
| 0x16A06, 0x175F8, 0x1817E, 0x18C32, 0x19640, 0x1C968, 0x1E0A6 | `jsr 0x2C38E` + table | `jsr mx_sw_*` (table left in place) | index in r0l; below 153 → `jmp 0x2C38E` with the stack untouched, so the stock helper pops the table pointer as before |
| 0x2E300 | `add.l #0x1A540,er1` | `jsr mx_name; nop` | er1 = name record address (index × 0x28 on entry) |
| 0x16976, 0x2E2E2, 0x2E330 | `inc r0l; cmp #0x99; bcs; mov #0` | `jsr mx_next; nop; nop` | r0l = (r0l + 1) mod count; er1 kept |
| 0x1699E | `andc; subx #1; bcc; mov #0x98` | `jsr mx_prev; nop; nop` | r0l = (r0l − 1) mod count |
| 0x2E2C2 | `sub.b r0h,r0l; bcc; add #0x99` | `jsr mx_sub; nop` | r0l = (r0l − r0h) mod count |
| 0x20256 | `inc r0l; cmp #0x99` (then `bcs`) | `jsr mx_inc_cmp` | carry as `cmp count` |
| 0x21896 | `cmp.w #0x9A,r0` (then `bcc ?;`) | `jsr mx_ex_range` | carry as `cmp count + 1` |
| 0x1C94A | `mov.b @(0x1CBD2,er0),r1l` | `jsr mx_digits; nop; nop` | r1l = digit count |

No stock code branches into the middle of a hooked range: a scan of every branch and
call target in the disassembly finds only 0x1C94C, the second half of a `brn`/`bls`
pair that decodes data as code (0x1C8FE, 0x1C92A), not a real target [verified]. The two
hooks whose flags feed a branch (0x20256 `bcs`, 0x21896 `bcc`) return the carry exactly as
stock, and the test compares it; after every other hook the next stock instruction sets
the flags afresh (a store, push, `inc` or `dec`) [verified].

Out-of-range indices behave as stock: the stock helper returns (`rts`) for an index above
its table's maximum, and `mx_sw_*` does the same (`adds #4,er7; rts`) for 153 and up when
no slot covers them.

### 7.2 Slot table and descriptors

- **Slot table at 0x3F800**, 16 longwords: slot *n* is menu item 154 + *n* (index 153 + *n*),
  items 154–169.
  Erased (0xFFFFFFFF, bit 7 of the first byte set) means empty. A dependent set fills its
  slot with a 4-byte `[[section]]` holding the address of its descriptor, so two sets
  never write the same bytes.
- **Count** = 154 + the highest filled slot, or 153 when none is filled (`mx_count`,
  computed on every call; there is no RAM copy to go stale).
- **Gap:** an empty slot below a filled one shows the placeholder item
  `--- (NOT INSTALLED)`, value `----`, always "default", EX set refused, EX read `?;`.
- **Descriptor** (69 bytes, any address):

  | Offset | Size | Content |
  |---|---|---|
  | 0 | 40 | name record as the menu screen shows it: `"154 "`, group, name (ASCII, space-padded, same layout as the stock records at 0x1A540) |
  | 40 | 4 | increment case |
  | 44 | 4 | decrement case |
  | 48 | 4 | is-default case (carry set = default) |
  | 52 | 4 | set-default case |
  | 56 | 4 | value-text case (r0l = value; copy 16 bytes to er3, e.g. via 0x19936 with er1 = text) |
  | 60 | 4 | CAT EX set case (carry set = accepted, clear = `?;`) |
  | 64 | 4 | CAT EX read case (answer via 0x2040C, or `jmp 0x203FA` for `?;`) |
  | 68 | 1 | CAT EX parameter digit count |

  Each case is entered exactly as a stock case is: by `jmp` from the switch, with the
  switch's return address on the stack, and returns with `rts`.
- **Sixteen slots fit the firmware's own structures**: the dirty bitmap is 30 bytes
  (indices 0–239, §4.2 step 4), and every access to it is indexed by an item index below
  the count, so with at most 169 items only bytes 0–21 (0xFF2D82–0xFF2D97) are ever
  touched [verified: 0xFF2D82 is the only absolute reference; the accesses are 0x201F6,
  0x20204, 0x202BC/0x202C6 (indexed by item or cursor) and the clear at 0x2028C, which has
  no static caller]. Bytes 22–29 (0xFF2D98–0xFF2D9F) are zeroed at start-up (0x98A) and
  otherwise unused; §7.3 allocates them. The slot table ends at 0x3F83F, where the
  `ext-tx` item code starts, so a longer table would need a new place.

### 7.3 Registry

Items:

| Item | Owner | Storage (RAM / EEPROM) | Status |
|---|---|---|---|
| 154 EXT TX | WS7 `ext-tx-menu` (opt-in, default off, `SAFETY.md`) | 0xFFB468 / 0x27D | `patches/ext-tx/ext-tx-menu.toml`, descriptor 0x3F840 |
| 155 WF REF LEVEL | WS7 `menu-waterfall` for WS8 (issue #167) | 0xFFB469 / 0x27E | `patches/menu-waterfall/`; steps 0–9 stored as 16 × step, sent by `scope-frame` in frame 0x21 byte 0x62 |
| 156 WF RANGE | WS7 `menu-waterfall` for WS8 (issue #167) | 0xFFB46A / 0x27F | `patches/menu-waterfall/`; FULL, 1/2 … 1/10 stored as 16 × step, frame 0x21 byte 0x63 |
| 157 WF TRACE | WS7 `menu-waterfall` for WS8 (issue #167) | 0xFFB46B / 0x280 | `patches/menu-waterfall/`; 0 RAW, 1 AVERAGE, 2 PEAK HOLD, frame 0x21 byte 0x64 |
| 158 SCOPE LAYOUT | WS7 `menu-display` for WS8 (issues #81, #159) | 0xFFB46C bits 0–1 and 3 / 0x281 | `patches/menu-display/`; values 1–5; frame 0x21 byte 0x52 bits 1–2 and 4 |
| 159 DISPLAY STYLE | WS7 `menu-display` for WS8 (issue #81) | 0xFFB46C bit 2 / 0x281 | `patches/menu-display/`; frame 0x21 byte 0x52 bit 3 |
| 160 DNR RESPONSE | WS7 `menu-dsp` for WS6 (issue #84) | 0xFFB46D bit 0 / 0x282 | `patches/menu-dsp/`; DSP ID 0x7C |
| 161 DNF SPEED | WS7 `menu-dsp` for WS6 (issue #84) | 0xFFB46D bits 1–2 / 0x282 | `patches/menu-dsp/`; DSP ID 0x7D |
| 162 DNR ALGORITHM | WS7 `menu-dsp` for WS6 (issue #84) | 0xFFB46D bits 3–4 / 0x282 | `patches/menu-dsp/`; DSP ID 0x7B |
| 163 SWR PROTECT | WS7 `swr-protect` (D7.7, ADR 0013; default ON) | 0xFFB445 bit 0, inverted (1 = OFF) / 0x25A | `patches/swr-protect/`, descriptor 0x40930; `EX163` sets refused; fail-safe storage, `f0_facts.md` F0.1 |
| 164–165 | reserved: CW DECODE, CW DEC BW (plan C4) | 0xFFB46D bits 5–7 (plan) | — |
| 166–169 | unallocated | — | free |

The storage bytes are the end of the 200-byte menu block (§4.2 step 6), so the stock
EEPROM save and load carry them without change. Items 158 and 159 share 0xFFB46C;
0xFFB46D, the last spare byte, is shared by items 160–162.

Run-time RAM (not saved), in the unused tail of the dirty bitmap (§7.2):

| Bytes | Owner | Use |
|---|---|---|
| 0xFF2D98–0xFF2D9A | `menu-dsp` | shadows of DSP IDs 0x7C, 0x7D, 0x7A |
| 0xFF2D9B | `menu-dsp` | shadow of DSP ID 0x7B (item 162) |
| 0xFF2D9C–0xFF2D9F | unallocated | |

Project RAM area 0xFFB500–0xFFB7FF (no stock reference, zeroed at start-up by 0x98A;
`patches/swr-protect/README.md`, verified for D7.7):

| Bytes | Owner | Use |
|---|---|---|
| 0xFFB500–0xFFB6FF | reserved: SWR sweep, 512 B (ADR 0015 §3) | |
| 0xFFB700–0xFFB70F | `swr-protect` | cap, flags, window, counters (`patches/swr-protect/README.md`) |
| 0xFFB710–0xFFB75F | reserved: CW decoder ring (plan C4) | |
| 0xFFB760–0xFFB7FF | unallocated | |

Frame 0x21 (and `p`) byte 0x52, built at 0x2F8C2 (stock: bit 6 = menu 115):

| Bit | Meaning | Set by |
|---|---|---|
| 0 | extended TX on (indicator) | `ext-tx-menu`, hook at 0x2F8C2 |
| 1–2 | bits 0–1 of item 158 value − 1 | `menu-display`, hook at 0x2F8D0 |
| 3 | item 159 (1 = NEW) | `menu-display`, hook at 0x2F8D0 |
| 4 | bit 2 of item 158 value − 1 (1 only for 5 SPECTRUM ONLY) | `menu-display`, hook at 0x2F8D0 (issue #159) |
| 6 | menu 115 (stock) | stock code, kept by both hooks |

Code in free flash (`code_placement.md` §1):

| Range | Owner |
|---|---|
| 0x3E000–0x3E0FF | `cat-build-id` (YI) |
| 0x3E100–0x3E1FF | `ext-tx` core (selector helpers, YX) |
| 0x3E200–0x3EFFF | WS8 |
| 0x3F000–0x3F7FF | `menu-ext` core (uses 0x3F000–0x3F22F) |
| 0x3F800–0x3F83F | slot table (one longword per item 154–169) |
| 0x3F840–0x3F9FF | `ext-tx` menu item: item 154 descriptor, cases, indicator helpers and disarm hooks (uses 0x3F840–0x3F993 and 0x3F9A0–0x3F9BF) |
| 0x3FA00–0x3FDFF | `menu-display`, items 158 and 159 (uses 0x3FA00–0x3FC7B) |
| 0x3FE00–0x401FF | `menu-dsp`, items 160–162 and the DSP senders (uses 0x3FE00–0x401EB) |
| 0x40200–0x405FF | `menu-waterfall`, items 155–157 (uses 0x40200–0x405E7) |
| 0x40600–0x406FF | `rx-state-bits` (not a menu item; uses 0x40600–0x40663) |
| 0x40700–0x407FF | `cat-ext` vendor CAT table (not a menu item; code 0x40700–0x40797, slots 0x407C0–0x407FF) |
| 0x40800–0x408FF | `cat-dnr` vendor CAT handlers YN and YL (not a menu item; uses 0x40800–0x40883 and 0x40890–0x408F3) |
| 0x40900–0x40FFF | `swr-protect`, item 163, `YS`, stage and hooks (uses 0x40900–0x40D8D; `swr_curve` entry 0x40900, menu-independent, ADR 0015) |
| 0x41000–0x417FF | reserved: SWR sweep (plan W3) |
| 0x41800–0x418FF | `main-loop-ext` dispatcher and stage slot table (not a menu item; uses 0x41800–0x41823 and slots 0x418C0–0x418FF) |
| 0x41900–0x41CFF | reserved: CW decoder (plan C4) |

A new menu item claims a row here and a slot in its patch set's README before it is
written.
