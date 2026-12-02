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

   The dirty bitmap (20 bytes) covers up to 160 items [inferred: the RAM after 0xFF2D95
   was not checked].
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
