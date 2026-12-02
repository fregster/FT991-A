# APF mode routing of DSP parameter +0x0DE (WS11 D11.4, answers #77)

Static analysis of MAIN V02-07 (decoded 512 KiB image, SHA-256 `65ac45c0…0a879a`, the
same image as `analysis/main/dsp_link.md`). Nothing was executed. Every firmware claim is
tagged **verified** (read directly from instructions or data), **inferred** or
**unverified**.

## Purpose

Issue #77 asks which MAIN code drives DSP parameter `+0x0DE` (stage 0x1180692C), in which
modes and with which types. WS11 needs the answer before planning a three-section CW APF
(D11.5). The DSP side is in `lab/reports/d5.5-apf.md` §2 and `analysis/dsp/NOTES.md`
§10.2 row 7 and §13.3: bits 0–11 = f/10 Hz, bits 12–15 = type; type 0 with f ≠ 0 is a
Q 30 resonator, types 1–3 a heterodyne band-pass with +5/+4/+3 dB output gain.

**Headline:** stock MAIN never sends type 0 with f ≠ 0. The stock APF is **types 1–3**,
selected by menu 111 APF WIDTH (NARROW → 1, MEDIUM → 2, WIDE → 3), sent only in CW and
CW-R with APF on. Outside that, MAIN sends 0 (type 0, f = 0: stage off). The Q 30
resonator (type 0, f ≠ 0) is not reached by any static MAIN sender. [verified, §2]

## Method

- Disassembly with GNU binutils 2.43.1 `h8300-elf-objdump` (H8SX, binary input, base 0)
  of the decoded MAIN image; a small range filter over the listing. Byte reads of the
  menu name records (0x1A540), the seven menu switch tables (`analysis/main/menu.md` §1)
  and the ROM default image (0x73A6 = RAM 0xFFB310).
- Starting points: the enqueue routine 0x5786 and the ID table in
  `analysis/main/dsp_link.md` §4; the mode-code helpers around 0x9966–0x9A7C; the CAT
  handlers `CO`, `KP` and `MD` (`analysis/main/cat_dispatch.md` handler table).
- All 60 `jsr @0x5786` sites were checked for the ID they load. Only 0x5EB8 loads 0x69;
  the two sites with a non-immediate ID (0x64F4, 0x6946) load 0x41/0x59 and 0x47.
  Calls through computed pointers are not excluded.

## 1. Findings

| # | claim | evidence | tag |
|---|---|---|---|
| F1 | The only sender of ID 0x69 (DSP field 0x118320DE, `+0x0DE`) is the routine at 0x5E54; its enqueue is 0x5EBA | `mov.b #0x69,r0l` at 0x5EB8 is the only immediate 0x69 before a `jsr @0x5786`; non-immediate sites load other IDs | verified (static calls) |
| F2 | 0x5E54 is called once, from the apply routine, between the DNR sender 0x5E1C and 0x6922 | `jsr @0x5e54` at 0x27C30, the only static reference | verified |
| F3 | Value 0 is sent unless the RX mode code is 2 or 3 **and** bit 5 of 0xFF207E is set | 0x5E58 `jsr 0x9982; bne 0x5E9E` with r1 = 0; 0x5E5E `btst #5,@0xFF207E; beq 0x5E9E` | verified |
| F4 | 0x9982 tests the cached mode code 0xFF23D4 for 2 or 3 | 0x9982 `mov.b @0xFF23D4,r6l`, 0x998E `cmp.b #2`, 0x9992 `cmp.b #3` | verified |
| F5 | 0xFF23D4 is the low nibble of the working mode byte 0xFF206A, refreshed by the apply routine only when not transmitting | 0x27B30 `jsr 0x281A4` → 0x27B34 `mov.b r0l,@0xFF23D4`, inside the block skipped when bit 6 of 0xFF200B is set (0x27AFE); 0x281C8 `and.b #0xF` | verified code; bit 6 of 0xFF200B = TX is inferred (as in `dsp_link.md` §3) |
| F6 | Mode codes 2 and 3 are CW and CW-R | CAT `MD` read table at 0x22524 maps code 0..11 to `1 2 3 7 5 4 6 9 8 C A E` (CW = `3`, CW-R = `7` in the CAT manual's MD coding) | verified (table); CAT letter meanings from the CAT manual |
| F7 | Bit 5 of 0xFF207E is APF on/off, per VFO (byte +0x14 of the working record 0xFF206A–0xFF20C9) | CAT `CO0 2 000n` sets/clears it (0x21066–0x21090) and reads it back (0x21104); `CO` P2 = 2 is APF ON/OFF in the CAT manual | verified code; name from the CAT manual |
| F8 | CAT `CO` APF on/off is refused outside CW/CW-R | 0x2104E `jsr 0x9982; bne → ?;` before the P2 = 2 case | verified |
| F9 | A front-panel handler toggles bit 5 of 0xFF207E only in CW/CW-R; if the MULTI function is not 0x21 it first selects function 0x21 | 0x10332 `jsr 0x9982; bne` skip; 0x10338 `jsr 0x14408; cmp.b #0x21`; 0x10348 `bnot #5,@0xFF207E` | code verified; that this is the APF key handler is inferred (entry point not traced) |
| F10 | f/10 = `0xFF24D6 + 30 + (int8) 0xFFB352`, computed in a byte, stored in bits 0–7 (bits 8–11 are 0) | 0x5E68 `mov.w #0,r1`; 0x5E6C `mov.b @0xFF24D6,r1l`; 0x5E72 `add.b #0x1E,r1l`; 0x5E74–0x5E7A add 0xFFB352 | verified |
| F11 | 0xFFB328 is the CW pitch index 0..75 (300 + 10·n Hz); 0xFF24D6 is its working copy | CAT `KP` set at 0x21FFC `cmp.w #0x4C` (accepts 0..75) → 0x22004 `mov.b r3l,@0xFFB328`; KP read returns 0xFF24D6; 0x322DC–0x322EC copies 0xFFB328 → 0xFF24D6 when it differs; ROM default 40 (700 Hz) at 0x73BE | verified code; Hz mapping from the CAT manual `KP` (00–75 = 300–1050 Hz) |
| F12 | 0xFFB352 is the APF centre offset, a signed byte −25..+25 (10 Hz steps), global (not per VFO), ROM default 0 | CAT `CO0 3 nnnn` accepts 0..50 (0x210B8 `cmp.w #0x33`) and stores nnnn − 25 (0x210C2 `subx #0x19`); read adds 25 (0x21166); MULTI function 0x21 (0x14A44) steps it via 0x14BF2, clamped to 0xE7..0x19 (−25..+25); default byte 0 at ROM 0x73E8 | verified |
| F13 | Type field = menu 111 APF WIDTH: bits 2–3 of 0xFFB447 = 0 NARROW, 1 MEDIUM, 2 WIDE; MAIN sends type 1, 2, 3 respectively | 0x5E7C–0x5E9C: e0 = 0x3000 if bit 3, else 0x2000 if bit 2, else 0x1000; `or.w e0,r1`. Menu 111 cases: increment 0x17362 → 0x171C0 (mask 0x0C, step 4, max 8), EX set 0x1DC60 → 0x1D83A (value < 3, `shll.b #2`), formatter 0x1A1E6 (`shlr.b #2; and #3`, strings at 0x1C7E8 `NARROW`/`MEDIUM`/`WIDE`), default 0x19428 (`or.b #4` = MEDIUM) | verified |
| F14 | Menus 062 DATA MODE and 063 PSK TONE share byte 0xFFB447 but not the bits the sender reads | 062: bit 6 (0x17116 `bset #6`, 0x191FA `bclr #6`); 063: bits 0–1 (0x17120 → 0x17014, mask 0x03) | verified |
| F15 | The sender sends only on change (word shadow 0xFF2D76) unless bit 4 of 0xFF2027 forces it | 0x5E9E `btst #4,@0xFF2027`; 0x5EA8 compare with 0xFF2D76; 0x5EB2 update | verified; who sets bit 4 of 0xFF2027 not traced |
| F16 | The sender does not test TX itself; in TX the cached mode code 0xFF23D4 keeps its RX value | no 0xFF200B test in 0x5E54–0x5EBE; F5 | verified code; DSP behaviour of the stage during TX unverified |
| F17 | 0x5EC0 (`mov.w #0,r1; bra 0x5E9E`, i.e. "send 0") has no static caller | no branch or call to 0x5EC0 in the listing | verified (static); computed call not excluded |

Excerpt, sender core (0x5E68–0x5E9C):

```
5e6c  mov.b  @0xff24d6,r1l      ; pitch index (0..75)
5e72  add.b  #0x1e,r1l          ; +30  -> pitch/10 Hz
5e74  mov.b  @0xffb352,r0l      ; APF offset (-25..+25)
5e7a  add.b  r0l,r1l
5e7c  mov.w  #0x3000,e0         ; WIDE; then 0x2000 MEDIUM, 0x1000 NARROW
5e9c  or.w   e0,r1
```

## 2. Answers to the questions in #77

1. **Writer and sources.** The sole static sender of ID 0x69 (`+0x0DE`) is 0x5E54
   (enqueue at 0x5EBA), called from the apply routine at 0x27C30. Its inputs are: the RX
   mode code 0xFF23D4 (CW/CW-R test), APF on/off bit 5 of 0xFF207E (per VFO; CAT `CO0 2`
   and a front-panel handler), the CW pitch working copy 0xFF24D6 (from 0xFFB328, CAT
   `KP` and MULTI function 0x22), the APF offset 0xFFB352 (CAT `CO0 3` and MULTI function
   0x21) and menu 111 APF WIDTH (bits 2–3 of 0xFFB447). [verified; the front-panel key
   identity is inferred, F9]
2. **Types and modes.** MAIN sends **type 1/2/3 (NARROW/MEDIUM/WIDE)** with f ≠ 0 only
   when the RX mode is CW or CW-R and APF is on. In every other case it sends the whole
   word 0 (type 0, f = 0). **Type 0 with f ≠ 0 is never sent**, so it is not sent in
   SSB, DATA, RTTY, AM or FM either; types 1–3 are also never sent outside CW/CW-R.
   [verified for static code paths]
3. **f.** f = CW pitch + APF offset: f/10 = pitch_index + 30 + offset, i.e.
   f = (300 + 10·pitch_index) + 10·offset Hz with pitch_index 0..75 and offset −25..+25.
   Step 10 Hz; range 50–1300 Hz (f/10 = 5..130, never wraps the byte, bits 8–11 always
   0). At the defaults (pitch 700 Hz, offset 0) f = 700 Hz. [verified arithmetic and
   clamps; Hz scaling of the pitch index from the CAT manual]
4. **Types 1–3 elsewhere.** Types 1–3 are the stock APF itself, chosen by menu 111 APF
   WIDTH. Menus 062 and 063 live in the same byte but their bits are not read by the
   sender; no other menu value or mode selects a type. [verified]
5. **Bonus, audio-rate notch 0x1180CA8C** (partial). Its field `+0x082` is ID 0x3B
   (0x1183200C + 2·0x3B = 0x11832082), sole immediate sender at 0x688A (routine 0x6876,
   value from 0x6892). MAIN forces the value to 0 when the live mode code is FM (5),
   DATA-FM (10) or C4FM (11) (0x9A5C), or when 0xF404 (a per-mode table switch) returns
   zero; otherwise it sends 0xF474's result with bit 12 = menu 114 IF NOTCH WIDTH (bit 4
   of 0xFFB3C9; menu 114 increment case 0x173A4). [MAIN-side gate verified; the meaning
   of 0xF404/0xF474 and how it squares with the DSP's "mode 5/6" gate are **open**; the
   `analysis/dsp/NOTES.md` §10.2 "AM/FM only" reading looks inconsistent with MAIN
   zeroing it in FM, so that row needs a WS2 re-check (unverified)]

## 3. What D11.5 (three-section APF) may rely on

Verified only:

- In stock operation the APF reaches the DSP as `+0x0DE` = `(w + 1) << 12 | f/10`, with
  w = menu 111 (0 NARROW, 1 MEDIUM, 2 WIDE) and f/10 in 5..130 (50–1300 Hz, 10 Hz steps).
- That word is non-zero only in CW/CW-R with APF on; it is exactly 0 otherwise.
- MAIN never sends type 0 with f ≠ 0, so the stock Q 30 resonator path (designer
  0x11806570) is never selected by stock MAIN.
- Consequence: a DSP-only replacement that keys on **types 1–3** in stage 0x1180692C
  (using f and the width code) would be driven by the stock MAIN with no MAIN patch. A
  replacement of the **type-0** path would never run unless MAIN is also patched to send
  type 0 (sender 0x5E54 is the one place to change). This choice is for the D11.5 plan.

Open (not settled here):

- What the DSP does with `+0x0DE` during CW transmit (F16), and whether the stage runs
  then at all.
- The decoding of the stock heterodyne FIRs for types 1–3 (FIR 0x11814970; WS2/WS5),
  i.e. the actual stock NARROW/MEDIUM/WIDE responses that a replacement should match or
  beat.
- Who sets the force-resend bit 4 of 0xFF2027 (F15) and the front-panel APF key entry
  point (F9).
- Calls through computed pointers into 0x5E54/0x5EC0 (F1, F17).

## 4. Corrections suggested for `analysis/main/dsp_link.md` (WS3 owns it; not edited here)

- §4 row 0x69: settings source should read "0xFF24D6 (CW pitch working copy of 0xFFB328),
  0xFFB352 (APF offset, −25..+25), bit 5 of 0xFF207E (APF on), bits 2–3 of 0xFFB447 (menu
  111 APF WIDTH), mode code 0xFF23D4 = CW/CW-R"; drop "menu 062/063/111 share this byte"
  as a source (062 is bit 6 and 063 bits 0–1, not read); name "APF: f/10 Hz in bits 0–11,
  type 1/2/3 = NARROW/MEDIUM/WIDE, 0 = off" [verified] instead of "FIR/IF filter
  function".
- §4 table: ID 0x41 is missing. Sender 0x64BC sends ID 0x41 in RX and 0x59 in TX
  (0x64AE/0x64BA) with value 0xFF2382 / 10; 0x64F4 likewise (0x64C2/0x64CE). The 0x59
  row should mention the shared sender.
- §4 row 0x3B: add "IF notch (`+0x082`): value 0 in FM/DATA-FM/C4FM, bit 12 = menu 114
  IF NOTCH WIDTH (bit 4 of 0xFFB3C9)" [verified MAIN side].
- For WS2 (`analysis/dsp/NOTES.md` §10.2 row 7 and §13.3): "type 0 = APF candidate"
  should become "types 1–3 = stock APF (NARROW/MEDIUM/WIDE); type 0 with f ≠ 0 is not
  sent by stock MAIN". Row 3 (notch "modes 5/6, AM/FM") needs a re-check against the
  MAIN gate above.
