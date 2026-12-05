# SWR scan (antenna-analyser sweep) on the FT-991A: feasibility investigation

Static analysis of MAIN V02-07 (`analysis/main/out/stock.bin`, disassembly
`analysis/cat/out/main_v0207_h8sx.dis`) plus the existing knowledge base and the official
manuals (operating manual, CAT manual 1711-D). Nothing was executed, nothing was sent to a
radio, and the repository was not modified. Tags: **verified** = I read the bytes or the
disassembly myself (addresses given); **inferred** = strong reasoning; **unverified** = guess
or not checked. "KB" means a claim taken from an existing project note, with that note's tag.

## Executive summary

**It is feasible.** The best route is in stages, and the first stage needs no firmware patch.

- **Tier A (PC side, stock CAT): possible today, with zero patching, but only as a
  key-per-point sweep.**
  - Stock MAIN exposes a TX-only SWR reading over CAT (`RM6;`). In transmit it recomputes
    SWR on demand from the latest FWD/REF samples [verified 0x30D3A → 0x310C0].
  - Stock **refuses `FA` (VFO-A set) while transmitting** [verified: `FA` calls the shared
    TX/busy gate 0x35BDE at 0x218E2]. A PC script therefore has to unkey, retune, rekey and
    read for every point. That is about 0.3–0.6 s per point. A 101-point scan takes roughly
    0.5–1 minute and costs 101 T/R relay cycles.
  - That is acceptable for a first tool (21–31 points recommended) and makes a cheap
    reference against which later tiers can be checked.
  - One loophole needs a bench check before anyone relies on it: `FB` is **not** gated in
    TX [verified, see Q2].
- **Tier B (vendor CAT command that runs the sweep inside MAIN): technically the best
  data path, but it contradicts ADR 0006.** ADR 0006 says "No vendor command can key the
  transmitter". It needs a new ADR (superseding that clause for one narrowly defined
  command) and a SAFETY.md section. The engineering is moderate:
  - a main-loop state machine of about 1–2 KB in free flash;
  - about 300 bytes of RAM;
  - it reuses stock routines for the TX request, the TX permission check and the SWR maths.
- **Tier C (on-radio, results shown on the TFT): feasible but the most expensive.**
  - Meter values never cross the MAIN→TFT serial link today.
  - Frame 0x21 stops in transmit.
  - The 3 reserved bytes of frame 0x21 are already taken by WS8.
  - Results must therefore be sent *after* the sweep, over a new or multiplexed frame, and
    drawn in the scope area by a TFT patch (the WS8 layout engine).
- **A cheap intermediate, C0:** start the sweep from a menu item; during the sweep force
  the stock analogue meter to SWR, as the tuner already does; at the end, park the VFO on
  the minimum-SWR frequency and show it in the stock frequency display. No TFT patch is
  needed.

**Recommendation:**

1. Ship Tier A as a WS9 host-side tool first, using stock CAT only and a dummy-load bench
   procedure.
2. Use its data to calibrate and validate everything else.
3. Decide Tier B/C only after a new ADR on "firmware-initiated transmit".

## Findings per question

### Q1. Measurement path

| item | finding | tag |
|---|---|---|
| ADC | FWD = AN1 → 0xFF24CF; REF = AN0 → 0xFF24D0. Read directly on every pass of main-loop stage 0x300A4 (8-bit, top of the 10-bit result) | KB `display_options.md` §8.1, verified there |
| REF scaling | 0x31214–0x31258: `0xFF2D80 = AN0 × cal[band group] / 128`. The calibration byte comes from 0xFFB2BF/C3/C7/CB/CF, selected by band index 0xFF23D9 (6 groups) | **verified** |
| SWR maths | 0x310C0. REF is clamped below FWD; `ρ = 100·REF/FWD`; `q = 10·(100+ρ)/(100−ρ) − 10`. If **FWD < 10 counts, q = 0** (0x310E0). On overflow, or q ≥ 40, q = 0x5A and **bit 3 of 0xFF200D** is set (0x3110A) | **verified** |
| Meaning of q | If ρ is a voltage ratio, q = 10·(SWR − 1). The meter break points q = 5/10/20 then fall on SWR 1.5/2/3, which matches the panel scale. Under that reading the high-SWR bit is set at SWR ≥ 5.0. The manual says HI-SWR appears above about 3:1, and `display_options.md` says ≥ 4.0:1. **These three disagree.** The detector law and the per-band REF calibration decide which is right | maths verified; scale **inferred**; threshold **unverified (bench)** |
| RM6 value | 0xFF9769 = q mapped piecewise onto 0–255: 0 → 1.0, 65 → 1.5, 95 → 2.0, 130 → 3.0, 255 ≈ 5.0 (0x31146–0x311C6). This mapping does **not** use the band calibration table; the bar 0xFF24DB does | **verified** |
| RM6 quirk | For q > about 60 the segment `(q−20)·125/20` overflows `divxu.b`, so RM6 may be wrong above about 7:1. Treat 255, or RI0 = 1, as "≥ 5:1, invalid" | code verified; effect **inferred** |
| Low-power trap | FWD < 10 gives q = 0, so the reading is **SWR 1.0**. In receive, `RM6` returns 0 (0x30CBC: the RX switch maps index 6 to `mov.b #0,r1l` at 0x30D1A). **A sweep must never interpret 0 as 1.0:1** without also checking FWD (RM5) and the TX state | **verified** |
| Update rate | Meter maths every 10 ticks (0x30B48). SWR is computed in TX only when 0xFFFBA4 bit 2 is set (0x30BA4; meaning "PA/TX path ready" inferred). `RM6` in TX calls 0x310C0 directly and bypasses that bit, so a read straight after key-up can use stale or zero FWD | dispatch **verified**; tick = 1 ms KB-inferred |
| Same value as HI-SWR? | Yes. The HI-SWR bits come from the same 0x310C0 maths: bit 3 = this pass; bit 4 = 5 consecutive passes (counter 0xFF242E, 0x311DC–0x3120A). Both are cleared at the start of each meter pass (0x30B68). **Side effect:** each `RM6` call also runs 0x310C0, so fast polling advances the 5-pass counter (it only feeds indicators, see Q3) | **verified** |
| Resolution | ρ is in integer percent and q is an integer. SWR < about 1.1 reads 1.0; steps are about 0.1 SWR up to 2:1 and coarser above. FWD is 8-bit. Good enough for "where is the dip"; not lab-grade | **inferred** from the maths |

### Q2. TX control

| item | finding | tag |
|---|---|---|
| CAT `TX` | Handler 0x241BE. `TX1` sets **bit 7 of 0xFF202E**, `TX0` clears it. The read answers 1 if that bit is set, 2 if 0xFF200B bit 7 is set (transmitting from another source), else 0. So **0xFF200B bit 7 = "radio is transmitting"** | **verified** |
| CAT `MX` | 0x22C42. Sets or clears **bit 6 of 0xFF2012** | **verified** |
| PTT arbiter | 0x35600–0x35700 and 0x35310–0x353C0 test, in order: 0xFF2012 b7, 0xFF2013 b1, 0xFF2012 b6 (MOX), 0xFF2012 b5, 0xFF2015 b1, 0xFF2012 b4, then 0xFF202E b7 (CAT TX). If any earlier source is active, **the CAT TX bit is cleared** (0x35692, also 0x35680, 0x356F0). The meanings of the other bits (mic PTT, DATA PTT, tuner and so on) are not identified | code **verified**; bit roles **inferred** |
| TX request and permission | 0x282D6 sets the TX-request bit 3 of 0xFF2024. 0x28324 calls the band-edge check 0x2844A; on carry clear it drops the request (0x28340) | **verified** (matches `tx_limits.md`) |
| Retune in TX | `FA` calls gate **0x35BDE**, which refuses (`?;`) if 0xFF200B b7 (TX) or 0xFF2011 b4/b3 is set. The same gate is called by CAT BD, BU, CH, CO, DN, UP, KR, LM, RA and about 90 sites in 0x9AEE–0x14AC8 (front-panel key handlers, inferred). **Stock blocks VFO-A, band and step changes in TX** | gate and callers **verified**; dial path **inferred** |
| `FB` in TX | `FB` (0x21A2C) jumps to 0x218F0, **after** the gate, so a VFO-B set is accepted while transmitting. A frequency-update routine at 0x28DFA–0x28EEE re-runs the TX permission check (0x28EBA) when 0xFF2011 b5 ("TX permitted", set by 0x35BFC) is set, and restores the old TX frequency 0xFF23D0 if the new one is not allowed. That suggests stock expects TX-frequency changes during TX, for example in split. **Whether `FT3` (TX on VFO-B) + `FB` retunes the transmitter mid-carrier is unverified.** If it does, it would be a stock hold-TX sweep, and it would need a bench check that the band-edge recheck really holds | ungated path **verified**; recheck **verified bytes, interpretation inferred**; behaviour **unverified** |
| PLL lock | `UL` answers 0xFF200D b6. The arbiter tests it at 0x356AA and sets 0xFF2011 b4, which is part of the 0x35BDE gate | **verified** |
| Step cost | Synthesiser: the stock scope steps a synthesiser 201 times per sweep, at millisecond-scale dwell, so retuning is fast (KB) [inferred]. Filters and relays: LPF/BPF selection by band was **not traced** [unverified]. The T/R relay cycles on every key-up/key-down (Tier A). Keep a sweep inside one amateur band, which is also one TX-table range, to avoid LPF changes mid-sweep | mostly **unverified** |
| Mode and power | `MD` (AM or FM gives a steady carrier with no audio) and `PC` (005–100; AM carrier is limited to 25 W by the manual) are stock CAT sets. Neither handler calls 0x35BDE directly. Use the minimum, 5 W; the manual gives no lower setting. SQ9PD's 1 W is not reachable with stock `PC` | handlers **verified** (no direct gate call); AM limit from the manual; actual carrier power at PC005 **unverified** |
| Tuner | `AC000;` turns the tuner off. Tuner-on state is 0xFF2016 b0 and tuning in progress is 0xFF2021 b7 (AC handler 0x2097A; meter forced to SWR while tuning, KB) | **verified** read paths; bit names **inferred** |

### Q3. Protections

| protection | finding | stays active? | tag |
|---|---|---|---|
| TOT (menu 036) | 0x306DC on the 10-tick gate, 0xFF241C/0xFF241A. Off by default (10 min on the EU version) | yes, but useless for a 60 s sweep. The sweep needs its own session timeout | KB verified |
| HI-SWR | **No power foldback or TX inhibit in MAIN.** I checked all readers of 0xFF200D b3/b4: 0x311DC (counter), RI (0x239D4), the AI change copy (0x1EFE2/0x1F5A4 → 0xFF2036 b7), and the TFT frame (0x2D010). All are indicators only. Any protection is in hardware or the ALC loop | no software protection to rely on | readers **verified**; hardware **inferred** |
| Band edges | 0x2844A is checked on the TX request (0x28324) and on frequency updates while TX-permitted (0x28EBA) | yes, if the sweep retunes through the stock frequency routine. A patch that wrote the synthesiser directly would bypass it, so that is forbidden | **verified** call sites |
| Extended TX | The sweep inherits whichever table is active. With the SAFETY.md opt-in on, a sweep could transmit outside the amateur bands, where filters are not optimised | policy: allow sweeps only inside the **region (stock) table**, even with extended TX on (see Q6) | design |
| PA temperature and fan | Not measured by MAIN | hardware only | KB verified absence |
| PTT conflict | The arbiter clears CAT TX when another source keys | yes (useful interlock) | **verified** code |
| PLL unlock | Flag and arbiter as above | yes | **verified** / inferred |

### Q4. Display

1. **CAT-only (Tier A).** A PC script using stock commands `FA`, `MD`, `PC`, `AC`, `TX1`,
   `RM5`, `RM6`, `RI0` (high SWR), `UL` and `TX0`. The script must:
   - wait for `TX;` to answer 1 *and* RM5 (PO) to reach a threshold before reading RM6;
   - take at least two reads 10 ms or more apart and require them to agree;
   - mark a point INVALID when PO is below the threshold, RM6 is 255 or RI0 is 1.

   Per point: `TX0;` → poll `TX;` = 0 → `FA…;` → `TX1;` → settle about 100–200 ms → `RM5;`
   `RM6;` ×2 → `TX0;`. The bytes involved are trivial even at 4800 baud; the time goes into
   relay and PA settling. **Recommended for release 1.** It needs no ADR, since it uses
   stock CAT. It does need a bench procedure and a host-side safety design (Q6).
2. **Vendor CAT command (Tier B).**
   - Proposal: `YW` (W for "wobble"; Y\* namespace per ADR 0006; check against the
     registry). `YW P1 P2 P3;` would start a sweep: span code, points, power code. Reads
     would be status (`YW;` → state and error code) and a result page (`YWnnn;` → 10 points
     per answer).
   - CAT answers are limited by the 60-byte work buffer (0xFF8FF4), so page the results.
   - **Blocked by the ADR 0006 rule "No vendor command can key the transmitter".**
3. **On-radio display (Tier C).**
   - Frame 0x21 stops in transmit (KB `scope_layouts.md` §7.8).
   - Bytes 0x62–0x64 are owned by WS8 `scope-frame`.
   - Frame 0x21/`p` byte 0x52 bits 0–3 and 6 are allocated (`menu.md`); **bits 4, 5 and 7
     look free** [inferred from that table].
   - Options:
     - (a) a "sweep result" bit in 0x52 that reinterprets 0x62–0x64 as {page index, value,
       value} while the result view is open. About 51 change-driven frames, at most one per
       50 ticks, so 2.6 s or more after RX returns.
     - (b) a new frame ID. Both sides would change, and a stock TFT has a `while(1)` trap at
       0x0C01A568 for unknown IDs, so **a patched MAIN must never send it to a stock TFT**.
     - (c) analogue only: during the sweep MAIN forces the DA0 meter to SWR (as 0x30C10 does
       for the tuner), so the stock bar shows live SWR.
   - Drawing: the WS8 layout engine (`scope_layouts.md` §7), with a 101-point polyline in
     the scope rectangle. The TFT has 3.7 KB of verified-free pad (KB).
   - The scope's IRQ1 and ADC1 path is fed by the receiver detector, not by MAIN, so it
     cannot carry SWR [inferred].
4. **C0, no TFT change:** use 3(c) during the sweep, then park on the minimum-SWR
   frequency.

### Q5. Capacity

| resource | budget | tag |
|---|---|---|
| MAIN flash | 0x3E000–0x5FFFF is free (KB verified). Allocated so far: up to 0x401FF (`menu.md` table). **0x40200 and up (about 126 KB) is unallocated.** A sweep needs about 1–2 KB. Proposed row: 0x40200–0x40BFF | KB verified; allocation is a proposal |
| MAIN RAM | Results 101 × (SWR, PO) = 202 bytes, plus state and saved freq/mode/power/tuner, about 32 bytes. Candidate free RAM 0xFF3800–0xFF63B5 (KB, **inferred, indirect-access audit outstanding**); `menu.md` also lists small unallocated runs (for example 0xFF2D9C–9F) | inferred |
| Menu item | One slot (items 163–169 free by `menu.md` §7.3; check the registry) for "SWR SCAN" | inferred |
| CPU | A tick-driven state machine as a main-loop stage (hook pattern `code_placement.md` §5), O(1) per pass. No busy-waits: the WDT (about 0.38 s, inferred) restarts MAIN if a stage blocks | inferred |
| Serial to the TFT | 115200 8N2, about 10.5 kB/s; the limit is the one-frame-per-50-ticks scheduler, not bandwidth | KB inferred |
| CAT | 60-byte answer buffer, one answer per command | KB verified |
| TFT | 3.7 KB pad plus the WS8 layout engine budget | KB |

### Q6. Safety and policy

Hazards:

1. Unattended or long carrier: the PC or app crashes while `TX1` is held.
2. Transmitting into a bad load, which is the whole point of the tool. **There is no
   software high-SWR foldback in MAIN** [verified census].
3. Out-of-band or out-of-licence emission, especially with extended TX on, or through a
   frequency-change path that bypasses 0x2844A (the open `FB`-in-TX question).
4. Invalid data shown as a match: FWD below threshold or RX gives RM6 = 0, read as
   "1.0:1" [verified].
5. T/R relay wear (Tier A: 2 operations per point).
6. A tuner left on hides the antenna's SWR, and a tuner retuning mid-sweep confuses the
   data.
7. A PTT conflict, or a mic left live in AM modulating the carrier.
8. The radio state is not restored (mode, power, VFO), so the next voice TX happens at the
   wrong settings.
9. Quiet frequencies: a 101-point sweep across 1 MHz puts carriers on occupied channels.
   This is a regulatory and courtesy issue.

Required interlocks, for any tier (host or firmware):

- VFO mode only. No split, RIT, XIT or memory. Tuner off: refuse if it is on; never
  switch it silently.
- Minimum power (PC005) in AM or FM. Refuse if PC > 5 W cannot be guaranteed.
- Every point is checked with the stock permission routine. The sweep range must lie
  entirely in one **region-table** (stock) range, **even when extended TX is on**.
- Session timeout of 60 s or less. A per-point timeout. On a CAT link loss, MAIN
  (Tier B/C) unkeys after N ms without a host heartbeat. Tier A cannot enforce this on the
  radio side, which is a residual risk: recommend menu 036 TOT = 1 min during scans, and a
  host watchdog.
- Abort on any other PTT source, `TX0`, any key, band or mode change, PLL unlock, or
  HI-SWR held for N passes (optional abort; reporting it is mandatory).
- Never resume automatically. Restore state only after RX is confirmed
  (0xFF200B b7 clear).
- Every point carries a validity flag. Invalid points are never drawn or printed as SWR.

ADR (new; for example "0011 firmware-initiated transmit for measurement") would need to:

- carve a single exception out of ADR 0006 for one sweep command and/or menu item;
- list the interlocks above as mandatory;
- forbid direct synthesiser writes, so retuning must go through the stock frequency path
  with its permission recheck;
- state default-off and confirmation requirements, if any;
- require a bench gate (dummy load, wattmeter, spectrum check of key-up/key-down
  transients and of retune transients while keyed).

SAFETY.md addition would need to say:

- the feature transmits (low-power carriers);
- use only on frequencies you are licensed for, after checking they are clear;
- it is not a substitute for an antenna analyser;
- readings are coarse and uncalibrated (alignment-dependent);
- "INVALID" is not a good match;
- extended TX does not widen the sweep range.

## Staged plan and workstream mapping

| stage | content | WS | gate |
|---|---|---|---|
| S0 | WS3 follow-ups: (1) trace `FT3` + `FB` in TX, and whether the synthesiser and filters follow; (2) LPF/BPF switching points and relay timing; (3) the meaning of 0xFFFBA4 b2; (4) RAM indirect-access audit for 0xFF38xx; (5) settle the HI-SWR threshold maths (q ≥ 40) against the manual's 3:1 | WS3 | notes with tags |
| S1 (Tier A) | Host script in the WS9 CAT client: stock commands only, interlocks host-side, CSV plus plot; default 21 points; abort on any anomaly. A deny-list already covers the dangerous codes | WS9 (client), WS7 (registry note only) | bench procedure `swr-scan-host` (below); compare against a reference analyser or known loads (50 Ω, 2:1, 3:1) |
| S2 | ADR 00xx (firmware-initiated transmit), plus SAFETY.md text | coordinator / maintainer | maintainer approval |
| S3 (Tier B / C0) | MAIN state machine in a main-loop stage; a menu item (start, span, points) and/or the `YW` command; meter forced to SWR; park on the minimum; results paged over CAT | WS7 (menu/CAT), WS3 (review) | golden tests (stock bytes pinned; no-op when idle), mutation tests on the state machine host model, bench |
| S4 (Tier C) | Result transfer (0x52 bit plus paged 0x62–0x64, or a new frame paired with the TFT), and a plot in the scope area through the layout engine | WS8 | paired MAIN and TFT release (never a MAIN that sends unknown frames to a stock TFT); bench |
| S5 | Release bundle and user docs | WS9 | WS9 release checks |

## Open unknowns and what needs a bench procedure (for the maintainer; dummy load only)

1. **RM6 vs real SWR**, against known loads at 5 W AM on 3 or 4 bands. Settles the scale,
   the HI-SWR threshold (3, 4 or 5:1?) and FWD ≥ 10 counts at 5 W. [unverified]
2. **Settling after `TX1`**: the time until RM5 and RM6 are stable, and the effect of
   0xFFFBA4 b2. [unverified]
3. **`FT3` + `FB` while keyed** into a dummy load. Does the TX frequency move? Is the
   band-edge recheck honoured? Are there transients or a gap in the carrier? This is the
   key question for a stock hold-TX sweep. [unverified]
4. Relay clicks or LPF switches across a sweep inside one band; T/R relay cycle count
   tolerance (Tier A). [unverified]
5. Actual carrier power at PC005 in AM and FM per band. [unverified]
6. Does the CAT `TX1` carrier in AM carry mic audio? Disconnect or mute the mic, or check
   that the DATA/USB source is silent. [unverified]

## Risks

- **Policy:** Tier B/C need an ADR 0006 exception. Until then only Tier A is in scope.
- **Measurement quality:** the meter is coarse, the scale is inferred, and the
  alignment-dependent REF calibration varies by radio. It is a "find the dip" tool, not
  an analyser.
- **Tier A cannot enforce a radio-side timeout:** a host crash leaves `TX1` held until
  TOT, if TOT is enabled.
- **The `FB` ungated path** may be a latent stock behaviour that changes TX frequency in TX.
  If WS7 ever builds on it, the permission recheck must be verified first.
- **Tier C couples** MAIN and TFT releases (frame trap), like other WS8 items.

## What I could not verify

- Physical meanings of most PTT-source bits.
- The filter and relay switching code.
- The synthesiser lock time.
- The detector law behind ρ, and therefore the true SWR scale and the HI-SWR threshold.
- Whether the dial is blocked in TX: I only verified the key and CAT gate.
- Free RAM: indirect-access audit outstanding.
- Hardware SWR or temperature protection, which lies outside MAIN code.

All are listed above as WS3 follow-ups or bench steps.

## Corrections (WS3 D3.7, PR #252, `analysis/main/f0_facts.md`)

Later static work corrected some statements above. Where they disagree, `f0_facts.md`
wins:

- **0x28324 is not the TX-request permission call.** It checks a repeater-offset
  frequency. The SWR PROTECT inhibit hooks **0x35AE4** [verified].
- **0x3160E sets a 5 W floor, not a cap** [verified].
- **`FB` while keyed never reaches the 0x28EBA band-edge recheck.** 0x35BFC cuts RF about
  one main-loop pass later and does not restore the frequency [verified]. A stock "hold
  TX and retune with FT3 + FB" sweep is therefore not available.
- **0xFF3800–0xFF8FF3 is not free RAM.** It is the CAT port-1 clone and service buffer
  [verified]. Project RAM is proposed at 0xFFB500–0xFFB7FF [inferred], and SWR PROTECT
  state moves off 0xFF2D9C.
- **Default-ON storage (0xFFB445 bit 0, inverted) is safe.** Stock firmware writes only
  whole-byte copies, and the resets write 0 [verified].
