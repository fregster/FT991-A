# Scope settings in frame 0x21: the MAIN side (WS8 D8.3 item 4)

Static analysis of the decoded stock MAIN V02-07 (`AH067_V0207.SFL`, SHA-256 `17e24a1a…ef4622cd`)
and its disassembly (GNU objdump 2.43.1, `-m h8300sx`). Nothing was executed. Claims are
tagged **verified**, **inferred** or **unverified**. The TFT side, which reads these bytes, is
in `display_options.md` §15. This file is the evidence for `patches/scope-frame/`.

## 1. Hook site, MAIN V02-07 [verified]

- **Who builds the bytes.** The 19 scope bytes (frame offsets 0x52–0x64) are written by
  0x2F8C2 with `mov.b …,@er2+`.
  - The frame-0x21 builder 0x2F8AE falls into it.
  - The frame-'p' builder 0x2F93C calls it (`jsr @0x2F8C2:24` at 0x2F952).
  - 0x2F8C2 has no other caller. The two builders are called from 0x2C6EE and 0x2C91E, and
    no 32-bit word in the image equals 0x2F8AE, 0x2F8C2 or 0x2F936.
- **How it ends:**

  | address | bytes | instruction |
  |---|---|---|
  | 0x2F92C | `6a 28 00 ff b4 4a` | `mov.b @0xFFB44A:32,r0l` (colours) |
  | 0x2F932 | `01 73 6c a8` | `mov.b r0l,@er2+` (frame byte 0x61) |
  | 0x2F936 | `0b 72` | `inc.l #1,er2` |
  | 0x2F938 | `0b f2` | `inc.l #2,er2` |
  | 0x2F93A | `54 70` | `rts` |

  So bytes 0x62–0x64 keep the zeros left by the clear routines: 0x2CB7C for frame 0x21
  (0x65 bytes from 0xFF263C) and 0x2CB88 for 'p'.
- **What the callers need back.**
  - 0x2F8AE returns straight through the `rts`.
  - The 'p' builder pushes er2 before the call and pops it into er1 after. It then uses the
    returned er2 to copy the 19 bytes to the shadow 0xFF26F4 (`jsr @0x2C41A`, count 0x13) and
    to go on writing.
  - So the routine must return with **er2 advanced by exactly 3**. r0l is already clobbered
    by 0x2F8C2.
- **Patch.**
  - 0x2F936–0x2F939 becomes `5e 03 e2 00` (`jsr @0x3E200:24`); the `rts` at 0x2F93A stays.
  - At 0x3E200 the routine does `mov.b @0xFFB469+i:32,r0l; mov.b r0l,@er2+` for i = 0, 1, 2,
    then `rts`. That is 32 bytes, in the same encodings the stock code uses.
  - The `jsr` costs 4 bytes of stack, inside 0x2F8C2, which itself calls only 0x2C2FE.
- **Resend.** A changed value changes the 19 bytes the sender 0x2C6E6 compares with the shadow,
  so frame 0x21 is resent by itself (`display_options.md` §4.1).
- **Placement.** 0x3E200 is in the free flash (`code_placement.md` §1: 0x3D808–0x5FFFF is 0xFF
  and unreferenced, new code from 0x3E000). WS7 has 0x3E000–0x3E1FF; WS8 takes
  0x3E200–0x3E2FF.

## 2. RAM bytes 0xFFB469–0xFFB46B [verified unless tagged]

**No individual reference.**

- No instruction addresses 0xFFB465–0xFFB46D with an absolute operand, in either `:32` or
  `:16` form. In the `:16` form the address would be written `0xb46x` and sign-extended.
- No 32-bit word in the image equals 0x00FFB465–0x00FFB46D.
- The disassembly has no immediate `0xb46x` or `0xffb46[5-d]`.
- No register loaded with a base address in 0xFFB300–0xFFB4FF reaches these bytes through
  a displacement or a post-increment. The only such uses are:
  - the three walks below, from 0xFFB3A6;
  - two 2-byte reads from 0xFFB342 (0x1E498–0x1E4AE);
  - the block operations below.
- The neighbours are 0xFFB464 (one `mov.l er0` at 0x70AA, so 0xFFB464–0xFFB467, EEPROM
  0x279) and 0xFFB46E onwards (EEPROM 0x2F85, a separate 3-byte record read at 0x6E46).

**Block operations that cover them** (the whole menu block 0xFFB3A6–0xFFB46D, 200 bytes):

| where | what | effect on 0xFFB469–0xFFB46B |
|---|---|---|
| 0x8434 | EEPROM 0x1BB → RAM, 0xC8 bytes (start-up load) | restored from EEPROM 0x27E–0x280 |
| 0x8420 | RAM → EEPROM 0x1BB, 0xC8 bytes (menu exit with a change) | saved |
| 0x82EE | ROM default image 0x743C → EEPROM 0x1BB, 0xC8 bytes (menu reset), then reload | set to ROM 0x74FF–0x7501 = `00 00 00` |
| 0x7070 | ROM 0x73A6 → EEPROM 0x125, 0x15E bytes (0x73A6 + 0x15E = 0x7504); a full reset [inferred role] | the same defaults |
| 0x98A | clears RAM 0xFF2002–0xFFBFE0 at boot, before the load | 0 until loaded |
| 0x24CEC / 0x24D40 | menu-block export and import (encoded with a key byte, a checksum per 10 bytes and a total; import at 0x24D80 copies 200 bytes, no range check) | exported and imported with the block |

The import's source is the buffer 0xFF377C, filled by the receive loop around 0x25000. That it
is the radio-to-radio settings clone is inferred. So a clone carries the three values with
the rest of the menu block, as it carries WS7's flag at 0xFFB468.

**The indexed walks from 0xFFB3A6 (0x150AC, 0x15116 and 0x1522C).**

What is verified:

- **The walks only read.** Each loop body is `mov.b @er2+,r0h; add.b r0h,r3h` plus a counter
  or compare. None of them writes through er2, so they cannot change 0xFFB469–0xFFB46B.
- **How far 0x15116 reads.** It is inside 0x150FA and runs only when the byte at 0xFFB471 is
  below 0x63. It adds bytes from offset 0 until the 8-bit running sum exceeds that value.
- **The other two walks are bounded by it:**
  - 0x150AC reads at most 5 bytes;
  - 0x1522C reads at most 6 bytes from 0x1518C (count + 1 < 7) or from 0x2BD48 (count < 6),
    and count − 1 bytes from 0x151E6.
- **Bytes 0–4 (0xFFB3A6–0xFFB3AA), which set how far the walks go, are never written
  individually.** The only writers are the block operations in the table. The default image
  holds `13 14 14 14 14` (sum 0x63), and no stock editor changes them.
- **Result:** with any menu block that stock MAIN writes itself (defaults, EEPROM, a save),
  0x15116 stops by offset 4, and none of the walks reaches offset 0xC3 (0xFFB469).

**Not verified:**

- An **imported** block (0x24D40) can carry any bytes that pass the checksums, and nothing
  range-checks bytes 0–4. With an import whose bytes 0–4 add up to less than 0x63 and whose
  following bytes are zero, 0x15116 could read past offset 0xC3. Code alone cannot bound
  this; it would need a stock radio to have exported such a block.
- Even then the walk only reads our bytes, which is the same thing it does to the stock menu
  values in between.

**EEPROM left over by third-party firmware** [unverified]: a radio that once ran a third-party
MAIN might hold non-zero bytes at EEPROM 0x27E–0x280. The TFT treats every value safely (any
ref/k is a window; modes 3–255 are the raw trace). A menu reset sets them to 0.
