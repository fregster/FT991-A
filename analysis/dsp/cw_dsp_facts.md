# DSP facts for the CW decoder (WS2 D2.6, plan F0.8)

Static facts that the CW decoder plan (`docs/plans/swr-and-cw-decode.md`, F0.8, and C3)
and WS5's feasibility note (`analysis/dsp/cw_decode.md` §1.2, §3.2, §3.3, §7) left open.
Image: DSP V01.12 (`AH067_V0112.dat`), MAIN V02.07 for the sender of ID 0x42. Nothing was
executed; the listing comes from GNU objdump (tic6x and h8300, binutils 2.43.1).

`scripts/cw_zeroin_check.py` re-checks every instruction word that §1 and §2 rely on, and
the formed-address claims, and `scripts/param_link_check.py` now also checks the IDs of §4
(both: ALL OK). Tags follow `CLAUDE.md` rule 6.

## 1. 0x11832050: the zero-in result (field 0x22)

The CW auto zero-in 0x1180E560 (called from the 48-sample chain at 0x11809258 in modes 2
and 7 only, NOTES §10.2) is the only code found that writes field 0x22.

| step | evidence | tag |
|---|---|---|
| The pitch shadow: field 0x42 (0x11832090) is compared with a copy at 0x11832FD8; on a change the copy is updated and `(field & 0xFFF) × 10.0` is stored as a float at 0x11832FDC (pitch in Hz) | 0x1180E56C–0x1180E5C2: `extu a0,20,20` keeps bits 0–11, constant 0x41200000 | verified |
| The FFT stage runs only once 512 decimated samples are buffered (16 per 48-sample block, so every 32 blocks = 128 ms); otherwise the function returns at once and field 0x22 keeps its last value | 0x1180E6E2 `set a4,9,9` (512), 0x1180E730 `[a0] b 0x1180EB00` | verified (block count from NOTES §10.2) |
| Peak frequency = bin × 7.8125 Hz + 0.5 | 0x1180E9E4 (0.5), 0x1180EA08 (7.8125) | verified constants; the bin is the peak search's index [inferred] |
| Offset = peak frequency − pitch (Hz), **positive = tone above the set pitch** | 0x1180EA30 `subsp a0,b17,a3`, b17 loaded from 0x11832FDC | verified |
| Clamped to −990…+990 Hz, rounded half away from zero (±5.0), × 0.1, truncated to s16 | 0x1180E9F0/0x1180E9F8, 0x1180EA50/0x1180EA54 (±990.0), 0x1180EA78 (5.0), 0x1180EAB8 (0.1) | verified |
| **Field 0x22 = offset in 10 Hz units, s16, −99…+99** | 0x1180EAF4 `subaw a11,16,a4` (0x11832090 − 64 = 0x11832050), 0x1180EAFA `sth a1,*a4` | verified |
| If a count computed in the spectrum pass exceeds 10, the result is forced to **0** and a flag halfword 0x11832FF8 is set to 1; otherwise 0x11832FF8 = 0 and 0x11832FE0 holds a copy of the result | 0x1180EAC4 `cmpltu 10,b3,b0`, 0x1180EAEA–0x1180EAFA | stores verified; that the count is "bins near the peak level", i.e. "no distinct tone", is [inferred] from the comparisons in the loop 0x1180E928–0x1180E9D0 |
| The zero-in's private state is 0x11832FD8–0x11832FFB (36 B, cleared by 0x1180E520) | the only MVKL/MVKH pairs forming it are at 0x1180E520 and 0x1180E568 | verified for direct addresses |

Consequences:

- **0 is ambiguous.** It means "on pitch (within ±5 Hz)" or "no distinct peak". A decoder
  that wants a "signal found" indicator must read the flag 0x11832FF8 (1 = no distinct
  peak) [the flag's meaning is inferred], not field 0x22 alone.
- No MVKL/MVKH pair forms 0x11832050, and MAIN never writes ID 0x22 (`analysis/main/dsp_link.md`
  §4), although its gate is open. It is cleared by the start-up memset (NOTES §12.3).
  Outside CW and CW-R the zero-in is not called, so the field holds a stale value from the
  last CW block [inferred: no other writer found; indexed writes were not modelled].
- MAIN reads it with query 0xA2 (NOTES §12.2); what MAIN shows from it is not traced here.
- A DSP decoder can read 0x11832050 or 0x11832FE0 directly as a coarse AFC input
  (resolution 10 Hz, update 128 ms, range ±990 Hz). The FFT resolution is 7.8125 Hz.

## 2. ID 0x42: the 0x80 high byte (CW pitch)

| fact | evidence | tag |
|---|---|---|
| MAIN's only sender of ID 0x42 (0x68B8–0x68E8) sends it only when 0x2822C returns 2 or 3, only when the pitch index 0xFF24D6 differs from its shadow 0xFF2C23, and always with **`mov.b #0x80,r1h`**: the value is `0x80 << 8 \| (index + 0x1E)` | MAIN 0x68E0 `f1 80`, 0x68DE `89 1e`, 0x68E2 `f8 42`, `jsr 0x5786` | verified |
| The DSP start-up default is 0x8050 (800 Hz, same high byte) | NOTES §12.3 | verified |
| The DSP's only direct reader of field 0x42 is the zero-in, and it uses **bits 0–11 only** (`extu a0,20,20`). The comparison with the shadow is on the whole halfword, so a change of bit 15 alone would only re-store the same pitch | 0x1180E56C (the only MVKL/MVKH pair forming 0x11832090), 0x1180E592, 0x1180E5A0 | verified for direct addresses |
| **The high byte has no effect in DSP V01.12.** Bit 15 is constant in every value MAIN sends, and no code in this image reads bits 12–15 of the field | as above | verified for direct addresses; an indexed read through another base was not modelled (as NOTES §12.5) |
| What 0x80 was meant for (a flag kept from a shared protocol, for example the FTDX10's) | not checked in the FTDX10 image | unverified |

Consequence: the decoder can take its centre frequency from `field(0x42) & 0xFFF` × 10 Hz
(300–1050 Hz), or from the float at 0x11832FDC once the zero-in has run. A patch must not
assume bit 15 means anything, and must mask it.

## 3. Space: the dead stock DNF code and the v2b layouts

All figures come from the pinned layouts and patch sets in `integration`; the arithmetic
is ours.

**Dead stock DNF code, 0x11806B00–0x1180779F (3,232 B)** [verified (notes): NOTES §7.4]

- It is unreachable only in an image that redirects all three calls into the DNF family
  (0x1180928C, 0x11804118, 0x11814FE8): every `dnr-v2b*` set does. In a stock-DNF image
  there is no free code here. Unlike regions A and B, it is inside a record the loader
  already loads, so code placed here needs no loader change.
- `dnr-v2b-nlms.toml` puts `lms_entry` (160 B since the 2026-12-05 register fix, 96 B
  before), `nlms_ktable` (64 B) and the NLMS kernel (1,600 B) at 0x11806B00–0x1180721F:
  **1,824 B** (`PLACED = 0x720` in `tests/golden/test_dnr_v2b_nlms.py`; the stock bytes
  are pinned by SHA-256 over 1,824 B) [verified]. The `ftdx101` and `ws7-menu-nlms` branches carry the same placement.
- **Left after NLMS: 0x11807220–0x1180779F, 1,408 B** (44 fetch packets; the start is
  32-byte aligned) [verified arithmetic]. The stock DNF init 0x11807240 and DNF 0x118072C0
  bodies lie in it; both are dead in v2b.
- The family's own switch table 0x1181EB14–0x1181EB23 points into this range (NOTES §7.4
  item 5); it is data reached only from 0x118072E0, which is dead too, so it does not
  constrain reuse [inferred].

**Region A (loaded, 0x1181EC00–0x11821FFF)** [verified (notes): `dsp/target/README.md`]:
192 B spare in the NLMS image (loaded code and constants end at 0x11821ABB, `wnr_buffers`
at 0x11821AC0), 768 B in the no-borrow image. WS11 D11.13 (open PR #239) proposes moving
`wnr_buffers` (1,152 B) into the DNF RAM to raise that.

**Region B and the stock DNF RAM (NOLOAD)** [verified from the pinned `.layout` files]:

| layout | region B spare | stock DNF RAM spare |
|---|---|---|
| `dnr_v2b_noborrow` | 792 B (0x11837CE8–0x11837FFF) | not used by the image; 15,480 B usable once the three calls are redirected (they are) |
| `dnr_v2b` (borrow: `wnr` at 0x11822000–0x1182384F) | **7,016 B** (0x11836498–0x11837FFF) | **9,256 B** (0x11823850–0x11825C77) |
| `dnr_v2b_nlms` (no-borrow + NLMS) | 780 B (0x11837CF4–0x11837FFF) | as no-borrow: 15,480 B unused |
| `dnr_v2b_canary` | 784 B | all reserved for the canary |

There is no built borrow + NLMS layout. In one, `wnr` (with the NLMS scratch at its start)
would move to 0x11822000 and region B would keep `dnf` (1,232 B) and 20 B of flags,
leaving about 7,000 B [inferred, not built].

**What this means for the decoder** (WS5 estimates ≈ 2.5–3.5 KB of code and constants and
≈ 1.2–1.8 KB of state, `cw_decode.md` §3.2) [inferred]:

- With NLMS, neither region A (192 B) nor the dead DNF code (1,472 B) holds the whole
  decoder. The remainder could hold a part of it (the Morse table and the classifier),
  with the filters elsewhere.
- **State fits today** in the stock DNF RAM of the NLMS (no-borrow) image, which that image
  does not use at all, or in region B of the borrow layout.
- **Code** needs either loaded bytes in the DNF RAM (the loaded record at 0x1181EAC4 grown
  through 0x11822000, contiguous with region A, which only works when nothing else sits at
  0x11822000, i.e. the no-borrow layouts) or more region-A space (D11.13). Both need the
  loader to accept a longer record and the canary bench run to clear the DNF RAM; both are
  [unverified] and are WS6's placement decision (plan C3).

## 4. DSP parameter IDs for the decoder (proposed allocation)

Free IDs before this note: 0x73–0x79, 0x7E, 0x7F (NOTES §12.5; 0x7A–0x7D are v2b's, #84).
No branch or open PR claims any of them; issue #195 suggests 0x78/0x79 for WS7's `YP`
as an example only. Allocation, recorded in the registry in NOTES §12.6:

| ID | field | name | direction | gate (patched DSP) | meaning |
|---|---|---|---|---|---|
| **0x73** | 0x118320F2 | `C` decoder control | MAIN → DSP write; read back with query 0xF3 | open | bits 0–1 BW step, bit 2 on, bit 3 AFC on, bits 4–7 threshold offset (WS5's proposal; final bit layout is WS6/WS7's) |
| **0x74** | 0x118320F4 | `Q` text out | query **0xF4**, DSP → MAIN | **closed** | lo = ASCII character (0 = none), hi = sequence number |
| **0x75** | 0x118320F6 | `A` acknowledge | MAIN → DSP write | open | the sequence number MAIN has taken; the DSP then publishes the next character |

Checks and reasons:

- 0x73–0x75 are not gated at start-up, have no start-up default, and no MVKL/MVKH pair
  forms their fields [verified, `param_link_check.py`]. A stock DSP drops writes to them
  (still acknowledged with 0x06) and answers 0xF3 and 0xF4 with 0x00 0x00, so either half
  can be installed alone and 0xF3 detects a patched DSP (§12.5 trick).
- The DSP needs no new reply code: every query other than 0xA1, 0xA5 and 0xF0 returns
  `field(id & 0x7F)` (NOTES §12.2) [verified]. 0xF3 and 0xF4 are not special on the DSP.
- Keep **0x74's gate closed**, so that no MAIN write can overwrite the text slot; the
  decoder writes the field directly. Open 0x73 and 0x75 in the `params_v2b`-style
  start-up wrapper, next to 0x7A–0x7D.
- The fields sit just above 0x118320F0 (ID 0x72, noise blanker). The highest base the
  stock code forms in the array is 0x118320EE (ID 0x71), read at offset 0 only [inferred,
  NOTES §12.5].
- 0x76–0x79, 0x7E and 0x7F stay free (0x78/0x79 suggested for `YP` in #195).
- **For WS7 (C4):** the reply's first byte (lo) must never be 0x15, which makes MAIN
  restart (WS3). An ASCII character (0x20–0x7E) or 0 is safe, but WS5's idea of a "WPM
  report" in lo is not: 21 WPM is 0x15. Encode such a report so that lo stays in
  0x20–0x7E. MAIN's dequeue classifies only 0xA1/0xA2/0xA5/0xF0 as queries, so 0xF4 needs
  the 0x56A2 and 0x69EC hooks of F0.7 (`cw_decode.md` §3.3) [verified (notes)].

## 5. Open

| item | how to settle |
|---|---|
| Meaning of the count tested at 0x1180EAC4, hence of the flag 0x11832FF8 | static: model the loop 0x1180E928–0x1180E9D0 (or run the zero-in in WS10's emulator on a synthetic tone) |
| What MAIN does with the 0xA2 reply (handler 0x59F2) | static, WS3 |
| What the FTDX10 does with the high byte of its pitch ID | static, low priority |
| Whether the loader accepts a record grown into the DNF RAM | WS6 build, then bench (no-op/canary pattern) |
