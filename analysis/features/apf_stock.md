# Stock CW APF: DSP stage 0x1180692C, types 1–3 (WS11 D11.5a)

Static reading of the stock DSP V01.12 image (`AH067_V0112.dat`, SHA-256
`56e94400…3dc2c5`, identified through `src/ft991a/known_files.py`) with GNU binutils
2.43.1 `tic6x-elf-objdump`. Nothing was executed. Every firmware claim is tagged
**verified** (read directly from instructions or data), **inferred** or **unverified**.
No coefficient table is reproduced here; the lab model regenerates them
(`lab/ft991a_lab/apf3_stock.py`). The comparison with WS5's cascade is in
`lab/reports/d11.5a-apf-stock.md`.

MAIN's side is in `analysis/features/apf_routing.md` (D11.4): `+0x0DE =
(w + 1) << 12 | f/10`, w = menu 111 (0 NARROW, 1 MEDIUM, 2 WIDE), f = CW pitch + APF
offset, sent only in CW/CW-R with APF on. So **type 1 = NARROW, 2 = MEDIUM, 3 = WIDE**.

## 1. Summary

The stock APF is a **three-mixer heterodyne band-pass built at 3 kHz**, with a long
minimum-phase FIR pair per width that the run loop applies **time-reversed**:

1. `u = x · sin φ1`, φ1 advancing by 2π(2984 − f)/12000 per sample. [verified]
2. `v = 2 · A_t(u) · sin φ2`, A_t a high-pass FIR with cutoff 3000 − d; φ2 advances by
   π/4 (1500 Hz). [verified structure; cutoff inferred]
3. `w = 2 · B_t(v) · sin φ3`, B_t a low-pass FIR with cutoff 1500 + d (that is 3000 + d
   before the 1500 Hz shift); φ3 advances by 2π(1492 − f)/12000. [verified structure;
   cutoff inferred]
4. `y = 2 · C(w) · g_t`, C a 91-tap low-pass at 1500 Hz (shared by all types) that
   removes the sum products; g_t = +5/+4/+3 dB. [verified structure; cutoff inferred]

| type | menu 111 | A_t, B_t taps | d (Hz) | Kaiser β (A / B) | −3 dB width | gain |
|---|---|---|---|---|---|---|
| 1 | NARROW | 291 | 40 | 2.83 / 2.84 | 57.5 Hz | +5 dB |
| 2 | MEDIUM | 189 | 75 | 3.56 / 3.56 | 108.5 Hz | +4 dB |
| 3 | WIDE | 101 | 100 | 2.30 / 2.32 | 146.8 Hz | +3 dB |
| — | (C, all) | 91 | cutoff 1500 | 6.78 | — | — |

Tap counts, table addresses, the type→FIR binding and the gains are verified. Cutoffs
and β are inferred by fitting (§4). The widths are from the model (§6).

Consequences, all following from verified constants:

- f enters **only** through the oscillators φ1 and φ3 (the FIRs and gains depend only on
  the type). [verified]
- The passband centre is at **f + 16 Hz** (3000 − 2984), not f; a tone on f sits
  0.9 dB (NARROW), 0.3 dB (MEDIUM), 0.1 dB (WIDE) below the peak. [verified constants;
  levels from the model]
- The net frequency shift is (2984 − f) − 1500 − (1492 − f) = **−8 Hz**: a tone at fin
  is heard at fin − 8. [verified constants; confirmed in the time-domain model]
- There is no decimation or interpolation: all three FIRs run at 12 kHz on every sample.
  [verified]

## 2. Stage entry 0x1180692C (per 48-sample block)

Base of the state block: B = 0x1182C4BC. [verified]

| step | evidence | tag |
|---|---|---|
| Calls the type-0 designer 0x11806570 first (it returns early unless type 0, f ≠ 0) | `callp 0x11806570` at 0x11806932; 0x11806570 compares +0x0DE with its own shadow and tests `value >> 12` | verified |
| Reads +0x0DE (0x118320DE) and compares it with the shadow at B (0x1182C4BC) | `ldh` pair at 0x1180694C/0x1180694E, `cmpeq` at 0x11806958 | verified |
| On a change: type = `value & 0xF000` mapped to 1/2/3, else 0; stored at 0x1182CFDA | `cmpeq` chain 0x11806974–0x1180698C; `sth` at 0x118069C0 | verified |
| On a change: f = 10.0 · (value & 0xFFF) stored at B+4; increments at B+0x14 = 2π(2984 − f)/12000, B+0x1C = π/4 (0x3F490FDB), B+0x24 = 2π(1492 − f)/12000; phases at B+0x10, B+0x18, B+0x20 zeroed; active flag 0x1182CFD8 = 1 | constants 0x453A8000 (2984.0), 0x44BA8000 (1492.0), 0x463B8000 (12000.0), 0x40490FDB (π); IEEE divide 0x11810660; stores 0x118069F8–0x11806A86 | verified |
| On a change the FIR delay lines are **not** cleared (only init 0x118061A4 clears them) | no store into B+0x58… on this path | verified |
| If the word is non-zero and the flag is set: 48 calls of the per-sample routine 0x118062D4, in place on the chain buffer | loop 0x11806AC0–0x11806AD4 (`callp 0x118062d4`, `stw a4,*a10++`) | verified |
| Otherwise the samples are untouched (stage off) | branch to 0x11806AD8 | verified |

Excerpt (the oscillator constants):

```
118069cc  mvk  .S1 -32768,a3
118069d0  mvkh .S1 0x453a0000,a3     ; 2984.0
11806a18  mvk  .S1 -32768,a3
11806a24  mvkh .S1 0x44ba0000,a3     ; 1492.0
```

The `subsp` that forms 2984 − f prints its cross-path operand first (the operand-order
caveat of NOTES §13.3). The other order gives f − 2984, the same frequency with the
opposite sign, and `sin` of a negated phase only flips the sign. The response does not
depend on it. [inferred, harmless]

## 3. Per-sample routine 0x118062D4

| step | evidence | tag |
|---|---|---|
| φk += Δk; `while φk > 2π: φk −= 2π` (2π = 0x40C90FDB); s_k = `sinf`(φk) for k = 1, 2, 3, in that order | three `addsp`/`cmpgtsp`/`sploopw` groups and `callp 0x11813b20` at 0x1180634C, 0x118063C0, 0x11806428 | verified |
| 0x11813B20 is `sinf`: odd polynomial, π/2 reduction (0x3FC90FDB), sign from the argument | listing 0x11813B20–0x11813CE0 | inferred (the magnitude response does not depend on sin or cos) |
| u = x · s1 | `mpysp b13,b10,b4` at 0x11806444 (b13 = input sample) | verified |
| A: descriptor B+0x4E4 / 0x4F4 / 0x504 for type 1/2/3; output × 2.0 × s2 | `mvk 228`/`244`/`1284` + `set …10,10` at 0x1180648A–0x11806464; `set b4,30,30` (2.0) at 0x118064AE; `mpysp b12,b4,b4` at 0x118064C4 | verified |
| B: descriptor B+0x28 / 0x38 / 0x48; output × 2.0 × s3 | `mvk 40` at 0x118064D4, `addad a0,7` (56) at 0x118064E4, `addad b10,9` (72) at 0x118064EC; `mpysp b11,b4,b4` at 0x11806510 | verified |
| C: descriptor B+0x9A0 (77 << 5), all types; output × 2.0 | `mvk 77; shl 5` at 0x11806508; `mpysp a10,a4,a4` at 0x1180652C | verified |
| × 1.7782794 (0x3FE39EA9, +5 dB) / 1.5848932 (0x3FCADDC8, +4 dB) / 1.4125376 (0x3FB4CE08, +3 dB) for type 1/2/3 | 0x11806540–0x11806568 | verified |

Each real mixer gives the sum and the difference at half amplitude; the ×2 after each
FIR restores unit amplitude in the wanted product. [inferred, confirmed by the model]

## 4. The FIRs

### 4.1 Binding (init 0x118061A4)

0x118061A4 is called from the boot initialiser (0x11804A48) and from 0x11803B14 [verified
calls; the role of the second caller (a reset path) is inferred]. It clears 89 × 32 =
2848 bytes from B (`memset` 0x11816660) and calls the FIR init 0x11814880 seven times
with (descriptor, delay line, table, taps): [verified]

| descriptor | delay line | table (`.cinit`) | taps | role |
|---|---|---|---|---|
| B+0x4E4 | 0x1182C9D0 (shared A line) | 0x1182B110 | 291 | A, type 1 |
| B+0x4F4 | 0x1182C9D0 | 0x1182BA30 | 189 | A, type 2 |
| B+0x504 | 0x1182C9D0 | 0x1182C020 | 101 | A, type 3 |
| B+0x28 | B+0x58 (shared B line) | 0x1182B5A0 | 291 | B, type 1 |
| B+0x38 | B+0x58 | 0x1182BD28 | 189 | B, type 2 |
| B+0x48 | B+0x58 | 0x1182C1B8 | 101 | B, type 3 |
| B+0x9A0 | 0x1182CE6C | 0x1182C350 | 91 | C |

A descriptor is {line, table, taps, index}. The three types share one A line and one B
line, each with its own index, so a type change runs on the old type's samples.
[verified layout; effect inferred]

**Correction.** NOTES §10.4 says the FIRs are "built by 0x11805F04/0x118061A4". Nothing on
the DSP designs these coefficients: they are `.cinit` tables (the seven records at
0x1182B110–0x1182C4A3) and 0x118061A4 only binds them. 0x11805F04 is a second copy of
the parameter-change code of §2, with no static caller (like 0x11806788 for type 0); the
code around 0x11806064–0x11806088 is a further copy of this init, also with no static
caller. [verified (no `callp`/`b` to 0x11805F04 or 0x11806088); indirect calls not
excluded]

### 4.2 Run loop 0x11814970 [verified]

`line[idx] = x; idx = (idx + 1) mod N` (0x118168E0 is the signed remainder [inferred]);
then `Σ line[(idx + k) mod N] · table[k]`, k = 0 … N − 1, as two `sploopd 4` loops. After
the increment, `line[idx]` is the **oldest** sample, so `table[0]` multiplies the oldest
sample and the impulse response that runs is the **table reversed**:
h[m] = table[N − 1 − m]. Each loop accumulates into one register through `addsp`, which
is why the initiation interval is 4 cycles per tap.

### 4.3 Design of the tables [inferred]

Each stored table is the **minimum-phase** form (same magnitude) of a **Kaiser-windowed
sinc** of the stored length, with round cutoffs:

- A_t: high-pass at 3000 − d (a low-pass at 6000 − (3000 − d) modulated by (−1)^n), with
  the sign negated; d = 40, 75, 100 Hz for types 1, 2, 3.
- B_t: low-pass at 1500 + d.
- C: low-pass at 1500 Hz, β 6.78 (stopband below −70 dB).

Evidence, all from local analysis of the stored tables (not committed):

- A fit of the linear-phase Kaiser design reaches a peak magnitude error of 1e-3 to
  4e-3 of full scale over 0–6 kHz, against twice that or more for β ± 0.25 and over
  1e-2 for Hamming, Hann, Blackman, Bartlett or rectangular windows.
- The stored tables have half their energy in the first 3–9 taps and almost every
  off-circle zero inside the unit circle (2, 6, 4, 4, 0, 4 and 12 zeros outside for the
  seven tables, in address order). That fits a linear-phase design whose zeros were reflected inside.
- The model regenerates them as a folded-cepstrum minimum-phase version of the Kaiser
  design (`apf3_stock.stored_table`). The coefficient RMS error is 0.5–0.8 % of the
  table RMS (2.4 % for C), and the magnitude differs by at most 0.1–0.8 dB wherever the
  stock is above −40 dB. The passband group delays agree within 0.3 samples.

The β values look like `kaiserord` outputs for about 31–41 dB of attenuation, but the
exact design call (tolerances, how the length was rounded) is not recoverable.
[unverified]

### 4.4 Why the reversal matters

The stored tables are minimum-phase, so they were most likely meant to run with
`table[0]` on the newest sample. The run loop does the opposite, which makes every APF
FIR **maximum-phase**. The magnitude is the same, but the delay at f becomes 44.3 / 31.6 /
19.4 ms (NARROW/MEDIUM/WIDE). The stored order would give 11.6 / 7.2 / 4.7 ms, and a
linear-phase design of the same lengths 27.9 / 19.4 / 12.1 ms. [run order verified;
design intent unverified]

## 5. Cost and memory

**Cycles per 48-sample block** [inferred from the listing, not measured]:

- FIR: 4 cycles per tap plus about 40 cycles per call (the call, the remainder, the two
  loop prologues).
- Three `sinf` calls: about 80–150 cycles each (the reduction path calls 0x11816E60 and
  0x118172A0 whenever |φ| > π/2, which is most of the time).
- Phase updates and glue: about 60 cycles.

| type | taps per sample | ≈ cycles per sample | ≈ cycles per block | share of 1,474,560 |
|---|---|---|---|---|
| NARROW | 673 | 3.0–3.3k | 145–160k | 10–11 % |
| MEDIUM | 469 | 2.2–2.4k | 105–117k | 7–8 % |
| WIDE | 293 | 1.5–1.8k | 72–85k | 5–6 % |

NOTES §11.2 does not include this stage when the APF is on. In CW with APF NARROW, the
chain load is therefore about 150k cycles above the SSB figure. WS5's three-biquad
cascade costs about 1.5k cycles per block.

**Memory** [verified addresses]:

- State: 2848 bytes at 0x1182C4BC–0x1182CFDB, cleared at init. That is the word shadow,
  f, three phase/increment pairs, seven 16-byte descriptors, the shared A and B lines
  (291 floats each) and the C line (91 floats), followed by the active flag (0x1182CFD8)
  and the type (0x1182CFDA).
- Tables: 5012 bytes of `.cinit` data at 0x1182B110–0x1182C4A3.

## 6. Responses (from the model; `lab/reports/d11.5a-apf-results.md`)

Each figure is computed by `apf3_stock` from the regenerated FIRs, so it is inferred to
within the §4.3 error. The path model (every mixer product) and the sample-by-sample
float32 model agree within 0.05 dB.

| | NARROW | MEDIUM | WIDE |
|---|---|---|---|
| −3 / −20 / −40 dB width (re peak) | 57.5 / 136 / 162 Hz | 108.5 / 247 / 297 Hz | 147 / 349 / 412 Hz |
| peak at | f + 16 Hz | f + 16 Hz | f + 16 Hz |
| 100 / 300 Hz from f (re gain at f) | −50 / −48 dB | −7 / −49 dB | −4 / −37 dB |
| stopband floor (f + 1.5 kHz to 4 kHz) | −55 to −59 dB | −56 to −59 dB | −45 to −51 dB |
| delay at f | 44.3 ms | 31.6 ms | 19.4 ms |
| ring to −40 dB after key-up (700 Hz, includes the delay) | 56 ms | 39 ms | 26 ms |

The figures are the same at 400, 700 and 1000 Hz within 0.5 dB and 0.3 ms, because f
only moves the oscillators.

Side effects [inferred from the verified frequency plan; levels from the model]:

- **Image band.** An input at 5958 − f … 6011 − f Hz passes at full gain: the difference
  product of mixer 1 lands in A's passband. Upstream, the IF filter should keep this
  band empty in CW (inferred, not checked). Over the full band it doubles the noise
  bandwidth.
- **Sum product near the top of the range.** Mixer 3's sum product, at fin + 2976 − 2f,
  falls inside C's transition band once f is above about 1200 Hz. In the passband it is
  −51/−38 dB (NARROW/WIDE) at f = 1200 and −24/−18 dB at f = 1300.
- **Low f.** At f = 50 Hz the WIDE passband folds around DC, and a second product comes
  within 1.5 dB of the main one. At 400–1000 Hz every unwanted product is below
  −45 dB.
- **A phase restart on every change of +0x0DE** (pitch, offset or width), with no
  cross-fade. Expect a small transient. [verified code; audibility unverified]

## 7. Open

- The design tool and its exact parameters (tolerances, length rounding, the β formula)
  are not in the firmware. The regenerated tables are close, but not bit-exact.
- Whether the time reversal is deliberate cannot be settled statically. A bench check
  could settle it: measure the received audio delay with APF NARROW on and off, using the
  GPIO timing pin or a scope on the keyed carrier. Expect about 45 ms more if the reading
  here is right, or about 12 ms if it is not.
- The cycle figures are estimated from the listing, not counted or measured.
- The role of the second caller of the init, 0x11803B14 (which resets the APF state), is
  not traced.
- Whether the IF filter really suppresses the 5–6 kHz image band in CW is not checked.
