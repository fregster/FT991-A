# PO in transmit for the New layout's split needles: MAIN side (WS8, §7.8 stage N3)

Static analysis of the decoded stock MAIN V02-07 (`AH067_V0207.SFL`, SHA-256 `17e24a1a…ef4622cd`)
with GNU objdump 2.43.1 (`-m h8300sx`). The TFT side relies on the census in
`status_block.md` §4 (stock TFT V02-00). Nothing was executed on hardware; the changed
builder code was run in the project's H8SX interpreter (`tests/h8sx_emu.py`) only. Claims are
tagged **verified**, **inferred** or **unverified**. This file is the evidence for
`patches/po-in-tx/`.

The problem (`scope_layouts.md` §7.8): the New layout's TX meter has two needles, PO and the
selected meter. Stock MAIN sends one meter value only, on its D/A, so in TX the TFT has PO only
when METER = PO. The common block (frame 0x20) has no whole unread byte, and its six free flag
bits are allocated to WS7's AGC/NB/DNR (#99).

## 1. Where an 8-bit value can go [verified unless tagged]

| option | result | tag |
|---|---|---|
| (a) a receive-only byte, reused in TX | **No such byte.** The S-meter never crosses serially (it is the D/A value). Every common-block byte is read by the stock TFT in some state (`status_block.md` §4.2). The candidates that are drawn only in some states, frame bytes 20–34 (C4FM station text and distance, drawn when sub-display mode = 3) and 72–81 (drawn when frame byte 2 bit 4 is set), are read whole whenever drawn. Mode 3 is C4FM, where TX is normal, and the meaning of frame byte 2 bit 4 (0xFF2065 bit 3) is unknown (`status_block.md` §5 question 2). Using them would need a gate in MAIN matching each TFT draw condition. | rejected; the gating is unverified |
| (b) frame 0x21 (scope) | Frame 0x21 is **not sent in TX**: its sender 0x2C6E6 is skipped while 0xFF200B bit 7 is set (`scope_layouts.md` §4). Its three spare bytes 0x62–0x64 are already used by `scope-frame` (#69). | rejected, verified |
| (c) the unread BCD nibbles: frame byte 10 bits 7–4 and frame byte 14 bits 3–0 | The stock TFT reads frame byte 10 bits 3–0 only and frame byte 14 bits 7–4 only, in every state (0x0C0136AC draws 8 digits, fb10 low nibble to fb14 high nibble; `status_block.md` §4.1, §4.2). No other reader. Together they are 8 bits. | **chosen** (§3, §4) |
| (d) another frame | Frames 0x71 and 0x73–0x75 do not carry the block, and 0x71 is sent only for about 1 s after start-up (`display_options.md` §8.2). A new frame type or a longer frame changes what the stock TFT parser sees; its behaviour on that is unverified (`display_options.md` §8.3, `status_block.md` §4.4). | rejected, unverified |

Why (c) was rejected for AGC (#99) and why that does not apply here: AGC is needed in receive,
where frame byte 14 bits 3–0 carry the real 1 Hz digit and the keypad path passes through the
same copy. PO is needed only in TX. The patch rewrites the two nibbles after the copy, and only
while TX is set. In receive the bytes are exactly stock (§3, emulation test).

## 2. The PO value [verified]

- **The meter task.** In one pass, MAIN reads the ADC into 0xFF24D0 (channel 0), 0xFF24CF
  (channel 1) and 0xFF24C1 (channel 2) at 0x30A2C, then calls 0x31298 at 0x300E0, then
  0x30B48 at 0x300E4. 0x30B48 writes the D/A DA0 (0xFFFF68), the meter line the TFT samples.
  [verified]
- **0x31298 always computes PO.** Unless 0xFF201D bit 7 is set, it calls 0x312BA, which:
  - finds where 0xFF24CF falls among five per-band thresholds (0xFFB2E7 + 5·band, or
    0xFFB2FF + 4·(band − 5); band = 0xFF23D9);
  - interpolates between entries of the per-band table at 0xFFB25C + 15·band (or 0xFFB2A4 +
    12·(band − 5)) through 0x315E8;
  - averages with the old value (`add.b`, `rotxr.b`) and stores the result in **0xFF242A**
    (0x31380);
  - does the same with the constant table at 0x313B2 into 0xFF976B, a meter-scale copy read
    by the meter switches at 0x30D32 and 0x30DF6 (CAT and menu side) [inferred: which
    commands use them was not traced].

  With 0xFF201D bit 7 set and r3l = 3 after `jsr 0x188A`, 0x314F4 loads 0xFF242A from a fixed table
  instead. That mode is not identified [unverified meaning; the code is verified]. Nothing on
  this path reads the METER selection 0xFFB35F. **So PO is computed on every pass, whatever
  meter is selected.** [verified]
- **It is the number stock sends for METER = PO.** In TX, 0x30B8E → 0x30C10 selects by
  0xFFB35F; value 0 goes to 0x30C4A, which returns 0xFF242A in r0l, and 0x30BB6 writes r0l to
  DA0. [verified] So the patched TFT gets the same number the stock TFT receives as an analogue
  level when METER = PO.
- **Range.** 0–255: the interpolation saturates at 0xFF (0x31604). The table values are
  alignment data in RAM, so the full-scale value differs from radio to radio. [verified code;
  per-radio values unverified]
- **Channel 1 is the forward detector** [inferred, strong]: 0x310C0 forms an SWR from 0xFF24CF
  and the scaled channel-0 value 0xFF2D80 as a ratio of their sum and difference.
- **Rate.** The same pass writes the D/A, which `display_options.md` §8.2 gives as every 10
  ticks. [inferred for 0xFF242A: it is on the same call path]
- **No frame builder reads it.** No instruction in 0x2C000–0x2FFFF references 0xFF242A or
  0xFF976B. 0xFF976B is copied to 0xFF8FF9 (0x30DF6), whose readers are at
  0x1CCA4–0x1D104, outside the frame builders. [verified by search]

## 3. Hook site, MAIN V02-07 [verified]

The VFO-A frequency copy in the common-block builder 0x2CBAA:

| address | bytes | stock instruction |
|---|---|---|
| 0x2CE78 | `7a 01 00 ff 23 9c` | `mov.l #0xFF239C,er1` (VFO-A frequency, BCD) |
| 0x2CE7E–0x2CE96 | | if 0xFF2016 bit 6 and not bit 5: `mov.l #0xFFB1F8,er1` (keypad buffer) |
| 0x2CE98–0x2CEB1 | `6c 18 01 73 6c a8` ×4 + `6c 18` | `mov.b @er1+,r0l; mov.b r0l,@er2+` for frame bytes 10–13, then the load for byte 14 |
| **0x2CEB2** | `01 73 6c a8` | `mov.b r0l,@er2+` (stores frame byte 14) |
| 0x2CEB6 | `6d 70` | `mov.w @er7+,r0` (pops r0) |
| 0x2CEB8 | `e8 0f` | `and.b #0xF,r0l` |
| 0x2CEBA | `a8 01` | `cmp.b #1,r0l` (sets C) |

- **Patch.** 0x2CEB2 becomes `5e 03 e2 80` (`jsr @0x3E280:24`). The routine at 0x3E280
  (66 bytes) does the replaced store, then returns at once unless 0xFF200B bit 7 (TX) is set.
  In TX it saves er1, reads 0xFF242A, shifts it right once (PO7, 7 bits), and rewrites
  `@(-1,er2)` (frame byte 14) low nibble and `@(-5,er2)` (frame byte 10) high nibble. The
  other nibbles keep their stock value.
- **Nothing branches into the replaced bytes.** The only branches into this range go to
  0x2CE98. No longword in the image equals 0x2CEB2, 0x2CEB4 or 0x2CEB6. [verified]
- **State on return.** er2 is advanced by one, as the stock store does. er1 and e0 are
  unchanged. r0 is changed only in TX, and the next instruction pops r0. C is changed only in
  TX (`shlr`), and `cmp.b` at 0x2CEBA overwrites it before any test. The other flags are set
  again by `mov.w` at 0x2CEB6. The `jsr` uses 4 bytes of stack inside 0x2CBAA, which already
  makes calls. [verified]
- **Receive is stock, byte for byte.** `tests/golden/test_po_in_tx.py` runs 0x2CE78–0x2CEB6
  in stock and in patched MAIN with the interpreter. With TX clear it gets the same RAM,
  registers and carry, for both frequency sources and for random frequency and PO bytes.
  [verified in emulation]
- **Every frame.** The hook is in the shared builder, so all 25 frames that carry the block get
  the field. The TFT copies them all into the one record (`tx_status_bit.md` §1).
- **Only the frame buffer changes.** RAM 0xFF239C and 0xFFB1F8 are not written. No code reads a
  frame buffer's frequency bytes by absolute address (no reference to 0xFF25F4/0xFF25F8 or the
  matching 0xFF2707 and shadow 0xFF28FB offsets). [verified by search]
- **Placement.** 0x3E280–0x3E2C1, inside WS8's PO-in-TX / TX MAX block 0x3E280–0x3E2FF. It
  does not overlap `scope-frame` (0x3E200–0x3E21F) or `tx-status-bit` (0x3E220–0x3E231), and
  builds with both. 0x3E2C2–0x3E2FF stays free. [verified: free flash per
  `../main/code_placement.md` §1]

## 4. The field and its validity (TFT contract) [design]

In TX, with this set:

```
PO7    = 0xFF242A >> 1                       (0..127)
fb14 bits 3-0 = PO7 bits 3-0
fb10 bits 7-5 = PO7 bits 6-4
fb10 bit 4    = 1                            (marker)
decode: PO7 = ((fb10 >> 5) & 7) << 4 | (fb14 & 0xF)
```

- **Valid** when frame byte 2 bit 1 (TX, `tx-status-bit`, #85) is set **and** frame byte 10
  bit 4 is set. Otherwise the TFT draws no PO needle (§7.8 N2 behaviour).
- Why a marker: with `tx-status-bit` but without this set, a TX frame holds the 1 GHz and 1 Hz
  digits there, which would read as a small PO. Stock fills frame byte 10 bits 7–4 with the
  1 GHz BCD digit, which is 0 on this radio (tuning stops below 1 GHz), or 0xA when the keypad
  path blanks it (0x2CE56). Both have bit 4 clear. [inferred: the 1 GHz digit's value is
  inferred from the radio's range; the 0xA blanking is verified]
- 7 bits instead of 8: one bit of resolution is given up for the marker. 128 steps cover a
  needle sweep of about 100 px. [design]
- **Scale.** PO7 × 2 is the level stock puts on the D/A for METER = PO. The TFT's ADC scale for
  that line is not known here, so the New-layout PO scale must be set on the bench: with
  METER = PO, both needles must agree. [unverified until the bench]
- **The TFT must mask these nibbles everywhere else.** In TX the New layout must not take the
  band (§7.9) or anything else from frame byte 10 bits 7–4 or frame byte 14 bits 3–0. The
  stock digit routine already ignores them.

## 5. Cost and rate [inferred]

- In TX, PO changes move bits in frame 0x20, so MAIN's shadow compare (0x2C676 → 0x2968E)
  resends frame 0x20 when PO7 changes: at most once per meter pass. 0xFF242A is already
  averaged (old + new) / 2, and the shift drops the lowest bit, which damps small changes.
- Frame 0x21 is not sent in TX, so its slot is free (`display_options.md` §8.3).
- **What the stock TFT does with a resend that changes no visible field is unverified.** If
  it redraws the main screen on every frame 0x20, a stock TFT might flicker in TX with this
  set. Bench step 5.4 checks it. If it does, a rate limit (only resend when PO7 moves by two
  or more, or after 100 ms) needs one RAM byte; the code space is there.
- Receive: no change at all (§3).

## 6. TX MAX POWER (feasibility only, not built)

`scope_layouts.md` §7.9 wants the effective maximum (menus 137–140, 0xFFB40A–0xFFB40D by
band, the clamp in 0x31460). The same nibbles could carry it **in receive** (7 bits hold 5–100
W), with the same marker, and PO in TX. The TFT tells them apart by the TX bit. The stock TFT
ignores the nibbles in receive as well (`status_block.md` §4.1, verified), but in receive the
1 Hz digit and the keypad blank pass through them, so the patch would have to rewrite them after
the copy in receive too. Code space: about 40 bytes in 0x3E2C2–0x3E2FF. It is feasible with
the same hook; it needs its own emulation test and a check that no future TFT feature wants
the 1 Hz digit. [inferred; backlog]

## 7. Open, for the bench

1. Frame 0x20 keeps flowing in TX (`tx-status-bit` step 5.4) [inferred].
2. A stock TFT shows no change in TX with this set (no flicker, no digit change) [unverified].
3. The PO scale on the TFT (§4) [unverified].
