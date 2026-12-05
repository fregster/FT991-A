# On-radio CW decoder for the FT-991A: feasibility, capacity and plan

Date: 2026-12-04. Static analysis and design only. Nothing was executed, flashed or sent to a
radio; firmware was read as data with `python -I`. Inputs: the pinned stock images already
decoded under `analysis/*/out/` (DSP V01.12 L2 image, MAIN V02-07 `stock.bin` and its H8SX
listing, TFT V02-00 `.bin` and its SH-2A listing), the FTDX10/FTDX101/FTX-1 images under
`analysis/*/out/`, the FT-991A operating and CAT manuals, and the notes on `main` plus the
newer branches checked out under `.worktrees/` (mainly `ftdx101` = `ws2-ftdx101-re`, which
carries the WS7/WS8/WS10/WS11 status notes). Scripts: `scripts/morse_table_stride.py`, `scripts/morse_table_encoded.py`.

Tags: **verified** = I read the bytes or the listing myself (addresses cited);
**verified (notes)** = verified by another workstream in the cited note and not re-derived
here; **inferred**; **unverified**.

---

## Executive summary

- **Feasible: yes.** The FT-991A has **no decoder of any kind today** (no CW, RTTY or PSK
  text; data modes need a PC or TU). A CW decoder is a new feature, not a port of an
  existing pipeline.
- **DSP cycles are not a constraint.** A decimating design costs about **3–6k cycles per
  4 ms block (0.2–0.4 % of 1,474,560)**. Stock CW mode leaves at least about 330k cycles
  per block free in the worst block, counting the +30 % error bar. Even a brute-force
  copy of the FTDX101's structure (257-tap filters at the full rate) would cost about 7 %.
- **The constraints are elsewhere:**
  1. **DSP code space.** The verified-free L2 is already almost taken by DNR v2b/NLMS
     (24 B spare in region A in the NLMS image). The decoder needs about 3 KB of loaded
     code and constants plus about 1.5 KB of state. That needs a placement decision
     (§3.2).
  2. **The DSP→MAIN text channel.** Today the link carries only parameter writes and four
     fixed queries. A new query ID needs a small MAIN patch in the link dequeue and the
     reply ISR.
  3. **MAIN settings storage.** The 200-byte menu block's last spare byte is shared; only
     **3 bits (0xFFB46D bits 5–7)** are left. That is just enough for ON/OFF plus a 4-step
     bandwidth.
- **Cheapest display path, found during this investigation:** the TFT header already
  draws a **12-character text field** (common-block frame bytes 44–55: the memory tag, or
  `R:`+call in C4FM) at (102, 0) in font 4, **in every header state, whenever its first
  byte is non-zero**. MAIN leaves the field empty in VFO mode. **A MAIN-only patch can
  show the last 12 decoded characters there as a scrolling ticker, with no TFT patch.**
  Frame 0x20 is change-driven, so new text goes out within about 50 ms.
- **Recommended path:** option (a)+(c), then the header ticker:
  - a DSP tone detector and timing decoder;
  - a query/acknowledge text channel to MAIN;
  - a MAIN ring buffer exposed by a vendor CAT read (a bench and PC path first), then the
    header ticker (MAIN only);
  - a dedicated TFT decode line later, as WS8 work.
- **Reference designs:**
  - **FTDX101:** the decoder is on a separate AF DSP, a C674x with a *new* code base that
    shares no tables with ours. The algorithm is: I/Q mix at the pitch, 257-tap low-pass
    filters (25/50/100/250 Hz menu), envelope smoothing at 0.995, 1:3:7 timing and a Morse
    table.
  - **FTDX10:** the decoder is **not** in the IFDSP. That rules out a function-by-function
    comparison with the FT-991A DSP; the shared code base has no decoder.
  - **FTX-1:** no CW decoder was found.
  - We reimplement from textbook methods plus parameter ideas only.

---

## 1. What the stock FT-991A decodes today (question 1)

### 1.1 Nothing is decoded to text

- **Operating manual** [verified, read with `pdftotext`]:
  - "RTTY Operation" (p. 120) connects an external TU to the RTTY/DATA jack.
  - "DATA (PSK) Operation" (pp. 121–122) says "Use commercial or free computer software
    for PSK data communications" over the USB codec.
  - No decode function appears anywhere. The only "decoder" in the manual is the CTCSS/DCS
    tone decoder.
- **Menu** [verified, MAIN V02-07 `stock.bin` strings]: the 153 menu names (001 AGC FAST
  DELAY … 153 WIRES DG-ID) contain no DECODE item. The DATA group is only DATA MODE
  PSK/OTHERS, PSK TONE, OTHER DISP/SHIFT, LCUT/HCUT, IN/PTT/PORT SELECT and OUT LEVEL. PSK
  TONE is a display and carrier offset, not a decoder setting [inferred].
- **CAT manual 1711-D** [verified]: no command returns decoded text. The CW commands are
  KP (pitch), KY (keying from memory) and KS/KM (keyer).
- **Images** [verified]: no Morse table in any encoding is present in MAIN `stock.bin` or
  the DSP L2 image. The searches were for the binary tree `ETIANM…`, `TEMNAI…`, and the
  A–Z code tables with and without a leading 1, MSB-first and LSB-first, at 1/2/4-byte
  strides in both endiannesses (`scripts/morse_table_stride.py`, `scripts/morse_table_encoded.py`).
- **Errata for WS2:**
  - `analysis/icom7300mk2/NOTES.md` §5 ("the FT-991A already has … CW/RTTY/PSK decoding")
    and §6 (CW decoder row, "FT-991A has a decoder", verdict "nothing to port") are wrong.
  - `analysis/ftdx10/NOTES.md` §4 (row "AF-FFT / decoders": "FT-991A has decoders") was
    wrong too; corrected in the same PR as this note.
  - `analysis/ftdx101/NOTES.md` (unmerged branch) already has it right.

So there is **no decode-text pipeline to reuse**, no text buffer, no frame ID and no screen
area for decoded text. Question 1's "RTTY/PSK pipeline" premise does not hold.

### 1.2 What does exist and is useful

**A CW-only, every-block audio tap in the DSP** [verified]:

- The 48-sample chain 0x11808C20 calls the CW auto-zero-in at **0x11809258**
  (`callp 0x1180E560`, word 0x100A6413).
- The call is guarded by `or b13,b11,b0; [!b0] bnop 0x11809264` at
  0x11809250/0x11809254. b13 and b11 are the mode compares, mode 2 or 7 (CW/CW-R)
  [compares inferred from `analysis/dsp/NOTES.md` §10.2].
- A4 is the 12 kHz chain buffer (SP+0xC08). It is taken **after** the IF filter and the
  phasing demodulator and **before** DNF, DNR, contour, APF and the AF cuts.
- Wrapping this `callp` gives the decoder clean pre-NR audio, only in CW modes, with no
  mode test of its own. The hook site is already checked by `scripts/dnr_hook_check.py`
  (NOTES §8.5).

**A tone-frequency estimate**:

- The zero-in itself runs a 512-point FFT (÷3, 7.8125 Hz bins) every 32 blocks (128 ms)
  and writes the peak offset to field 0x22 (0x11832050, 10 Hz units, ±99)
  [verified (notes) §10.2, §12.2].
- The decoder can use this as free AFC or a coarse "signal found" indicator. The exact
  semantics of 0x11832050 are [inferred].

**The pitch reaches the DSP already** [verified, MAIN 0x68B8–0x68E4]:

- The sender reads 0xFF24D6 (the pitch index, written by the CAT `KP` handler at 0x22016).
- Only when helper 0x2822C returns 2 or 3 (CW-class modes [inferred]), it sends
  **ID 0x42 = 0x80·256 + (index + 0x1E)**.
- So the DSP field +0x090 holds **pitch / 10 Hz in the low byte (30–105 = 300–1050 Hz)**.
  The meaning of the 0x80 high byte is [unverified].
- The decoder can centre its mixer on this with no MAIN change. This matches the
  FTDX101's 300–1050 Hz pitch window.

**A text renderer on the TFT that MAIN already feeds**: see §4.3.

---

## 2. How the other radios do it (question 2)

| radio | where the CW decoder runs | evidence | comparable with our DSP function by function? |
|---|---|---|---|
| **FTDX101** | **AF DSP**, a third TI C674x, separate from the IFDSP: dispatch 0x11811E40 mode 4 → 0x1180BF0C/0x1180BDB0, setup 0x1180B888 | verified (notes): `.worktrees/ftdx101/analysis/ftdx101/NOTES.md` §3.3; spot checks below | **No.** It is an EABI build that shares no tables with the FT-991A DSP; only RTS functions match (atan2f, sin/cos, memcpy) |
| **FTDX10** | **not in the IFDSP** (the shared code base has no decoder). The MAIN menu has `DECODE CW` (0x1CDEA) and `CW DECODE BW` (0x1DA6D). The AF CPU (Renesas RX) is the [inferred] host: it holds an RTTY ITA2 letters/figures table at flash +0x87F3 (`E␊A SIU␍DRJNFCKTZLWHYPQOBG…`) [verified], but **no Morse table was found** in any encoding I searched, and none of the FTDX101 decoder's float constants occur there | strings and table verified; location of the CW decoder **unverified** | No |
| **FTX-1** | none found: no `CW DECODE` string, no Morse table, no FTDX101 decoder constants in MAIN (RX), DISPLAY or the HiFi4 images. The DISPLAY image has an RTTY/PSK `DECODE` label only | verified (absence over the searches listed) | — |
| IC-7300MK2 | Morse lookup on the ARM main CPU (binary tree, 16 × 16); front end in the DSP or FPGA, not located | `analysis/icom7300mk2/NOTES.md` §5 | No |

**FTDX101 parameters** (reference only; we reimplement):

- **Rate:** decoders run at 8 kHz, 16 samples per 2 ms block [inferred (notes)].
- **Front end:**
  - an I/Q mix at the pitch;
  - **257-tap** linear-phase low-pass FIRs, one per menu step 25/50/100/250 Hz (−6 dB ≈
    50, 80, 125 and 300 Hz).
  - I re-saw `mvk 257` at 0x1180BA68/0x1180BA88 and the 1028-byte copies (`mvk 1028` at
    0x1180BA48/0x1180BAD0) [verified]. Which table goes with which menu step is
    [unverified (notes)].
- **Pitch window:** pitch ± BW, clamped to 300–1050 Hz. The 1050.0 float is formed at
  0x1180BAB4/0x1180BAB8 (0x44834000) [verified]; the formula is [inferred].
- **Envelope and threshold:**
  - smoothing 0.995/0.005;
  - ratios 2.015, 2.12, 1/56, 0.0625 and 0.48;
  - units 3 (dah, letter gap) and 7 (word gap).
  - Constants verified (notes); their meaning is [inferred].
- **Classifier and table:** a Morse table at 0x118267D0, one word per symbol,
  `len<<24 | pattern<<16 | char<<8 | 0x20`, pattern MSB-first, 1 = dah. I dumped it
  [verified]: E, T, I, A, N, M … digits, punctuation, and 8 dits = DEL. Morse itself is
  public (ITU-R M.1677-1); **we generate our own table from the ITU text**, not from these
  bytes.
- **Cost as written:** ≈ 17 Mcycles/s (≈ 5 % of 368.64 MHz) [inferred (notes)].

**What to take:** the architecture (complex baseband at the pitch, a narrow low-pass,
envelope, adaptive threshold, 1:3:7 timing), the bandwidth menu values (25/50/100/250 Hz)
and the 300–1050 Hz clamp. **What not to take:** running long FIRs at the full rate.
Decimate first.

---

## 3. Capacity (question 3)

### 3.1 DSP cycles

| figure | value | tag |
|---|---|---|
| budget per 48-sample block (12 kHz, 4 ms) | 1,474,560 cycles | inferred, strong (NOTES §9, §11) |
| stock CW mode load | ≈ 768k average, **≈ 883k (60 %) worst block** (zero-in FFT block); error bar +0 to +30 % | verified (notes) §11.3 |
| free in the CW worst block | ≈ 590k nominal, **≥ ≈ 330k** with the full error bar | arithmetic |
| freed by WS10 `perf-lms-dnroff` when DNR is off | ≈ 174k per block (`lms()` skipped) | verified (notes) `analysis/perf/NOTES.md` |
| freed by an identical pipelined `lms()` | ≈ 147k per block | inferred (notes) |

**Decoder cost estimate** [inferred; to be measured in the lab C kernel and in
`tests/c674x_emu.py`]:

| stage | work per 48-sample block | cycles (unpipelined C, ~2–4 cycles per MAC) |
|---|---|---|
| complex NCO (phasor recursion, renormalised once per block) and mix | 48 × ~6 flops | ~0.4k |
| decimating low-pass 12 kHz → 1 kHz (polyphase, 48 taps; computed only for the 4 output samples) | 4 × 2 × 48 MAC | ~0.8–1.5k |
| channel filter at 1 kHz, 64 taps, designed at run time for the BW setting | 4 × 2 × 64 MAC | ~1–2k |
| envelope, noise and peak trackers, hysteresis, timing state machine | 4 samples | ~0.3k |
| character emit, ring push | per character | negligible |
| **total** | | **≈ 3–6k cycles = 0.2–0.4 %** |

Comparison: the FTDX101 structure (2 × 257 taps at the full rate) at 12 kHz would cost
48 × 2 × 257 × ~4 ≈ 99k cycles per block (≈ 7 %). It would still fit, but it wastes about
20× the cycles.

**Timing resolution:**

- 1 kHz envelope samples give 1 ms resolution.
- At 60 WPM a dit is 20 ms (±5 % quantisation); at 40 WPM it is 30 ms. That is adequate up
  to about 60 WPM.
- The 4 ms block adds latency only.

**Gate context:**

- WS11 asks that a CW worst block stays ≤ 75 % of the budget including the error bar
  (D11.7). Stock CW is already 60–78 % on that measure, so the decoder's +0.3 % is
  noise-level.
- The WS10 bench P1 (GPIO timing pin 0x01E26018 bit 17) must still confirm the real CW
  load before any CW-side DSP feature ships.

### 3.2 DSP memory: the real constraint

**Free L2** [verified (notes) `analysis/dsp/NOTES.md` §7.3]:

- 21,788 B verified free:
  - region A, 0x1181EB24–0x11821FFF (the loaded record at 0x1181EAC4 can grow into it);
  - region B, 0x11835FC0–0x11837FFF (RAM, not currently loaded).
- +15,480 B in the stock DNF RAM, once all three DNF calls are redirected.
- +32 KB at 0x11838000 only if the boot loader leaves L2 cache off [unverified].

**Already used** [verified (notes) `.worktrees/ftdx101/dsp/target/README.md`]:

| layout | region A spare | region B spare | DNF RAM spare |
|---|---|---|---|
| `dnr_v2b_noborrow` | 600 B | 792 B | — |
| `dnr_v2b` (borrow) | 600 B | **7,016 B** | **9,256 B** |
| `dnr_v2b_canary` | 56 B | 784 B | — |
| v2b + NLMS (`-DDNR_V2B_NLMS`) | **24 B** | 780 B | (+ the NLMS kernel inside the dead stock DNF code at 0x11806B00) |

**Decoder needs** [inferred, estimate]:

- **≈ 2.5–3.5 KB of loaded code and constants.** This assumes coefficients designed at run
  time (no stored FIR tables) and a Morse table of about 60 entries × 2 B.
- **≈ 1.2–1.8 KB of state:**
  - filter histories: 2 × 48 + 2 × 64 floats;
  - coefficients: 48 + 64 floats;
  - trackers;
  - a 64-entry character ring.

**Placement options**, for WS6 to decide:

1. **State in the borrow layout's region B (7 KB spare). Code in the dead stock DNF code
   (0x11806B00–0x1180779F, 3,232 B)**, after whatever the NLMS kernel leaves.
   - That remainder was not measured here.
   - Loaded code there is already the NLMS precedent.
2. **Code in the DNF RAM (9,256 B spare in the borrow layout)**, by extending the loaded
   record through 0x11822000. This needs WS6 to prove that the loader accepts the longer
   record and that nothing zeroes the range after load: the stock DNF init is the only
   writer, and it is redirected in stage B [verified (notes) §7.4].
3. **Decoder-only image without v2b**: region A has ~13 KB. This is only useful for an
   early bench spike.
4. Top 32 KB or blob 1 (9,856 B, no references): only after a bench canary. Not
   recommended for stage 1.

A **cycle/space trade** is available: run the decoder **instead of** the stock zero-in's
FFT block when the zero-in is idle. This is not needed for cycles, so it is not
recommended.

### 3.3 DSP→MAIN link

**Transport** [verified (notes) `analysis/main/dsp_link.md`]:

- UART at 38,400 baud.
- MAIN→DSP writes are `id, lo, hi`, and the DSP replies 0x06.
- Queries are a single byte with bit 7 set; the DSP replies with 2 bytes.

**Any query ID works on the DSP side** [verified (notes) NOTES §12.2]: the stock DSP
answers every query except 0xA1/0xA5/0xF0 with `field(id & 0x7F)`. A patched DSP only has
to keep a value in a free field. It needs no new reply code.

**MAIN only knows four queries** [verified, MAIN 0x56A2–0x56BA]:

- The dequeue classifies 0xA1 → 1, 0xA2 → 3, 0xA5 → 5 and 0xF0 → 6, and every other ID
  as a 3-byte write (stored to 0xFF2C25).
- The reply ISR 0x69EC routes on that type.
- A new query therefore needs:
  - a hook at 0x56A2 that adds type 7 for our ID;
  - a routing hook in 0x69EC that stores the two reply bytes;
  - a periodic enqueue, like the 0xA2 poll every 50 ticks.
- The ISR routing was **not traced here** [unverified]; it is the first WS3/WS7 task.

**Proposed protocol** (IDs to be allocated by WS2; WS11 lists the free IDs as 0x73–0x79,
0x7E and 0x7F, with 0x7A–0x7D taken by v2b):

- `C` (write): decoder control.
  - Bits 0–1: BW step.
  - Bit 2: on.
  - Bit 3: AFC on.
  - Bits 4–7: threshold offset.
  - The patched DSP sets its gate in the existing `params_v2b` start-up wrapper (§12.5
    pattern).
- `Q` (query, ID | 0x80): DSP reply lo = ASCII character (0 = none), hi = 8-bit
  sequence number. Rarely, hi bit 7 can flag "WPM report" with the WPM in lo.
- `A` (write): MAIN acknowledges the sequence number. The DSP then publishes the next
  character from its 64-entry ring. The acknowledgement makes the channel loss-free across
  MAIN's 3-retry and timeout logic.

**Bandwidth:**

- Each character costs 1 + 2 + 3 + 1 = 7 bytes ≈ 1.8 ms of wire time.
- Polling every 50 ms gives up to 20 characters per second. Real CW at 60 WPM is about 5–6
  characters per second.
- A burst (a word ending) waits in the ring.

**Install order:**

- A stock DSP answers `Q` with 0x0000 (gate 0, never written), so a patched MAIN shows
  nothing. A stock MAIN never asks, so a patched DSP stays silent.
- The two halves install independently. `C` can also be read back (0x80 | C) to detect a
  patched DSP, the §12.5 trick.

**Not recommended:** the DSP's unsolicited 0xC7 xx messages (§12.4). MAIN's handling of
them is unknown [unverified], and they are tied to the recorder.

### 3.4 MAIN capacity

| resource | state | tag |
|---|---|---|
| Free flash | 0x3D815 up; project allocations reach 0x407FF (`cat-ext` 0x40700–0x407FF). **0x40800–0x5FFFF ≈ 126 KB free** | verified (notes) `code_placement.md` §1, `menu.md` §7.3 |
| Code needed | query hook, reply hook, poller, ring, CAT `Y?` read, header-text hook, 2 menu items: ≈ 1–1.5 KB | inferred |
| RAM | needs ≈ 40–80 B (ring 32–64 B, indices, shadow of `C`). Allocated-free: only 0xFF2D9C–0xFF2D9F (4 B). Candidate free 0xFF3800–0xFF63B5 has no absolute reference, but is **not yet audited for computed pointers** | inferred (notes) `code_placement.md` §6 |
| Persistent settings | menu block spare bytes all allocated; **0xFFB46D bits 5–7 unused** (bits 0–4 are items 160–162) → ON/OFF (1 bit) + BW (2 bits) | inferred from the `menu.md` §7.3 registry |
| Menu slots | items 163–169 free (slot table 0x3F800) | verified (notes) |
| Vendor CAT | `cat-ext` table: 8 slots at 0x407C0; registry has YI, YN, YL, YP (reserved), YX | verified (notes) `WS7-cat-dispatch.md`, `docs/cat/vendor-commands.md` |
| CPU | H8SX main loop; WDT ≈ 0.38 s; the new work is a few hundred instructions per poll | inferred (notes) |

**Option (b), "DSP sends the keyed envelope, MAIN decodes", is a poor fit:**

- The DSP still needs the whole filter and envelope front end, which is most of the code.
  So DSP space saved is only the classifier and table, under 1 KB.
- Element events at 50 WPM are about 40 per second, more than a 50 ms query poll can
  carry, so it would need batching anyway.
- The 1 ms main-loop tick adds jitter.

### 3.5 TFT side

**MAIN → TFT frames** [verified]:

- The length table at TFT 0x0C0F4EE0 lists IDs 0x06, 0x15, 0xF0–F2, 0x20 (83), 0x21 (102),
  0x30, 0x32–0x37, 0x40–0x43, 0x50–0x5B (105 each), 0x70–0x75.
- None carries decoded text.
- A frame ID the TFT does not know makes helper 0x0C01A568 spin `while (1)` [verified
  (notes) `display_options.md` §4.2]. **A new frame ID or length is a both-sides change.**

**Text the stock TFT already draws from MAIN** [verified (notes) `status_block.md` §2.6
table]:

| field | content | how the TFT draws it |
|---|---|---|
| frame bytes 20–29 | 10 chars (C4FM station / call) | sub display |
| frame bytes 41–43 | 3 chars (memory channel) | |
| **frame bytes 44–55** | **12 chars** | header, see §4.3 |

**Space:**

- The 3.7 KB pad is taken by WS8.
- WS8's repack frees about 284 KB in the image, minus about 100 KB for the Classic and New
  layouts [inferred (notes) `scope_layouts.md` §7.4].
- There is room for a decode-line patch later.

---

## 4. Design options, ranked (question 4)

### 4.1 Ranking

| rank | option | DSP | MAIN | TFT | risk | value |
|---|---|---|---|---|---|---|
| **1** | **(a) DSP decoder + query/ack channel + (c) vendor CAT read** | decoder kernel at the 0x11809258 wrapper; gates for `C` and `A` | query and reply hooks, poller, ring, `Y?` read, control sender | none | low–medium (new link query is the only new mechanism) | high for bench work and PC users. A text stream over CAT that needs no audio routing |
| **2** | **(d′) header ticker** on top of rank 1 | — | hook the field-44–55 builder (0x2D314 path) | **none** | low: verified draw path; the TFT behaviour is stock | high: on-radio text with no TFT patch |
| 3 | WS8 decode line: about 24 characters (12 px advance × 24 = 288 px) under the meter or as a New-layout status line, CW mode only | — | supply more text (see §4.4) | new draw code in the freed space | medium–high (TFT patch, layout interplay) | highest UX |
| 4 | (b) DSP envelope → MAIN classifier | front end only | classifier, table | as above | medium (link rate, jitter) | none over rank 1 |
| — | reuse of an RTTY/PSK display | — | — | — | **not available: no such UI exists** | — |

### 4.2 DSP decoder design (our own, textbook)

**Front end:**

- Complex NCO at `pitch = (field(0x42) & 0xFF) × 10 Hz` (§1.2), plus an optional AFC
  offset. The AFC comes from our own fine estimator or, coarsely, from the zero-in's
  0x11832050.
- Mix; then a polyphase decimating low-pass 12 kHz → 1 kHz (windowed sinc, 48 taps).
- Channel low-pass at 1 kHz with a two-sided width of 25/50/100/250 Hz. It is designed at
  run time (windowed sinc, 33–65 taps) whenever BW changes.

**Detector:**

- Envelope = |I + jQ| (or its square, to avoid sqrt).
- Fast attack and slow release for the peak tracker; slow minimum statistics for the noise
  tracker.
- Threshold set at a fraction of the way from noise to peak, with hysteresis.
- Squelch: no output while the peak-to-noise ratio is below a menu-set margin. This keeps
  false characters away on an empty band.

**Timing:**

- Mark and space durations in ms.
- The dit estimate is a two-cluster (1:3) running estimate on mark lengths, adapting
  separately for dits and dahs so that heavy weighting and hand sending survive.
- Spaces: under 2 units → element gap, 2–5 units → letter gap, over 5 units → word gap
  (thresholds tunable in the lab).
- WPM = 1200 / dit_ms, reported for display and CAT.
- Farnsworth: the space thresholds adapt to the measured letter gaps, not only to the dit.

**Character stage:**

- A pattern accumulator (length + bits) is looked up in our ITU-R M.1677-1 table, plus
  prosigns (AR, SK, BT, KN as `+ % = (` or `<AR>`-style codes, to be decided).
- An unknown pattern emits `*` (or nothing, as a lab-chosen policy).

**TX and mute:**

- Freeze the trackers while the chain block is muted (zero-filled in TX) or the TX bit is
  set, so that the threshold does not collapse.
- Optional later: echo our own keyer text from MAIN instead of decoding sidetone.

**Integration:**

- Retarget the `callp` at 0x11809258 to a wrapper that runs the decoder on A4 (read only)
  and then calls the stock 0x1180E560 with A4 unchanged.
- With the decoder off, the wrapper is a pass-through and the output is bit-identical to
  stock. That is the WS6 gate, proven by translation validation as for v2b.

### 4.3 The header ticker (MAIN only)

**MAIN builder** [verified, 0x2D2E2–0x2D366]: the common block's bytes 44–55 are filled as
follows.

- If 0xFF202A bit 0 and 0xFF2053 bit 4 are set (C4FM receive): `R:` plus 10 characters
  from 0xFF9B46.
- Otherwise, if 0xFFB310 bit 4 or bit 6 is set (memory states): the 12-character tag from
  0xFF20BE.
- Otherwise: **left zero** (the frame buffer is cleared first). That is the VFO case.

**TFT header 0x0C009562** [verified, listing 0x0C00972C–0x0C009A8A]:

- If record byte 34 (WIRES-X/GM flags) selects the icon path, the tag is drawn at
  0x0C009858.
- Otherwise the code takes the state switch on byte 4 (11 cases, all converging at
  0x0C00991C and 0x0C0099EE). It then draws the channel text (byte 40, 3 characters at
  x 41) and **the 12-character field at record offset 43** at 0x0C009A58.
- Both paths call `0x0C018F08(font 4, rec+43, 12, 0xFFFFFF, x 102, y 0, spacing 1)` **if
  the first byte is non-zero**.
- Font 4 has a 12-px advance [verified (notes) `ext_tx_label.md`], so the field covers
  x 102–246. That is clear of the clock at x 270 and the EXT TX label at (264, 1).

**Send rate** [verified, MAIN 0x2C460–0x2C6D0]:

- The scheduler runs every 0x32 = 50 ticks.
- On the main screen it sends frame 0x21 if its 19 scope bytes changed. Otherwise it builds
  frame 0x20 (0x2C676) and sends it only if the 0x52 bytes differ from the shadow
  0xFF28FB (`jsr 0x2968E; beq skip`).
- Changing the field's text therefore produces a frame 0x20 by itself. The tick is 1 ms
  [inferred, strong], so that is ≤ 20 updates per second, shared with 0x21.

**Patch:** at 0x2D314 (the non-C4FM branch), when the decoder is enabled and the mode is
CW/CW-R, copy the last 12 decoded characters (right-aligned, so the text scrolls left)
into the frame and skip the tag.

- Policy question for the maintainer: VFO only, or also replace the memory tag while
  decoding.
- The other operating pages (MENU, F menu, memory list) also draw the header, so the
  ticker keeps running there [inferred from the shared header, `ext_tx_label.md` §2].

**Open points:**

- **Glyph coverage of font 4** for `/ ? = + , . -` [unverified]. Static check: the glyph
  table behind 0x0C018F08.
- Interplay with WS8's New layout, which redraws the header area, and the memory "large
  tag" design (`scope_layouts.md` §7.10). WS8 must keep or relocate the field.

### 4.4 Later: a longer TFT decode line

- In CW modes the 10-character C4FM field (frame bytes 20–29) is unused. A TFT patch could
  draw fields 44–55 plus 20–29 as one 22-character line. That needs no frame change.
- Whether the stock TFT draws bytes 20–29 outside C4FM is [unverified]; check that before
  MAIN fills it.
- Otherwise a longer line needs a frame-length change on both sides (§3.5). Avoid it.

### 4.5 User controls (WS7)

| item | values | storage | goes to |
|---|---|---|---|
| 163 CW DECODE | OFF / ON | 0xFFB46D bit 5 | DSP `C` bit 2; MAIN ticker on/off |
| 164 CW DEC BW | 25 / 50 / 100 / 250 Hz | 0xFFB46D bits 6–7 | DSP `C` bits 0–1 |
| (later) CW DEC LEVEL / AFC | threshold margin, AFC on/off | **no storage left in the menu block**; needs WS3 D3.4 (`eeprom.md`) to find more | DSP `C` bits 3–7 |

- **Pitch tracking:** automatic from the stock CW PITCH (ID 0x42), so no new setting is
  needed.
- **Auto WPM:** always on. The WPM can be read with the CAT read and shown in the ticker
  on request.
- **Vendor CAT** (registry by WS7; `YC` is free in the registry today and must be checked
  against ADR 0006's lists):
  - `YC;` returns up to N new characters as a fixed-width answer, space-padded, ending with
    `;`;
  - `YC` with P1 for the WPM;
  - set forms for ON/OFF and BW, mirroring the menu.
- **CAT text must avoid `;`**: the decoder never emits `;`; map it to `*`.

---

## 5. Host-model plan (question 5): ADR 0004, then ADR 0007

**Lab model** (`lab/ft991a_lab/cwdec.py`, `cwdec_eval.py`, `cw_signals.py`; tests in
`lab/tests/`; numpy float32 with a stated rounding order; 100 % branch coverage):

**Signal generator** (seeded, licence-clean, extending `signals.py`):

- Text corpus: random 5-character groups, plain-language QSO text with prosigns, and call
  signs.
- Machine timing:
  - 5–60 WPM;
  - Farnsworth (character 20–30 WPM with slower spacing);
  - weight (dah/dit 2.5–4.0, mark/space ratio ±20 %).
- Hand-sent timing:
  - per-element Gaussian jitter σ 5–25 %;
  - slow speed drift ±20 % over a QSO;
  - "bug" style (fixed dits, manual dahs).
- Keying envelope: raised cosine 2/4/6 ms (the FT-991A wave shapes), plus key clicks.
- Channel:
  - AWGN, with SNR quoted in 500 Hz and 2.5 kHz bandwidths, −15 to +30 dB;
  - Rayleigh QSB at 0.05–2 Hz (the existing fading generator);
  - QRN impulses (the existing impulsive noise);
  - QRM: a second CW signal at ±50–300 Hz, 0 to −20 dB;
  - tone drift ±20 Hz/min and chirp;
  - pitch offset from the set pitch of 0–±150 Hz, which tests AFC.
- Signals are generated at 12 kHz in 48-sample blocks, exactly as the chain delivers them.

**Metrics:**

- **CER** (Levenshtein distance / reference length) against SNR, per WPM, timing class and
  BW.
- Word error rate.
- WPM estimate error.
- Acquisition time: seconds or characters until the first correct word after the signal
  starts, after a speed change and after a fade.
- **False characters per minute** on noise only and on a carrier only.
- Latency.

**Gates** (to be frozen and committed **before** tuning, on held-out signal sets, as
WS11 did for NLMS). Indicative values for the maintainer to set:

| signal | gate |
|---|---|
| machine-sent 15–40 WPM at ≥ +6 dB in 500 Hz, BW 100 | CER ≤ 2 % |
| hand-sent σ 15 % at +10 dB | CER ≤ 8 % |
| QSB 0.5 Hz at +10 dB mean | CER ≤ 10 % |
| noise only | ≤ 1 false character per minute |
| any signal | WPM within ±10 % after 10 characters |

Also report the 50 % CER SNR threshold per BW.

**Model ablations:**

- channel filter length;
- envelope form (magnitude vs power);
- threshold rule;
- dit estimator (single-estimate vs two-cluster);
- AFC source: own estimator vs the zero-in field.

These ablations choose the final kernel.

**Parameter source discipline:** FTDX101 values (BW steps, 300–1050 Hz clamp, 1:3:7) are
starting points, cited as such. No Yaesu code or tables.

**C kernel** (`dsp/kernels/cwdec/`, freestanding C99; GCC tic6x-elf under ADR 0007; WS5
D5.4-style gates):

- Host bit identity, or a stated tolerance, against the float32 model on the lab signal
  sets.
- Fixed state struct, no heap, run-time coefficient design (`rt/` math only).
- Cycle count in `tests/c674x_emu.py`, target ≤ 6k per block worst case.
- Code size reported, target ≤ 3 KB.

---

## 6. Staged plan and workstream mapping

| stage | content | WS | exit gate |
|---|---|---|---|
| S0 static facts | (1) trace MAIN reply ISR 0x69EC and type routing, and design the 0x56A2 type-7 hook; (2) audit 64 B of MAIN RAM; (3) confirm 0x11832050 semantics and the ID 0x42 high byte; (4) font-4 glyph coverage; (5) whether the TFT draws frame bytes 20–29 outside C4FM; (6) allocate DSP IDs `C`/`Q`/`A` (WS2) and the CAT code (WS7); (7) fix the Icom/FTDX10 errata (§1.1); (8) remaining space in the 0x11806B00 dead-code region after NLMS | WS2, WS3, WS7, WS8 | notes merged, all tagged verified where the patches rely on them |
| S1 lab | signals, model, metrics; gates frozen first; ablations; report `lab/reports/cwdec-*.md` | WS5 | gates met on held-out sets; maintainer decision to build |
| S2 kernel | C kernel, host identity, emulator cycles and size | WS5 → WS10 review | ≤ 6k cycles, ≤ 3 KB, identity proven |
| S3 DSP patch | wrapper at 0x11809258, gate setting in the start-up wrapper, ring and `Q`/`A` handling, placement per §3.2; decoder off = bit-identical | WS6 (WS10 measures) | golden image pinned; translation validation |
| S4 MAIN patch | query/reply hooks, poller, ring, `Y?` CAT read, items 163/164 and the `C` sender | WS7 | H8SX interpreter tests: stock behaviour with the feature off; poll and ack sequence against a model DSP |
| S5 ticker | header field hook at 0x2D314; New-layout coordination | WS7 + WS8 | interpreter test of the frame bytes; TFT draw path unchanged |
| S6 bench | procedures (below) | WS9 (maintainer runs) | pass |
| S7 optional | 22–24-character TFT decode line | WS8 | separate decision |

**Bench procedures for WS9** (the maintainer performs them; no agent sends CAT or
flashes):

1. **Decoder-off image:** CW, CW-R and all other modes sound and behave as before.
   Timing pin 0x01E26018 bit 17 shows the CW worst block within budget (this is also the
   WS10 P1 measurement).
2. **Signal generator, or a second radio's keyer, into the antenna port** at known WPM
   (15/25/40), 3 levels and each BW step: compare the ticker and `YC;` text with the sent
   text. Also off-pitch by ±100 Hz, and at a pitch-menu change during reception.
3. **Link stress:** spin the MULTI knob and the menu during decoding; parameter writes still
   apply promptly and no text is lost or duplicated (sequence numbers).
4. **TX/RX switching** with semi and full break-in: no garbage characters on the TX→RX edge.
5. **Install orders:** patched MAIN with stock DSP, and stock MAIN with patched DSP, both
   silent and otherwise stock.
6. **Memory mode and C4FM:** the tag and the `R:` field behave per the chosen policy.
7. **A 30-minute soak** with no MAIN restart (DSP-link 0x15 path, watchdog).

---

## 7. Open unknowns

| unknown | how to settle |
|---|---|
| MAIN reply-ISR routing for a new query type (0x69EC) | static (S0) |
| Free MAIN RAM for the ring (computed-pointer audit of 0xFF3800+) | static (S0), then bench canary |
| Font 4 glyph set (punctuation) | static (TFT glyph table) |
| Remaining dead-code space at 0x11806B00 after NLMS; whether the loader accepts a longer record into the DNF RAM | static and WS6 build; then **bench** (WS6 no-op/canary pattern) |
| Exact meaning of 0x11832050 (zero-in result) and of the 0x80 high byte of ID 0x42 | static |
| Real CW-mode cycle load (the static figure has a +30 % error bar) | **bench** (timing pin, WS10 P1) |
| Whether the zero-in tap sees the tone at the set pitch in CW-R as well (phasing sign) | lab model of the stock front end, then **bench** step 2 |
| Where the FTDX10 CW decoder runs (AF CPU vs PANEL) | static, low priority (reference only) |
| Whether MAIN can transmit while non-main pages are open, so the header shows during TX | not needed for the decoder; already open in `ext_tx_label.md` |

---

## 8. Risks

- **DSP space contention** with v2b/NLMS (and any future BOTH or APF work). Mitigation:
  decide placement in S0/S3, and prefer the borrow layout. The decoder is also useful on
  its own in a decoder-only image for early benches.
- **Link mechanism risk:** a mis-routed reply could look like a 0x15 first byte. MAIN
  restarts itself on that path (`dsp_link.md` §2). Mitigation: the DSP never puts 0x15 in
  a reply's first byte (map character 0x15 away; ASCII output never contains it), plus
  interpreter tests of the dequeue and ISR hooks.
- **Text-field policy** confusing users (decoded text where the memory tag normally is).
  Mitigation: VFO-only by default; maintainer decision.
- **False characters on noise** annoy users more than missed characters. Mitigation: the
  squelch margin gate in the lab and a threshold menu item later.
- **Hand-sent CW** is where simple decoders fail. Mitigation: the two-cluster timing
  estimator and lab gates on jittered signals; set expectations (no decoder handles bad
  fists well).
- **Clean-room discipline:** the FTDX101 constants are cited as inspiration only; the
  Morse table is generated from ITU-R M.1677-1; no disassembly is quoted in committed notes
  beyond a few lines.
- **What I could not verify here:**
  - the MAIN reply ISR;
  - free MAIN RAM;
  - glyph coverage;
  - remaining dead-code space after NLMS;
  - the real cycle load;
  - the FTDX10 decoder location;
  - all FTDX101 constant meanings (constants verified by WS2; meanings inferred).
