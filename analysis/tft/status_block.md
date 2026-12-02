# MAIN's 81-byte common status block (frame 0x20 bytes 1–81): field map (WS8 N1)

Static analysis of the decoded stock MAIN V02-07 (H8SX, flat image, base 0) and the stock TFT
V02-00 (SH-2A big-endian, base 0x0C000000), with GNU objdump. Nothing was executed. Every
claim is tagged **verified**, **inferred** or **unverified**. "Frame byte n" counts from the
frame type byte (byte 0 = 0x20); the TFT keeps bytes 1–81 as a record, so **TFT block offset
k = frame byte k+1**. RAM names come from the CAT handlers (table 0x20462) and from MAIN's
SWAP-key value routine 0x2D614, cross-checked with the operating manual's display page
("About the Display"). Purpose: the data the New layout (`scope_layouts.md` §7) can draw
from without new MAIN work, and what it cannot. The TX flag is in `tx_status_bit.md` (PR #85).

Tag rule used here: **verified** = the MAIN source bit and the TFT drawing are both read from
code and agree with the manual (or a CAT handler reads/writes that exact bit for the documented
command); **inferred** = only one end, or the meaning is a reading of the code; **unverified**
= guess.

## 1. Builder layout [verified]

- 0x2CB9C clears 0xFF25EA (0x52 bytes, 0x2CB64), writes 0x20 and falls into 0x2CBAA.
  0x2CBAA calls 0x2D58C (sets 0xFF202B bit 0 in memory-type states) and 0x970E (copies the
  0x60-byte record of the active VFO, 0xFF20CA = VFO-A or 0xFF212A = VFO-B, to the working
  copy 0xFF206A; choice by 0xFFB313 bit 4 = split/TX-on-B, among others).
- er2 walks the frame with `inc.l #1,er2`, `@er2+` stores and two block moves (0x2C41A copies
  r0h bytes). Followed through every branch, the builder ends at frame byte 81 (0x2D586), so
  the block is exactly 81 bytes. The earlier linear walk stopped at 43 because it did not
  count the `mov.b r0l,@er2+` copies and the `add.l #0xc` / `add.l #4` skips.

| frame bytes | TFT offsets | content | builder |
|---|---|---|---|
| 1 | 0 | lower-screen page | 0x2CBBA–0x2CBE0 |
| 2 | 1 | flag byte A (C4FM sub-mode, alt display, clarifier) | 0x2CBE4–0x2CC70 |
| 3 | 2 | meter selector (hi) / DISPLAY COLOR (lo) | 0x2CC76–0x2CCB2 |
| 4 | 3 | meter peak hold (hi) / DIMMER TFT (lo) | 0x2CCB6–0x2CCD2 |
| 5 | 4 | VFO / memory state | 0x2CCD6–0x2CD42 |
| 6 | 5 | MULTI-knob function | 0x2CD46 (`jsr 0x14408`) |
| 7 | 6 | MULTI-knob value (0–100) | 0x2CD52 (`jsr 0x2DF08`) |
| 8 | 7 | sub-display mode (lo) + digit-display flags (hi) | 0x2CD5E–0x2CDDC |
| 9 | 8 | VFO-A mode (hi) / VFO-B mode (lo) | 0x2CDE2–0x2CE0A |
| 10–14 | 9–13 | main (VFO-A) frequency, 10 BCD digits | 0x2CE78–0x2CEB2 |
| 15–19 | 14–18 | sub field: clarifier `±dddd` ASCII, or a 10-digit BCD frequency | 0x2CEB6–0x2CF4C |
| 20–29 | 19–28 | 10-char text (C4FM station / call field) | 0x2CF50–0x2CF68 |
| 30–34 | 29–33 | 5 bytes from 0xFF9D2E (C4FM distance) | 0x2CF6C–0x2CF9A |
| 35 | 34 | flag byte B (WIRES-X/GM icons, emergency) | 0x2CF9E–0x2D00A |
| 36 | 35 | flag byte C (HI-SWR, tuner, ATT, preamp, VOX) | 0x2D010–0x2D0F8 |
| 37 | 36 | flag byte D (split/shift, tone, distance unit) | 0x2D0FE–0x2D1C6 |
| 38 | 37 | flag byte E (REC/PLAY, GPS, clock flags) | 0x2D1CC–0x2D264 |
| 39, 40 | 38, 39 | clock hours, minutes (BCD) from 0xFFB3E9/0xFFB3EA | 0x2D26A–0x2D27A |
| 41–43 | 40–42 | memory-channel text (3 chars) | 0x2D27E–0x2D2DE |
| 44–55 | 43–54 | 12-char text: memory tag (0xFF20BE) or `R:` + 10 chars (0xFF9B46) | 0x2D2E2–0x2D366 |
| 56–71 | 55–70 | 4 SWAP keys × 4 bytes {code\|bit 7, value1, value2, value3} | 0x2D36C–0x2D552 |
| 72–79 | 71–78 | 8 chars from 0xFFB1CF | 0x2D558–0x2D560 |
| 80–81 | 79–80 | 2 ASCII digits of 0xFFB15E | 0x2D564–0x2D586 |

## 2. Operator indicators, frame byte and bit

TFT coordinates are (x, y), w × h from the blitter 0x0C025A00(ctx, image, x, y, w, h, 0);
the image IDs are looked up through 0x0C037354, and their content was checked by decoding the
images (row-offset table + RLE: a byte with bit 7 set = run of (b & 0x7F) copies of the next
RGB565 word, otherwise b literal words; 0xF81F = transparent) [verified decoder; images read
by eye].

### 2.1 Icon cluster, left half of the y 59–86 band (TFT 0x0C009B50) [verified unless tagged]

| frame byte | bits | meaning | MAIN source (builder) | TFT reader → drawn | tag |
|---|---|---|---|---|---|
| 36 | 6–5 | 1 = TUNER, 2 = ATAS, 0 = none | TUNER: 0xFF2016 bit 0 (tuner on) or 0xFF2021 bit 7 (tuning), unless 0xFF2023 bit 6; blinks via 0xFF2021 bit 2 + blink phase. ATAS: 0xFF204E bit 6, blinking while 0xFF204E bit 5 (0x2D028–0x2D080). CAT AC answers 0/1/2 from 0xFF2016 b0 / 0xFF2021 b7 (0x209DC–0x209F2) | 0x0C009BA4 `>>5 &3`: image 86 TUNER / 77 ATAS at (0,62) 39×10 | TUNER verified; ATAS bits inferred (no CAT command) |
| 36 | 4 | ATT on | 0xFF206D bit 0 (per-VFO record), gated by `jsr 0xECE4` = 0 (0x2D084–0x2D094). CAT RA sets/clears this bit (`bset` 0x23816, `bclr` 0x23824) | 0x0C009C70 `bld #4`: image 78 ATT at (41,62) 19×10 | verified |
| 36 | 3–2 | 1 = AMP1, 2 = AMP2, 3 = IPO, 0 = none | 0xFF206F bits 1–0: b1 = 0 → IPO; 10 → AMP1, shown as IPO below 1.8 MHz (0xFF23CC < 1 800 000); 11 → AMP2; none if `jsr 0x281DA` ≠ 0 (0x2D098–0x2D0D8). CAT PA writes the same bits with the same 1.8 MHz test (0x22F56) | 0x0C009CB0 `>>2 &3`: image 75 AMP1 / 76 AMP2 / 83 IPO at (0,74) 26×10 | verified |
| 36 | 1–0 | 1 = VOX, 2 = D.VOX | 0xFFB314 bit 7 (VOX on; CAT VX tests it, 0x243D0); 0xFFB3ED bit 6 turns it into D.VOX (0x2D0DC–0x2D0F8) | 0x0C009D7E `&3`: image 72 VOX / 81 D.VOX at (31,74) 28×10 | VOX verified; D.VOX source inferred |
| 37 | 2–0 | 1 = SPLIT, 2 = DUP, 3 = [−], 4 = [+] | SPLIT: 0xFFB313 bit 4 (CAT FT sets/clears it, 0x21AB0). Shift: 0xFF2024 bits 2/1 with bit 0 = minus; DUP: 0xFF206C bit 6 (0x2D16A–0x2D1C6) | 0x0C009E0A `&7`: image 85 SPLIT / 51 DUP / 73 [−] / 74 [+] at (64,62) 28×10 | SPLIT verified; shift/DUP sources inferred |
| 37 | 4–3 | 1 = ENC, 2 = DEC, 3 = DCS | tone field 0xFF206D bits 5–3 (0x2D11A–0x2D166) | 0x0C009F12 `>>3 &3`: image 82 ENC / 80 DEC / 79 DCS at (64,74) 28×10 | inferred (value-to-mode mapping not checked against CAT CT) |
| 38 | 7 | REC | 0xFF203A bit 7, or bit 6 with blink phase | 0x0C009FF4: image 821 REC at (88,74) 21×10 | inferred source, verified drawing |
| 38 | 6 | PLAY (if not REC) | 0xFF2028 bit 6 or 5, or 0xFF203B bit 5 | 0x0C00A03A: image 822 PLAY at (88,74) | inferred source, verified drawing |

### 2.2 Header (all screens, TFT 0x0C009562, 320 × 59 at (0,0))

| frame byte | bits | meaning | MAIN source | TFT → drawn | tag |
|---|---|---|---|---|---|
| 3 | 3–0 | menu 006 DISPLAY COLOR, 0–6 | 0xFFB3CD bits 7–4 | 0x0C0095B2: header gradient image 12, 13, 14, 15, 16, 17, 11 (blue, grey, green, orange, purple, red, sky blue) at (0,0) 320×59 | inferred (order matches the manual's list) |
| 4 | 3–0 | menu 008 DIMMER TFT, 0–15 | 0xFFB3CC bits 3–0 | 0x0C009568 → 0x0C018EDA: backlight = min(40 + 4·n, 100) | inferred |
| 4 | 5–4 | menu 009 BAR MTR PEAK HOLD (probably) | 0xFFB3CD bits 1–0 | meter 0x0C014EBE `>>4` | inferred |
| 5 | all | VFO/memory state | 0x2CCD6: 10 if 0xFF2014 b6; 7/6/5/4/3 for 0xFFB310 bits 1–5; memory (0xFFB310 b6): 9 if channel 0xFFB471 ≥ 0x82, 8 if ≥ 0x75, else 2; otherwise 1 | 0x0C009892 table: 1 VFO-A, 2 MEM, 3 MT, 4 HOME, 5 PMS, 6 QMB, 7 MT, 8 5MHz, 9 EMG, 10 MCK; image (41×15) at (0,0) | verified TFT; RAM-bit names inferred |
| 9 | 7–4 | VFO-A mode: 0 LSB, 1 USB, 2 CW-U, 3 CW-L, 4 AM, 5 FM, 6 RTTY-L, 7 RTTY-U, 8 DATA-L, 9 DATA-U, 10 DATA-FM, 11 C4FM | 0xFF20CA bits 3–0 (VFO-A record byte 0) | 0x0C009956 table: mode label (39×13) at (0,18) | verified (TFT labels; the same nibble indexes MAIN's per-mode tables, e.g. 0xF0B2) |
| 9 | 3–0 | VFO-B mode (same coding) | 0xFF212A bits 3–0, or 0xFF20D3 >> 4 in memory states | 0x0C00A126 table: label (35×12) at (110,72) | verified |
| 10–14 | BCD | VFO-A frequency, 10 digits | 0xFF239C, or the keypad buffer 0xFFB1F8 (nibble 0xA = blank) when 0xFF2016 b6 | 0x0C0136AC: 32×31 digits at x 45, 79, 113, dot at 146, 157, 191, 225, y 18; 22×21 digits at (259,28), (282,28) | verified drawing; sources inferred |
| 2 | 7–5 | C4FM sub-mode icon | 0xFF2050 b7 gate; 0xFFB33C b7, 0xFF2066 b4, tests 0x3B608 / 0x3B626 | 0x0C009646: 1 → 856 "DN", 2 → 852 "VW" (cyan), 5 → 854 "DN", 6 → 855 "VW", 7 → 853 "AN" (red), 27×7 at (260,18) | verified TFT; meaning of cyan vs red inferred |
| 2 | 4 | replace the VFO-A digits with 8 chars (frame 72–79) and 2 digits (frame 80–81) | 0xFF2065 b3 | 0x0C009B2E: 0x0C013B86 instead of 0x0C0136AC; text at (278,34) | inferred; purpose unknown |
| 36 | 7 | HI-SWR | 0xFF200D b4 or 0xFF204E b3 | 0x0C009AE0: image 6 HI-SWR at (0,33) 39×10 | verified |
| 38 | 3 | GPS signal capturing | 0xFF2042 b6 | 0x0C009A98: image 5 (satellite) at (302,10) 18×18 | inferred source, verified drawing |
| 39–40, 38 b2–0 | | clock hh:mm and its flags | 0xFFB3E9/0xFFB3EA; 0xFFB3E8 b0, 0xFFB395 b6, ¬0xFFB395 b7 | 0x0C014192: 7×7 digits along y = 1, x 270–312 | inferred |
| 41–43 | ASCII | memory channel (`001`, `1L`, …) | 0xFFB471 via 0x2E696 / 0x9032 / PMS `nL`/`nU` | 0x0C009A26: text at x 41, y 0 | inferred |
| 44–55 | ASCII | memory tag, or `R:` + ID in C4FM | 0xFF20BE (12) / 0xFF9B46 (10) | 0x0C009A58: text at x 102, y 0 | inferred |
| 6, 7 | | MULTI-knob function and level | 0x14408 (0xFFB333) and 0x2DF08 | 0x0C013C04: label (39×12) at (0,45), bar image 52 (255×4) at (45,53), fill to x ≤ 174 | inferred |
| 35 | 7–4 | WIRES-X/GM icons (replace the state/mode labels) | 0xFFA7F4 state, 0xFFB463 b7, 0xFF2060 b3 | 0x0C00972C: 864 (39×32 at 0,0), 863 "X", 861 "P", 862 "(R)" at (45,5) | inferred; meanings unverified |

### 2.3 Sub display, right half of the y 59–86 band (TFT 0x0C00A082) [verified unless tagged]

Frame byte 8 bits 3–0 select what is drawn; MAIN computes it at 0x2CD5E: 3 if 0xFF202A b0
and not 0xFF205A b7 (C4FM); else 0 if 0xFFB313 b4 (split); else 2 if 0xFF202B b0 (memory
states); else 1.

| value | drawn | tag |
|---|---|---|
| 0 | "VFO-B" (87) at (110,62), VFO-B mode at (110,72), VFO-B frequency (frame 15–19 BCD from 0xFF23A2) via 0x0C0147AA: 19×21 digits at x 147–253, y 63; 15×17 at (273,67), (289,67) | verified |
| 1 | "CLAR" (93) at (110,62) 57×13; "RX TX" / "RX" / "TX" (113/114/121) at (110,75) 57×10; offset `±dddd` (frame 15–19 ASCII) via 0x0C014CA6 on the same digit grid | verified |
| 2 | frequency only (frame 15–19 from 0xFF23A8) | inferred (meaning of 0xFF23A8) |
| 3 | box 823 (202×22) at (118,62), 10-char text (frame 20–29) at (127,66); then EMERGENCY (869) at (254,66) if frame 35 b7 and b3, else distance (frame 30–34) at (254,72) + km/mile (857/858, frame 37 b7) at (295,72) when frame 37 b6 | inferred (C4FM station info) |

Clarifier bits, frame byte 2: **bit 3 = RX clarifier (RIT), bit 2 = TX clarifier (XIT)**.
MAIN copies 0xFF206B b4 and b3 (0x2CC58–0x2CC70); CAT RT toggles 0xFF206B b4 (0x23B70) and
XT toggles b3 (0x24434); the TFT shows "RX TX" for both, "RX" for bit 3 only, "TX" for bit 2
only (0x0C00A25E–0x0C00A33E) [verified].

### 2.4 SWAP keys F1–F4, frame bytes 56–71 [verified mechanism; function list verified from images]

- MAIN picks four function codes per mode group from 0xFFB374 + 4·g (g = SSB, CW, RTTY, DATA,
  AM, FM, C4FM, chosen by the mode nibble at 0x2D378); `1234` replaces them if 0xFF201E b7.
  For each key 0x2D5DC sets bit 7 if 0x9D00 says the function is unavailable (ATT/IPO when
  0xFF2072 & 7 ≥ 2, VOX by mode) and 0x2D614 writes up to three value bytes.
- The TFT copies them to 0x0C314664 (0x0C0184A8) and 0x0C00AA28 draws key i at
  (3 + 81·i, 209), 71×28, label image from the 12-byte table at 0x0C37E7E0 (code → normal
  image, alternate image, value kind 0/1/2), plus overlay 395 when bit 7 is set.
- Codes (from the label images): 0 METER, 1 RF PWR, 2 MIC GAIN, 3 SWEEP, 4 BACK, 5 FWD,
  6 ATT, 7 IPO, 8 NAR/WIDE, 9 NB, 10 AGC, 11 5/10Hz, 12 SHIFT, 13 WIDTH, 14 NOTCH, 15 CONT,
  16 DNR, 17 DNF, 18 MIC-EQ, 19 PROC, 20 MOX, 21 VOX, 22 BK-IN, 23 MONI, 24 MEM, 25 DEC/DEL,
  26–29 CH1–CH4, 30 DT GAIN, 31 CH DIAL, 32 SPEED, 33 APF, 34 PITCH, 35 KEYER, 36 ZIN,
  37 SPOT, 38 SCAN, 39 SQL, 40 RPT, 41 REV, 42 SQL OFF, 43 MUTE, 44 TONE/DCS, 45 GM, 46 AMS,
  47 HOME, 48 DIGITAL, 49 MY CALL, 50 LAT/LON, 51 TIME/DATE, 52 CW TEXT, 53 MCH, 54 GRP,
  55 T.CALL, 56 CH5, 57 TONE, 58 DCS, 59 WIRES-X.

**This is the only place in the common block where NB, DNR, DNF, NAR, CONTOUR, APF, AGC and
MOX appear**, and only if the operator has put that function on one of the four keys for the
current mode. Value byte 1 is on/off (via 0x2D798), as written by 0x2D614:

| code | value bytes written | RAM | tag |
|---|---|---|---|
| 6 ATT | on/off | 0xFF206D b0 (= CAT RA) | verified |
| 7 IPO | 0xFF206F & 3, forced 0 below 1.8 MHz | = CAT PA | verified |
| 8 NAR/WIDE | on/off + width (0x5C72) | per-mode bit of 0xFF206E (b7 LSB, b6 USB, b5 CW, b1 AM, b4 FM/DATA-FM, b3 RTTY, b2 DATA, b0 C4FM); CAT SH reads the same bits | inferred |
| 9 NB | on/off | 0xFF206C b1 (CAT NB reads it) | verified |
| 10 AGC | value1 = auto flag, value2 = speed | per-mode byte bits 6–4 (0xFF2075 SSB, 0xFF207F CW, 0xFF2089 RTTY, 0xFF2093 DATA; AM/FM fixed) via 0xF0B2 | inferred (coding vs CAT GT not checked) |
| 14 NOTCH | on/off + freq·10 | bit 7 of the per-mode records 0xFF2074 (SSB), 0xFF207E (CW), 0xFF209C (AM), 0xFF2088 (RTTY), 0xFF2092 (DATA) | inferred |
| 15 CONT | on/off + freq·10 | bit 6 of the same records (+0xFF20A6 FM) | inferred |
| 16 DNR | on/off + level | 0xFF2070 b4, level bits 3–0 (CAT NR toggles b4, CAT RL reads 0xFF2070) | verified |
| 17 DNF | on/off | bit 7 of 0xFF2075/0xFF207F/0xFF209D/0xFF2089/0xFF2093 | inferred (CAT BC goes through a helper, not followed) |
| 20 MOX | on/off | 0xFF2012 b6 | inferred |
| 21 VOX | on/off | 0xFFB314 b7 (= CAT VX) | verified |
| 22 BK-IN | on/off | bit 1 of 0xFF2074/0xFF207E/0xFF209C/0xFF20A6 (CAT BI tests 0xFF207E b1) | verified for CW |
| 33 APF | on/off + offset | 0xFF207E b5 (CAT CO tests it), offset 0xFFB352 | verified |

### 2.5 Not in the common block [verified within the builder]

- **LOCK** (CAT LK: 0xFFB312 b5): no instruction in the frame builders 0x2C000–0x2FFFF
  references 0xFFB312.
- **TX / MOX state**: no bit in stock (frame byte 2 bits 1–0 are never set by MAIN, and the
  TFT reads only bit 0, as a meter label). `patches/tx-status-bit/` (PR #85) adds TX as bit 1.
- **NB, DNR, DNF, NAR, CONTOUR, APF, AGC** as dedicated indicators: none; only the SWAP keys
  (§2.4) and the MULTI-knob label while the function is being adjusted (frame bytes 6–7).
- **Filter width** in Hz: only as SWAP value bytes (WIDTH / NAR) [inferred].

### 2.6 Other fields

- Frame byte 1 (lower-screen page): 0 normal (0x0C008A04 draws the icon band, the sub display,
  the SWAP keys and the meter/scope); 1, 2, 3 replace keys and scope with other pages
  (0x0C00ADC0, 0x0C00B0A8, 0x0C00AF50). Sources: 0xFFB315 b6, b5, 0xFF201E b6 [inferred: the
  manual's menu list / memory list / function menu pages; unverified which is which].
- Frame byte 3 bits 7–4: TX meter selection (0 PO … 5 VDD, from 0xFFB35F = CAT MS), forced to
  2 (SWR) while 0xFF204E b5 (ATAS tuning) or 0xFF2021 b7 (tuner tuning) [verified].
- Frame byte 8 bits 7–4: digit-display flags. MAIN starts with 0xF and clears b7 (blink) or
  b6 / b4 (+ low nibble) during keypad entry (0xFF2016 b6/b5). TFT: 0x0C0136AC tests b6/b7,
  0x0C0147AA tests b4/b5 [inferred].
- 0xFF200B bit 0 appears in many blink conditions; it is probably a blink phase [inferred].

## 3. Stock main-screen geometry vs the "new layout" research [verified coordinates]

Screen 320 × 240 (0x0C009562 clears (0,0)–(320,240) with 0x0C03740C).

| stock element | position, size |
|---|---|
| header background | (0,0) 320×59 |
| VFO/memory state label / WIRES-X icon | (0,0) 41×15 / 39×32 |
| memory channel / tag text | x 41 / x 102, y 0 |
| clock | 7×7 digits, x 270–312, y 1 |
| GPS icon | (302,10) 18×18 |
| VFO-A mode label | (0,18) 39×13 |
| C4FM sub-mode | (260,18) 27×7 |
| VFO-A frequency | 32×31 digits x 45–257, y 18–48; small digits to x 304, y 28–48 |
| HI-SWR | (0,33) 39×10 |
| MULTI-knob label and bar | (0,45) 39×12; bar (45,53) 255×4 |
| icon cluster | cleared (0,59)–(109,86); rows y 62 and 74 |
| sub display (VFO-B / CLAR / C4FM) | cleared (110,59)–(319,86); VFO-B digits x 147–304, y 63–84 |
| meter frame (scope screen) | image 124 at (0,87) 320×115; meter (3,90) 314×38; labels (7,94), (7,110) 36×14 |
| scope backdrop | (2,137) 316×61 |
| strip cleared | y 201–205 |
| SWAP-key strip | image 180 at (0,206) 320×34; keys (3 + 81·i, 209) 71×28 |

New layout check:

- **Arc meter ~128×56 at top-left**: collides with the state label (0,0), channel text
  (41,0), mode label (0,18), HI-SWR (0,33), the MULTI label/bar (0,45)/(45,53) and the first
  two big VFO-A digits (x 45–110, y 18–48). All of these must move (they are TFT-side
  draws, so a TFT patch can move them).
- **VFO-A x 172–318, y 4–28**: collides with the clock (x 270–319, y 1–8), the GPS icon
  (302,10), the C4FM sub-mode (260,18) and the memory tag text starting at x 102, y 0.
  Digits must be ~24 px tall instead of 31.
- **VFO-B grey 16 px below** (y ~32–48 / 44–60): free in stock only after the VFO-A digits move;
  stock VFO-B sits at y 63–84, inside the new tile band.
- **4 tiles 78×22 at y 59–80**: fits the stock band that MAIN's icon/sub-display data
  already feed (y 59–86); 4 × 78 = 312 px fits 320. The tiles replace the TUNER/ATT/IPO/VOX/
  SPLIT/tone/REC icons and the VFO-B/CLAR panel, so those must be redistributed.
- **Status line y 82–93**: overlaps the bottom of the stock band (to y 86) and the stock
  meter frame (starts y 87). Fine if the stock meter is not drawn.
- **Scope 316×110 at (2,94)** (y 94–203): replaces the meter (90–127) and scope (137–197).
  It ends 3 px above the SWAP strip (206), but the stock routine 0x0C00AC28 clears
  y 201–205, so that clear must go or the frame must end at y 200. 40 + 66 rows + borders
  fit in 110.
- **SWAP keys** at y 206/209: unchanged.

## 4. Open questions

1. Which of 0xFFB315 b6/b5 and 0xFF201E b6 is the menu list, the memory list and the
   function menu (frame byte 1).
2. What frame byte 2 bit 4 (0xFF2065 b3) shows, with frame bytes 72–81.
3. Tone-mode value coding (frame 37 bits 4–3) vs CAT CT; AGC coding vs CAT GT.
4. Meanings of the WIRES-X/GM icons 861–864 and frame 35 bit 4.
5. Whether 0xFF200B bit 0 is the blink phase.
6. A bench check of the icon positions against a photo of the stock screen.
