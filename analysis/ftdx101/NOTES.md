# FTDX101 firmware set (2025-11 bundle): static analysis for FT-991A porting

Static analysis only. Nothing from the firmware was executed, nothing was flashed, and no input
file was modified. Every claim is tagged **[verified]** (checked directly in bytes or code),
**[inferred]** (strong reasoning, not fully traced) or **[unverified]** (plausible, not checked).
Decoded images and full disassembly are in `out/` (git-ignored). The scripts in `scripts/` read the
untrusted inputs as data only; run them with `python3 -I`.

Inputs (SHA-256 pinned in `src/ft991a/known_files.py`):

| file | tag | version | date | what it is |
|---|---|---|---|---|
| `FTDX101_MAIN_V0128.SFL` | `MC` | V01-28 | 2024-12-24 | MAIN CPU, Renesas H8SX, S-records |
| `FTDX101_IFDSP_V0120.SFL` | `MD` | V01-20 | 2023-03-14 | IF DSP, TI C674x; **body byte-identical to FTDX10 IFDSP V01-20**; runs on two DSPs (MAIN and SUB receiver) |
| `FTDX101_AFDSP_V0100.SFL` | `AD` | V01-00 | 2019-03-27 | **AF DSP**, a third TI C674x: digital-mode decoders/encoders and AF-FFT |
| `FTDX101_DISPLAY_V0151.SFL` | `PC` | V01-51 | 2023-07-04 | PANEL CPU, ARMv7-A (RZ/A1H class): GUI and SD-card updater |
| `FTDX101_SDR_V0208.SFL` | `SR` | V02-08 | 2025-09-01 | Xilinx XC7A50T bitstream; loaded into two FPGAs |

Model code: **AH068 = FTDX101** [verified: the FTDX101 PANEL holds `I:\AH068_IFDSP_V0000.dat`,
`AH068_AFDSP`, `AH068_MAIN_V0000.mot` next to `YAESU FTDX101 BOOT LOADER V01-01`]. This answers the
AH068 question in `analysis/ftdx10/NOTES.md` §5: the FTDX10 updater was derived from the FTDX101's.

## TL;DR

- **Container.** Same newer `.SFL` as the FTDX10 (`analysis/ftdx10/NOTES.md` §1) with an FTDX101 salt
  `04 37 D4 95`. **All 5 checksums validate.** The ID line writes the CRC in hex **without leading
  zeros** (IFDSP: `1A3A902`), which the codec in `src/ft991a/sfl2.py` now accepts. [verified]
- **Noise reduction and the rest of the receive chain are FTDX10 code.** The FTDX101 IFDSP body is
  byte-for-byte the FTDX10 IFDSP V01-20. Its DNR, notch, contour, APF, NB, AGC, LCUT/HCUT and the
  FIR/IIR sets are therefore exactly what `analysis/ftdx10/NOTES.md` §3 describes, and what WS4
  ports as DNR v2 stage A. **Yaesu's flagship has no different NR algorithm.** [verified]
- **The AF DSP is new hardware but not new receive DSP.** It is a third C674x running RTTY,
  PSK31 (BPSK/QPSK) and CW decoding, RTTY/PSK encoding, and the AF-FFT spectrum. It holds **no**
  NR, DNF, notch, EQ, contour, APF, AGC, NB or processor. It is a new code base (EABI compiler);
  it shares no tables with the FT-991A DSP. [verified tables and absence; roles inferred, strong]
- **MAIN** is H8SX with the **FT-991A parameter-ID protocol**, driving **two IFDSP links** (MAIN
  receiver on SCI0, SUB on SCI1). New facts it gives us for the shared DSP code base:
  - **ID 0x65/0x66 = HCUT freq/slope → designer 0x11812FC0 (700–4000 Hz); ID 0x67/0x68 =
    LCUT freq/slope → designer 0x11812A20 (100–1000 Hz).** This settles the FTDX10 §3.3 question.
    [verified]
  - **NB is ID 0x6A/0x6B** (FT-991A 0x71/0x72), entry point IFDSP 0x11809274. [inferred]
  - **RX AF tone (bass/middle/treble) is ID 0x26–0x2E in the FTDX10**, read at IFDSP +0x064. The
    FTDX101 IFDSP keeps the reader but its MAIN V01-28 does not send it. [verified sends; inferred
    meaning]
- **SDR**: the same XC7A50T and identical configuration packets, but a **different design** from the
  FTDX10's (45 of 535 4 KB blocks identical). [verified]
- **For the FT-991A**, nothing here beats what the FTDX10 already gave us for NR. The new
  candidates are: built-in **CW/RTTY/PSK decoders** (DSP cost is small, the text path is the real
  work), **RX AF tone** using our own TX-EQ-style biquads, and **per-mode AGC delays**. See §6.

## 1. Container format and checksum

### 1.1 Layout [verified]

Identical to the FTDX10 layout (`analysis/ftdx10/NOTES.md` §1.1): eight 64-byte header lines, a
64-byte ID line, and the body from 0x240 shifted with the 43-entry FT-991A key, one step per byte.
`analysis/ftdx10/scripts/sfl2_decode.py` decodes all five files unchanged.

Tags and decoded body types:

| file | tag | body after key removal |
|---|---|---|
| MAIN V01-28 | `MC` | Motorola S-records (S0 `HEW     mot`, S1/S2), CRLF; image 0x00000–0x462B3; all S-record checksums good |
| IFDSP V01-20 | `MD` | binary: Yaesu wrapper + TI AIS; **identical to the FTDX10 IFDSP body** (whose tag is `ID`) |
| AFDSP V01-00 | `AD` | binary: Yaesu wrapper + TI AIS (§3.1) |
| DISPLAY V01-51 | `PC` | raw ARM binary, 3,398,184 bytes, linked at 0x20100000 |
| SDR V02-08 | `SR` | one line of lowercase hex (2,196,108 bytes decoded): prefix `4fd91433`, 0xFF pad, Xilinx bitstream |

The `AD` tag is shared with the FTDX10 audio processor, a Renesas RX there. Here it is a C674x
AIS image, so a tag says nothing about the CPU.

### 1.2 ID-line checksum [verified]

- **Algorithm:** `zlib.crc32(SALT, zlib.crc32(raw[0x240:]))`, the FTDX10 algorithm, with
  **SALT = `04 37 D4 95`** (LE 0x95D43704).
- **How the salt was found:** CRC-32 is invertible over a 4-byte suffix
  (`analysis/ftx1/scripts/solve_salt.py`). All five files give the same suffix.
- **Where the PANEL holds it:** as a literal at 0x2010C0EC, 0x2010C6A8 and 0x20110C9C. The checker
  at **0x20110C24** works like this:
  - it starts from `crc = ~0`;
  - it runs a `fread` loop of 256 bytes, then the 4 salt bytes (literal loaded by
    `add r0, pc, #104` at 0x20110C2C);
  - it returns `~crc`.
- **Supporting routines:** the table is built at 0x20100A24 (polynomial 0xEDB88320) and updated at
  0x20100A6C. The 43-entry rolling key routine sits just before the checker (0x20110BA0, key
  table at 0x204399C0).

| file | stored | computed (FTDX101 salt) |
|---|---|---|
| AFDSP | 925C07D2 | 925C07D2 |
| DISPLAY | 3E67F990 | 3E67F990 |
| IFDSP | 1A3A902 | 01A3A902 |
| MAIN | 51605A74 | 51605A74 |
| SDR | 5EE52C4B | 5EE52C4B |

**The CRC field has no leading zeros.** The IFDSP's CRC is 0x01A3A902 and is stored as the 7
characters `1A3A902`. The PANEL parses the field as hex, so the width does not matter to the radio.
Our codec used to require 8 digits; it now writes `{crc:X}` and accepts 1–8 digits, which keeps
the byte-exact round trip (WS1 golden test `tests/golden/test_sfl2_files.py`).

As a cross-check, the FTDX101 IFDSP body computes to 0x695023C7 with the FTDX10 salt, which is the
FTDX10 IFDSP's stored CRC. That follows directly from the identical bodies.

## 2. Processors and system layout

Version screen in MAIN (0x20F56): `MAIN`, `DISPLAY`, `MAIN DSP`, `SUB DSP`, `MAIN SDR`, `SUB SDR`,
`AF DSP`. The FTDX10 lists `MAIN`, `DISPLAY`, `DSP`, `SDR`, `AF`. [verified]

```
            SCI0 ──► MAIN IFDSP (C674x, IFDSP file) ◄── MAIN FPGA (XC7A50T, SDR file)
 MAIN H8SX ─┤                                                    \
            SCI1 ──► SUB IFDSP  (C674x, same file)  ◄── SUB FPGA  (same file)
                                    │ audio (inferred)
                                    ▼
                     AF DSP (C674x): RTTY/PSK/CW decode+encode, AF-FFT
 PANEL (ARM, RZ/A1H class): GUI, SD-card updater (dsp1up/2up/3up, sdr1up/2up), FPGA config flash
```

| unit | CPU | evidence |
|---|---|---|
| MAIN | Renesas **H8SX**, big-endian | reset vector 0x754, `ldc er0,vbr`/`ldc er0,sbr` (H8SX only), SP 0xFFC000, same 0xFF2000 RAM clears as the FTDX10 [verified] |
| IFDSP ×2 | TI **C674x** | the FTDX10 IFDSP image [verified]; two instances from the version screen and the updater masks [inferred] |
| AF DSP | TI **C674x** | AIS boot, PLL0 ×40/÷2 as on the FT-991A [verified bytes; PLL field reading inferred] |
| PANEL | **ARMv7-A**, RZ/A1H class | self-relocates to 0x20100000 as on the FTDX10 [verified ISA; part inferred] |
| SDR ×2 | **Xilinx XC7A50T** | IDCODE 0x0362C093 [verified]; two from `sdr1up`/`sdr2up` and the version screen [inferred] |

**Updater** (PANEL 0x20109570 parser, 0x20109480 loader) [verified masks; roles inferred]:
- `dsp1up`→1, `dsp2up`→2 and `dsp3up`→4 are a target bit mask: MAIN IFDSP, SUB IFDSP (same file)
  and AF DSP.
- `sdr1up` and `sdr2up` are the two FPGAs.
- The SDR path (0x2010DB94) writes `I:\SDR00.hex` through a sector routine at offsets 0 and 0x1000,
  so the target is an **SPI configuration flash**. [inferred]

## 3. AF DSP (new; not present on the FTDX10)

### 3.1 Boot and platform

AIS script, Yaesu wrapper: size 0x1738C, byte sum from 0x08 = 0x007EB096 (matches), word 0x21,
`TIPA`. [verified]

| command | args | meaning |
|---|---|---|
| Function-Execute idx 0 | 0x01270001, 0x00000409 | PLL0: ×40, ÷2, i.e. 368.64 MHz from 18.432 MHz, the FT-991A setting [inferred field layout] |
| Function-Execute idx 5 | 3FFFFFFD 0 0 0 0 | same as the IFDSP; meaning [unverified] |
| Function-Execute idx 7 ×26 | `(psc<<24)\|(lpsc<<16)\|(flag<<8)\|3` | PSC module enables: EDMA, EMIFA, SPI0/1, UART0–2, McASP0, McBSP0/1, GPIO [inferred, C6748 LPSC numbering] |
| Section-Load ×5 | 0x11800000/0x138C0, 0x118261D0/0x820, 0x118279FC/0xA4, 0x11827C00/0x80, 0x11827C80/0x2FD0 | |
| Jump-and-Close | 0x11827C00 | `c_int00`; `main` at 0x1181200C |

- **Memory:** L2 use ends at 0x1182AC50 (171 KB), and `.text` is 78 KB.
- **Compiler:** the newer **EABI** TI compiler. `.cinit` is an RLE copy table (handler table
  0x1182AC00), not the COFF `.cinit` of the FT-991A DSP and the IFDSP.
- **Decoder script:** `scripts/afdsp_cinit.py` writes the run-time image.

[verified]

**Audio I/O** [verified addresses and arithmetic; meaning inferred]:

| interface | transfer | handler | use |
|---|---|---|---|
| McASP0 RX (0x01D02000) | EDMA 4 × 288 words | 0x1180CDF4 | de-interleaves 2 slots × 144 samples |
| McASP0 TX | EDMA 4 × 288 words | 0x1180CC48 | the reverse |
| McBSP1 RX (0x01F11000) | 4 × 256 words | 0x1180F3A8 | consumed in the main loop |
| UART0 | 38,400 baud | — | the FT-991A DSP-link rate |
| SPI0 | master, 1 MHz on CS0–2 | — | — |
| SPI1 | — | — | — |

**Rates** [inferred, strong]:
- **72 kHz converter** in 2 ms blocks, with two slots, very likely the MAIN and SUB receiver audio
  (menu `DECODE RX SELECT MAIN/SUB`).
- Decoders run at **8 kHz**, 16 samples per call (144/16 = 9 = 72000/8000).
- The numbers are internally consistent:
  - TX tone increments use 2π·f/72000;
  - receive NCOs and filter designers use 8000;
  - RTTY uses 176 samples per bit (45.45 Bd at 8 kHz);
  - PSK uses 256 samples per symbol (31.25 Bd).
- The ÷9 decimator was not located.

### 3.2 Relationship to the FT-991A and the IFDSP [verified]

- **Function matching:** `scripts/c6x_funcmatch_all.py` matches only run-time-library functions:
  atan2f = FT-991A 0x11814380 (1.00), plus sin/cos and memcpy/memset (0.93–1.00). Application code
  scores ≤ 0.59.
- **Data:** no 32-byte chunk of initialised or const data occurs in the FT-991A DSP or the
  IFDSP, and the shared high-entropy blobs of those two images are absent.
- **FFT twiddles:** none are stored; they are computed at run time.

The AF DSP's value to us is therefore **algorithmic and parametric only**. Nothing can be
function-diffed.

### 3.3 Feature inventory

Settings confirmed by menu strings in FTDX101 MAIN [verified]:
- PSK: `PSK TONE 1000/1500/2000Hz`, `PSK MODE BPSK/QPSK`, `DECODE AFC RANGE 8/15/30Hz`.
- RTTY: `MARK FREQUENCY 1275/2125Hz`, `SHIFT FREQUENCY 170/200/425/850Hz`,
  `BAUDOT CODE CCITT/US`, `TX DIDDLE`, USOS.
- CW: `CW DECODE BW 25/50/100/250Hz`.

The tables below hold exactly these values.

**Mode dispatch** (audio task 0x11811E40): RX 1 → RTTY 0x11805774, 2/3 → PSK 0x11800D00, 4 → CW
0x1180BF0C; TX 1 → RTTY generator 0x118050C4, 2/3 → PSK generator 0x11800740. [verified control
flow; mode names inferred]

**RTTY decoder** (0x11805774; setup 0x11804AC0; filter maker 0x11812240; slicer 0x118054D0):

| item | value | tag |
|---|---|---|
| mark / shift | {1275, 2125} Hz at 0x118269E8; {170, 200, 425, 850} Hz at 0x11826998 | verified |
| tone filters | two **207-tap** FIRs built at run time: a linear-phase low-pass prototype (−6 dB ≈ 108 Hz, −70 dB at 200 Hz at 8 kHz) modulated to mark and space | prototype verified; modulation inferred |
| demodulator | complex NCO at (f_m+f_s)/2, 30-sample delay, **atan2 FM discriminator**, clamp ±0.05 rad | constants verified; structure inferred |
| threshold (ATC) | peak/valley trackers decaying 1.5e-5 per sample; `thr = 0.75·thr + 0.25·(peak+valley)/2`; soft bit ±0.12 | constants verified; formula inferred |
| framing | 45.45 Bd, start/stop timing, Baudot LTRS/FIGS, USOS | inferred |

**PSK31 decoder** (0x11800D00 → 0x11801420; TX 0x118006E4/0x11800740):

| item | value | tag |
|---|---|---|
| symbol rate | 31.25 Bd (256 samples at 8 kHz) | inferred |
| AFC | ranges {7.8125, 15.625, 31.25} Hz (menu 8/15/30); atan2 phase → Hz; IIR α = 1/256; re-acquire after 512 samples when \|Δf\| > 3.90625 Hz | values verified; logic inferred |
| varicode | 256-entry table 0x118261D0: bits 19–16 length, code MSB-first | verified |
| QPSK | 32-entry table indexed by a 5-bit shift register = the K = 5 convolutional encoder; the RX Viterbi decoder was **not located** | table verified; identity inferred |

**CW decoder** (0x1180BF0C/0x1180BDB0; setup 0x1180B888):

| item | value | tag |
|---|---|---|
| filters | I/Q mix at the pitch, then one of four **257-tap** low-pass FIRs (−6 dB ≈ 50, 80, 125, 300 Hz) for menu 25/50/100/250 Hz; the step-to-table mapping is unverified | tables verified; responses computed |
| pitch window | pitch ± BW, clamped to 300–1050 Hz | inferred |
| envelope / timing | smoothing 0.995/0.005; ratios 2.015, 2.12, 1/56, 0.0625, 0.48; units 3 and 7 (dash, word gap) | constants verified; meaning inferred |
| Morse table | 0x118267D0, `len<<24 \| pattern<<16 \| char<<8` | verified |

**AF-FFT** (0x11807190) [constants verified; N and mapping inferred]:
- Hann window built at run time; N up to **1024**.
- Output is **200 bins** of `10·log10`, clamped to ±125 dB, packed as byte `2·(dB+125)`, i.e.
  **0.5 dB per step**.
- This is the **same line format as the FTX-1 AF-FFT** (`analysis/ftx1/NOTES.md` §5.8).

**Absent** [verified absence: constants, tables and the instruction mix of every function ≥ 0x180
bytes]:
- no LMS update loop and no noise-PSD/Wiener gain;
- no audio-rate biquad designer, no 1/12000 constant and no dB tables;
- so no NR, DNF, notch, contour, APF, EQ, AGC, NB or speech processor.

The MAIN menu's `RECT/HANNING/FLAT.TOP` window strings are not served here (no flat-top
coefficients).

**Static cost estimate** (FIR helper 0x11812C40, 4 cycles per tap) [inferred]:

| function | ≈ cycles/s | share of 368.64 MHz |
|---|---|---|
| RTTY | ≈ 16 M | ≈ 4 % |
| CW | ≈ 17 M | ≈ 5 % |
| PSK | ≈ 10–20 M | ≈ 3–5 % |
| AF-FFT | < 1 M at ~10 frames/s | < 0.5 % |

A pipelined filter after decimation costs far less.

## 4. MAIN CPU (H8SX)

### 4.1 MAIN → IFDSP links [verified unless noted]

| item | MAIN IFDSP | SUB IFDSP |
|---|---|---|
| UART | SCI0 | SCI1 |
| enqueue `(r0l = id, r1 = value)` | 0x6506, ring 0xFF25E9 (drops oldest when full) | 0x6572, ring 0xFF2720 (drops the new message when full) |
| dequeue / TX start | 0x6228 | 0x632C |
| call sites | 63 | 29 |

- **Messages:** the 3-byte `id, value_lo, value_hi`, and a 100-entry ring, both as on the FT-991A
  (MAIN 0x5786).
- **Queries:** 0xA1, 0xA2, **0xA4 (new)**, 0xA5 and 0xF0 (version, sent to both DSPs at start-up).
- **Flag bit:** value bit 12 is an "on" flag for contour, NB and notch.
- **IFDSP side** (FTDX10 IFDSP listing, identical image): receive routine 0x1180ADC0,
  **field = 0x11826554 + 2·id** = FT-991A field − 0xBAB8, gate table at +0x100. [verified
  pattern]

**No MAIN link to the AF DSP** with this protocol (only two rings exist). How the AF DSP gets its
settings (UART0, McBSP1 or SPI) is [unverified].

### 4.2 Parameter IDs (the FT-991A map)

Full list: `out/main_dsp_senders.txt` (`scripts/dsp_senders.py`). M/S = MAIN/SUB IFDSP.

| ID | to | meaning | evidence | FT-991A |
|---|---|---|---|---|
| 0x31 / 0x51 | M,S / M | RX demod mode / TX mode (same table 0x7A40) | inferred | — / 0x51 |
| 0x3C–0x40 | M,S | AGC mode + delay (per-mode words 0xFFAF30…) | inferred | 0x3B–0x40 |
| **0x45** | M,S | **DNR level** 0/1–15 → 0x118265DE | verified | 0x45 |
| 0x4A–0x4C | M,S | contour on/freq, level, width | verified sources | 0x4A–0x4C |
| 0x5C–0x64 | M | TX 3-band parametric EQ (freq index; EQ2 +6, EQ3 +14; level; BW) | verified | same encoding |
| **0x65 / 0x66** | M,S | **HCUT freq / slope** → +0x0D6/+0x0D8 → designer **0x11812FC0** (700, 4000 Hz constants) | verified | 0x65/0x66 |
| **0x67 / 0x68** | M,S | **LCUT freq / slope** → +0x0DA/+0x0DC → designer **0x11812A20** (100, 1000 Hz constants) | verified | 0x67/0x68 |
| 0x69 | M,S | APF frequency + width | inferred | 0x69 |
| **0x6A** | M,S | **NB** `0x1000 \| width<<4 \| rejection` → +0x0E0, read by 0x11809274 | sources verified; NB entry inferred | 0x71 |
| 0x6B | M,S | NB level 0–15 | inferred | 0x72 |
| 0x71–0x73, 0x77 | M | TX processor / AMC | inferred | — |

**How the HCUT/LCUT pairing was established** [verified]:
- The 0x65 sender (0x767A) reads a per-mode pointer table at 0x770E that points at the even
  bytes 0xFFAF7A…0xFFAF84.
- The 0x67 sender (0x773E) reads the table at 0x77D2, which points at the odd bytes
  0xFFAF79…0xFFAF83.
- The menu increment switch writes those bytes:
  - **HCUT FREQ** writes the even bytes, range 0–0x44;
  - **LCUT FREQ** writes the odd bytes, range 0–0x14.
- The IFDSP designers read the matching fields: 0x11812FC0 reads +0x0D6 (0x1182661E) and holds the
  float constants 700 and 4000; 0x11812A20 reads +0x0DA (0x11826622) and holds 100 and 1000.
- This corrects the "bass/treble (or contour/APF)" guess in `analysis/ftdx10/NOTES.md` §3.3:
  the two designers are the **AF high-cut and low-cut filters**.

**Routing:** RX parameters go to both IFDSPs; TX parameters (EQ, 0x52–0x58, 0x71–0x77) go only to
the MAIN IFDSP. [verified targets]

### 4.3 Menu: diff against the FTDX10 [verified]

The menu uses seven 224-way switches, with the increment switch at 0x23278; `scripts/menu_switch.py`
dumps them.

**Ranges of every common DSP item are identical to the FTDX10's**, and to the FT-991A's where
it has the item:
- contour −40…+20 and width;
- DNR 1–15;
- APF NARROW/MEDIUM/WIDE;
- NB WIDTH 1/3/10 ms and REJECTION 10/30/40 dB;
- TX EQ OFF/100–700, 700–1500, 1500–3200 Hz, level −20…+10, BW 0–10;
- LCUT index 0–19, HCUT index 0–67;
- **AGC FAST/MID/SLOW DELAY 20–4000 ms in 20 ms steps, per mode group** (the FT-991A has one
  global set).

**FTDX10 only:**
- `AF TREBLE GAIN`, `AF MIDDLE TONE GAIN`, `AF BASS GAIN` per mode group (−20…+10). These are sent
  as IDs 0x26–0x2E: three (freq index, gain, width) triples, bass (2, g, 2), middle (4, g, 1),
  treble (12, g, 1). This is the TX-EQ message layout on the RX path. The units of the frequency
  index are [unverified].
- FM repeater items.

**FTDX101 only:**
- per-mode `OUT SELECT`, `CW BK-IN DELAY` and front/rear keyer type;
- `DECODE RX SELECT`, `HEADPHONE MIX`, `ANT3 SELECT`, `CS DIAL`;
- `DNR LEVEL`;
- `PROC LEVEL`: a single bit, meaning [unverified];
- `TFT CONTRAST/DIMMER`;
- the dead `RECT HANNING FLAT.TOP` strings (no reference found).

## 5. PANEL and SDR

- **PANEL:** no FFT twiddle tables (sin 2π/N, N = 64…16384, f32/f64/Q31). The span table 1k…1M is
  at 0x20168680. The scope-draw routine and the FPGA→PANEL transport were **not traced**.
  [verified absence; transport unverified]
- **SDR, compared with the FTDX10 V01-00** (`scripts/sdr_compare.py`):

  | property | FTDX101 vs FTDX10 |
  |---|---|
  | decoded size | same, 2,196,108 bytes |
  | configuration packets (COR0 0x02423FE5, BSPI 0x26B, CTL0 0x501) | same |
  | FDRI | same, 547,420 words |
  | encryption / compression | none in either |
  | USR_ACCESS / USERCODE write | none in either, so the version lives in user logic |
  | identical 4 KB blocks | only 45 of 535 |
  | CRC after FDRI | C5701281 vs 25E6DB35 |
  | non-zero frame bytes | 923,837 vs 851,084 |

  It is a **different design** on the same part and tool settings. The 4-byte prefix
  (`4fd91433`; FTDX10 `7cfe2858`) is not a CRC-32 or simple sum of the file, frame data or text;
  its meaning is unknown. [verified numbers and negative tests]

## 6. Portability to the FT-991A

The FT-991A has one C674x DSP (96 kHz converter, 12 kHz chain, `analysis/dsp/NOTES.md` §9),
an H8SX MAIN, a 3.5" TFT and no FPGA. Its worst-case spare DSP capacity is ≈ 80–150 MIPS in CW
mode (`analysis/dsp/NOTES.md` §11.3). Anything below is **reimplemented** from the description
(clean room); no Yaesu code or table is copied.

### 6.1 Noise reduction and the receive chain

The FTDX101's receive DSP is the FTDX10 IFDSP, so **the FTDX101 adds no new NR, DNF, notch,
contour, APF or AGC algorithm** beyond `analysis/ftdx10/NOTES.md` §3 and §4. What it does add:

- **Confirmation that DNR v2 stage A targets Yaesu's current flagship behaviour.** It uses the
  FTDX10 tables, the −10/+10 dB scaling, the 15000-sample kick and the 5e-5 fade, as specified
  in WS4. [verified: identical image]
- **Stage B (FFT Wiener) and the WS11 NLMS DNR are beyond what either newer HF flagship ships.**
  The only spectral NR in the Yaesu set remains the FTX-1's (`analysis/ftx1/NOTES.md`).
- **The FTDX101 does not use a second DSP to buy NR headroom.** Its extra C674x carries the
  digital modes. So the "no headroom for a better NR" concern is a design choice by Yaesu, not
  evidence that a better NR cannot fit on one C674x. [inferred]

### 6.2 Feature table

| feature | source | FTDX101 / FTDX10 behaviour | FT-991A today | verdict | effort |
|---|---|---|---|---|---|
| DNR tables, scaling, kick, fade | IFDSP = FTDX10 | as `ftdx10/NOTES.md` §3.1 | older tables | **already in WS4** (stage A) | — |
| LCUT/HCUT designers | IDs 0x65–0x68 → 0x11812FC0/0x11812A20 | RBJ-style runtime biquads, slope bit | same designers at 0x118113A0/0x11810B00 | **portable knowledge**: names the FT-991A fields; a cheap place for steeper slopes | low |
| NB parameter word | ID 0x6A/0x6B, IFDSP 0x11809274 | `on \| width<<4 \| rejection` + level | IDs 0x71/0x72; FT-991A NB not yet located | **portable knowledge**: an entry point to diff against the FT-991A NB | low–medium |
| **RX AF tone** (bass/middle/treble, −20…+10) | FTDX10 IDs 0x26–0x2E, IFDSP +0x064 | 3 fixed-centre peaking sections on RX audio | none | **portable as a reimplementation**: our own biquads, reusing the TX parametric-EQ design maths; new DSP code, new IDs, menu | medium–high |
| **Per-mode AGC delays** | MAIN menu | FAST/MID/SLOW × 6+ mode groups, 20–4000 ms | global, same range | **portable, MAIN only** (same IDs 0x3C–0x40) | medium (menu space: `analysis/main/menu.md` §4.2) |
| **CW decoder** | AF DSP 0x1180BF0C | I/Q mix, 257-tap LPF (25/50/100/250 Hz), envelope, 1:3:7 timing | none | **portable as a reimplementation**; cheapest decoder (≈ 1–2 % DSP at 12 kHz if decimated) | DSP: days; **text output path** (DSP→MAIN message, TFT line or CAT): weeks |
| **RTTY decoder** | AF DSP 0x11805774 | 2 × 207-tap tone filters, atan2 discriminator, ATC, 45.45 Bd, Baudot | external TU only | **portable as a reimplementation** | as CW |
| **PSK31 decoder** (BPSK; QPSK) | AF DSP 0x11800D00 | 31.25 Bd, AFC ±8/15/30 Hz, varicode, K = 5 code | none | **portable as a reimplementation**; the QPSK Viterbi must be written fresh | as CW, plus Viterbi |
| RTTY/PSK encoders | AF DSP 0x118050C4/0x11800740 | AFSK/FSK and PSK generation | rear-jack FSK only | **portable**, but needs a text source and a TX safety review | high |
| AF-FFT (audio spectrum) | AF DSP 0x11807190 | Hann, N ≤ 1024, 200 bins, 0.5 dB/byte (= FTX-1 format) | none | **portable**: adopt the 200-bin/0.5 dB line format for the WS8 CAT audio-spectrum feed | low on DSP; display is the blocker |
| Scope RBW HIGH/MID/LOW, window choice | MAIN menu (window strings dead) | FPGA scope | DSP scope, fixed window | **partly portable**: map to FFT length/averaging; costs DSP time | medium |
| Dual IFDSP, two FPGAs, 3DSS | system | — | single DSP, no FPGA | **not portable** | — |

### 6.3 Top candidates

1. **Nothing new for NR; keep the WS4/WS11 plan.** The FTDX101 validates stage A as "current Yaesu
   flagship DNR". Our stage B and NLMS work go further than it does.
2. **RX AF tone (3-band RX EQ).** This is a real receive-audio feature the FT-991A lacks. It is
   cheap on the DSP (three biquads, about 15 cycles each per sample at 12 kHz, under 1 MIPS), and
   the FTDX10/FTDX101 IFDSP shows Yaesu treats it as a parametric-EQ variant. It needs WS6 DSP
   code, WS7 IDs and a menu.
3. **CW decoder, then RTTY/PSK.** The DSP side fits easily in the headroom. Before any DSP work,
   decide the output path:
   - a CAT vendor command (ADR 0006 namespace) is the cheapest;
   - a TFT text line is the most useful but needs WS8 work.
4. **Per-mode AGC delays**: MAIN only, no DSP change.
5. **AF-FFT line format** for the WS8 audio-spectrum CAT feed. The same format appears on two
   current Yaesu radios, so client tools can share a decoder.

## 7. Open questions

- How does the AF DSP receive commands and send decoded text and AF-FFT lines (UART0 38,400,
  McBSP1, SPI)? Where is its ÷9 decimator? Is slot 1 the SUB receiver?
- AF DSP: which CW bandwidth step maps to which filter? What are the PSK RX filter lengths and
  symbol timing? Where is the QPSK Viterbi decoder?
- MAIN: what are query 0xA4 and IDs 0x41–0x47 and 0x52–0x5B? What does the single-bit
  `PROC LEVEL` mean? What are the frequency units of the FTDX10 RX AF-tone indices 2/4/12?
- NB: confirm 0x11809274 as the NB entry point and describe the blanker, then diff it against the
  FT-991A.
- PANEL scope path and FFT size; meaning of the SDR prefix.

## Files

Scripts (`scripts/`):

- `afdsp_cinit.py`: decodes the AF DSP's EABI RLE/zero-init copy table and writes the run-time
  image.
- `c6x_consts.py`: every `mvk`/`mvkh`-built constant with its enclosing function.
- `c6x_callgraph.py`: call tree from a root, with sizes and float constants.
- `c6x_funcmatch_all.py`: best match in another listing for every function (wraps
  `../ftdx10/scripts/c6x_funcmatch.py`).
- `dsp_senders.py`: MAIN→DSP parameter sends (ID, link, routine, RAM sources).
- `menu_switch.py`: dumps a MAIN menu switch with item names, RAM operands and immediates.
- `sdr_compare.py`: compares two SDR bitstreams' configuration packets and frame data.
- `menu_tokens.py`: coarse text-token diff of two images (superseded; kept for the record).

Reused:
- `../ftdx10/scripts/{sfl2_decode.py,sfl2_verify.py,parse_ifdsp.py,srec_to_image.py}`;
- `../ftx1/scripts/{solve_salt.py,mkelf.py,pcrel_refs.py,find_twiddles.py}`.
- Note: `sfl2_verify.py` uses the FTDX10 salt and so reports FAIL on the FTDX101 files; use
  `ft991a verify` or `solve_salt.py`.

Disassemblers: as in `analysis/ftdx10/NOTES.md` (tic6x and h8300 from the binutils 2.43.1
toolchain build; `llvm-objdump --triple=armv7a --mcpu=cortex-a9` for the PANEL).
