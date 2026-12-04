# SWR PROTECT for FT-991A MAIN: investigation

Static analysis of MAIN V02-07 (`analysis/main/out/stock.bin`, disassembly
`analysis/cat/out/main_v0207_h8sx.dis`), the knowledge base, WS7/WS8 worktree notes (read
only), and the operating manual. Nothing was executed, sent to a radio or flashed, and the
repository was not modified.

Tags:

- **verified**: I read the bytes or disassembly; addresses are given.
- **inferred**: strong reasoning.
- **unverified**: a guess, or not checked.

"KB" marks a claim taken from an existing note.

This complements `swr_scan.md` (same folder).

## TL;DR

- **Detection is cheap and already fast.**
  - FWD (0xFF24CF) is sampled **on every main-loop pass** (ADC 0x30A2C, called at 0x300A8).
  - The calibrated REF (0xFF2D80) is also recomputed on every pass (0x31214, called at
    0x300AC).
  - The stock SWR maths (0x310C0) and the high-SWR bits run every 10 ticks, about 10 ms
    [verified gate; 1 ms tick inferred, strong].
  - The protection can compute its own ratio on every pass, or reuse the 10-tick result.
- **There is one clean point for a temporary power cap, already used by stock for exactly
  this purpose.**
  - 0x31676 forces the drive to **10 W while the internal ATU or ATAS is tuning**
    [verified bytes `f8 0a`].
  - It has a single caller, `jsr @0x31676` at **0x31542**, inside the power-reference
    routine 0x3151E. That routine has a single caller, 0x312BE.
  - Redirecting that `jsr` to a helper that calls 0x31676 and then applies
    `min(r0l, cap_W)` caps the driven power. The stored setting and the RF PWR display stay
    untouched.
  - The result reaches the TX drive/ALC reference DAC values 0xFF2429/0xFF242B. These are
    sent by the serial-DAC update 0x31B3E on the next tick [inferred, strong].
- **Unkey point.**
  - The PTT arbiter's "while transmitting" checks (0x355C6–0x355F2) already end TX through
    the stock path 0x356CC for several conditions.
  - One more condition there gives a clean unkey.
  - Inhibit until PTT release: hook the TX-request permission call at 0x28324
    (`jsr 0x2844A`) so it returns "not permitted" while the trip latch is set.
- **No software SWR protection exists in stock MAIN.**
  - Every reader of the high-SWR bits is an indicator [verified census].
  - The manual describes no foldback.
  - Any hardware protection is unverifiable from firmware.
- **The SWR scale is consistent with a voltage-ratio detector:** q = 10·(SWR−1). Stock
  break points (q = 5, 10, 20) fall on SWR 1.5, 2 and 3, which matches the meter scale
  [verified maths; detector law inferred].
  - Under a power-ratio law the meter would read about 1.6 at a true 3:1, which is
    implausible for a factory meter.
  - The stock high-SWR bit (q ≥ 40) is then about **5:1**.
  - The manual's "HI-SWR above 3:1" is the **ATU's** criterion [inferred from manual
    context].
- **Storage.**
  - **0xFFB445 bits 0–6 have no absolute reference** [verified: all 9 references are
    bit 7], and the ROM default byte is 0 (ROM 0x74DB). That is more room than the
    0xFFB46D bits 5–7 another agent found, so CW decode keeps those.
  - Store the setting as an inverted bit ("1 = OFF"). Default ON then needs no ROM
    default change, and radios upgraded with zeros in that byte come up ON.
- **Budget.**
  - Code: about 0.5–1 KB.
  - Proposed flash: 0x40900–0x40BFF. The latest worktree registry ends at 0x408FF
    (`cat-dnr`).
  - RAM: 4 bytes at 0xFF2D9C–0xFF2D9F, unallocated per `menu.md` §7.3 and zeroed at
    start-up [KB verified].

## 1. Where MAIN measures SWR in normal TX, and how fast

| item | address | finding | tag |
|---|---|---|---|
| Main-loop stage | 0x300A4 | Every pass: 0x3236A (tick service + WDT kick), **0x30A2C (ADC: FWD = AN1 → 0xFF24CF, REF = AN0 → 0xFF24D0)**, **0x31214 (REF_cal → 0xFF2D80)** | verified call order |
| REF calibration | 0x31214–0x31258 | `0xFF2D80 = AN0 · cal / 128`. `cal` is chosen by band group 0xFF23D9 from 0xFFB2BF/C3/C7/CB/CF (6 groups) | verified |
| Tick flags | 0x3236A–0x3242A | Elapsed ticks (0xFF23F8 from ISR 0x3232A, vector 101) set 0xFF2007 bits: b3 ≥ 1 tick, b2 every 2, b1 every 5, b0 every 10 (sub-counters 0xFF23FB/FC/FD) | verified for b3/b2/b1 and the 10-count load at 0x32406; b0 by pattern |
| Tick period | — | 1 ms: the TOT reloads 6000 per minute on the 10-tick gate (KB `display_options.md` §8.1) | inferred, strong |
| Power/meter block | 0x300E0 | When 0xFF2008 b0 is clear: 0x31298 (power reference, every pass), then 0x30B48 (meter maths, internally gated by 0xFF2007 b0 = 10 ticks), then on b3 (≥ 1 tick): 0x2998C, 0x31698, **0x31B3E (serial-DAC update)** | verified |
| Meter maths | 0x30B48 | Clears 0xFF200D b3/b4 (0x30B68/0x30B70). In TX (0xFF200B b7) **and** 0xFFFBA4 b2 (TX-enable output, see §5), calls **0x310C0**, which computes q and sets **0xFF200D b3** (this pass) and **b4** (5 consecutive passes, counter 0xFF242E, 0x311DC–0x3120A) | verified |
| HI-SWR readers | — | 0x311DC (counter), CAT RI (0x239D4), AI change copy (0x1EFE2, 0x1F5A4 → 0xFF2036 b7), TFT frame bit (0x2D010; OR-ed with 0xFF204E b3). **None of them changes power or TX** | verified census |

**Reaction time of a software protection** (to be measured on the bench):

| stage | time |
|---|---|
| detection on every pass, or every 10 ms with the stock result | + main-loop period (unknown; < 0.38 s WDT bound) |
| cap computed | the same pass (0x31298 runs every pass) |
| DAC written | at the next tick with b3 set (≤ about 1 ms) |
| serial-DAC transfer | µs–ms |
| analogue ALC loop settling | hardware, unverified |

- Trip at 200 ms equals about 20 stock passes.
- The main-loop period is the main unknown.

## 2. Power-control path

| step | address | finding | tag |
|---|---|---|---|
| Stored setting | 0x313B8 / 0x3140C | Per band group (0xFF2072 bits 0–2: HF 0xFFB345, 50 MHz 0xFFB348, 144 MHz 0xFFB34B, 430 MHz 0xFFB34E) × mode slot (+0 SSB, +1 AM, +2 other) | verified code; band mapping KB-inferred |
| TX MAX POWER cap | 0x31460 | `min(setting, 0xFFB40A..D[band])` (menus 137–140, do-not-touch for writes) | verified |
| Effective W | 0x3149E | 0x313B8 → 0x31460. Service mode (0xFF201D b7) uses fixed 20/40/50/100 instead | verified |
| Knob/CAT limits | 0x14528 + table 0x1457C | (min, max) pairs in W, variant chosen by 0xFF2005 b6–5. HF/50 MHz SSB 5–100, AM 5–40; V/U 5–50, AM 5–20. `PC` validates against these (0x230F8–0x23110) | verified (KB `scope_layouts.md` §7.9) |
| **Tuning override** | **0x31676** | If 0xFF204E b5 (ATAS tuning) or 0xFF2021 b7 (internal ATU tuning) → `r0l = 10` (W) | **verified** |
| Power → reference | 0x312BA → 0x3151E | 0x3151E calls 0x31676 at **0x31542**, then interpolates the alignment table (break points 5/10/20/50/100 W, per band group 0xFFB25B/0xFFB2A3) into **0xFF2429** and **0xFF242B** | verified code; meaning inferred |
| Per-band clamp | 0x3160E | Clamps 0xFF2429/0xFF242B to alignment maxima | verified |
| Output | 0x31B3E → 0x31F48 / 0x31F88 → 0x32002 | Change-driven writes to a bit-banged serial DAC (strobe on port 0xFFFF5B b2, shift routines 0x2B4xx). 0xFF2429 is channel 8; 0xFF242B is the next channel (special case when 0xFF23D7 = 0x12) | verified code; device identity **unverified** |
| MAIN DA1 | 0xFFFF69 | Written only by a phase-accumulator ISR with a sine table at 0x47D2: a tone generator, **not** power | verified |

**Best single cap point:** replace `5E 03 16 76` at **0x31542** with `jsr @helper`.

- The helper:

  ```
  jsr 0x31676
  if (cap_active && r0l > cap) r0l = cap
  rts
  ```

- It sees the effective W after the TX MAX POWER cap and the stock tune override, so all
  stock limits still apply. A cap can only lower the drive.
- The RF PWR display (0x2E050 path via 0x3140C) and the stored bytes never change.
- Alignment interpolation below 5 W exists (the `r2l < 5` branch at 0x31558), so MIN POWER
  can be 5 W, or lower if the bench shows the drive scales sensibly. Use 5 W first.
- Ramp: `cap = P_set − (P_set − P_min)·(ρ − ρ_start)/(ρ_trip − ρ_start)`, computed in ρ
  (integer percent), not in q.

## 3. Existing protection

| item | finding | tag |
|---|---|---|
| Software SWR foldback or inhibit in MAIN | **none.** Every high-SWR reader is an indicator (§1) | verified census |
| The ATU's own "HI-SWR > 3:1" | ATU refuses to memorise; icon. The manual (OM p. 63) gives this as the tuner's criterion, not a power reduction | manual; ATU logic not traced |
| ALC loop | MAIN reads ALC (0xFF24CC); the drive reference is a DAC (§2). Any reflected-power-into-ALC foldback would be analogue on the PA board | **unverified (hardware)** |
| PA temperature or fan | not measured by MAIN | KB verified absence |
| Other in-TX abort conditions in the arbiter | 0xFF2052 b0–2, 0xFF2053 b3 → 0x356CC; ATAS/ATU flags → 0x35692. The 0xFF2052/53 bits are set by a state machine around 0x36E9C–0x36F02 (C4FM/WIRES-X or recorder area, inferred), **not** PA protection | verified branches; roles inferred |
| Manual on high SWR | Only the ATU/HI-SWR icon text and spurious/TVI warnings; **no mention of automatic power reduction** | manual (text search: no "protect" or "reduce power" in that sense) |

**Conclusion:** the software feature would be the only firmware-visible protection. Any
hardware protection is real but unverifiable here. The ADR must call the software feature
a backstop.

## 4. The SWR scale

Code (0x310C0, verified):

1. `R = min(REF_cal, FWD − 1)`.
2. If FWD < 10 → q = 0. This is invalid, not a match.
3. `ρ = ⌊100·R/FWD⌋`.
4. `q = ⌊10·(100+ρ)/(100−ρ)⌋ − 10`.
5. If q ≥ 40 or the maths overflows: q = 90 and the bit 3 flag is set.

RM6/bar mapping (0x31146–0x311C6), q to 0–255:

| q range | mapping |
|---|---|
| < 5 | ×13 |
| 5–9 | 65 + 6·(q−5) |
| 10–19 | 95 + 3.5·(q−10) |
| ≥ 20 | 130 + 6.25·(q−20), saturating |

Thresholds (computed by `scripts/swr_thresholds.py`):

| SWR | voltage hypothesis (ρ = 100·\|Γ\|): ρ ≥ / q / RM6 | power hypothesis (ρ = 100·\|Γ\|²): ρ ≥ / q / RM6 |
|---|---|---|
| 1.5 | 20 / 5 / 65 | 4 / 0 / 0 |
| 2.0 | 34 / 10 / 95 | 12 / 2 / 26 |
| 3.0 | 50 / 20 / 130 | 25 / 6 / 71 |
| 5.0 | 67 / 40 / 255 | 45 / 16 / 116 |

- Under the power hypothesis the stock meter would read 1.0 / 1.2 / 1.6 / 2.5 for true
  1.5 / 2 / 3 / 5, and the high-SWR bit would fire at about 10:1.
- Voltage is therefore the likely law [inferred].
- `cal` scales REF linearly per band group, so it corrects gain but not the detector law.
- In raw counts: `AN0 = ρ·FWD·128/(100·cal)`.

**Implementation advice:** work in ρ, with integer maths from 0xFF24CF and 0xFF2D80, and
make the thresholds table-driven (ρ_start, ρ_trip). Do not use q or RM6, which saturate
and, above about 7:1, overflow `divxu.b` [inferred].

### Bench outline (maintainer only)

Use a dummy load and known resistive loads only.

- **Set-up:**
  - stable 13.8 V;
  - in-line wattmeter or reference SWR meter;
  - 50 Ω dummy load rated ≥ 100 W;
  - non-inductive resistive loads of 75 Ω (1.5:1), 100 Ω or 25 Ω (2:1), 150 Ω or
    16.7 Ω (3:1) and 250 Ω or 10 Ω (5:1), each rated for the test power. Low power only
    (5–10 W) into mismatches.
- **Calibrating the scale (stock firmware):**
  1. For each load, on 3–4 bands (3.5, 14, 28, 50 MHz), in FM at 5 W, key for ≤ 3 s.
  2. Read `RM5;` and `RM6;` over CAT, and note the panel SWR meter.
  3. Fit RM6 against the true SWR under both hypotheses; log FWD (RM5) at 5/10/25 W.
  4. Watch whether RI0 (high-SWR bit) asserts at 3:1 or 5:1.
- **Reaction time (patched image):**
  1. Use a test build that toggles a spare output, or uses the CAT `YI` read path, to
     timestamp the trip. Or use a scope on the RF sampler output: measure the delay from
     load switching (a coax relay from 50 Ω to 3:1) to power reduction and to unkey.
  2. Repeat in FM, AM, SSB voice and CW.
- **False-trip tests:**
  1. Key-up transients.
  2. ATU tuning: the protection must stay idle.
  3. SSB voice pauses (FWD < 10).
  4. Band change in RX, then key.
  5. Split across band groups.
- **Stuck-cap test:** after a trip or a ramp, release PTT and confirm full power on the
  next key into 50 Ω.

## 5. Hooks and interactions

- **Unkey:** in the arbiter's in-TX block (0x355A2–0x35624), replace the 8-byte
  `btst #0,@0xFF2052` at **0x355C6** (stock `6A 30 00 FF 20 52 73 00`) with
  `jsr helper; nop; nop`, keeping the following `bne 0x356CC`.
  - The helper returns Z = 0 if the stock bit is set **or** the trip latch is set.
  - This is the same `rts`-preserves-CCR trick as ext-tx (`tx_limits.md` §3).
  - The 0x356CC path is the stock "end TX" sequence: 0x37222, 0xFF2426 = 4, 0x37150, …
    [verified branch; sequence semantics inferred].
- **Inhibit until PTT release:** hook `jsr 0x2844A` at **0x28324** (TX request
  permission) with a helper that returns carry clear while the latch is set. Stock then
  drops the request (0x28340).
  - Do **not** hook 0x2834E or 0x28EBA.
  - Clear the latch in the main-loop stage once the radio is in RX (0xFF200B b7 clear)
    **and** no PTT source bit is set: 0xFF2012 b7/b6/b5/b4, 0xFF2013 b1, 0xFF2015 b1,
    0xFF202E b7 (from 0x3562A–0x35666) [bits verified; roles mostly inferred].
- **CAT TX:** on a trip, also clear 0xFF202E b7, as the stock PTT-conflict path does
  (0x35692). That way `TX;` and AI report RX and a PC does not keep requesting.
  `MX` (0xFF2012 b6) is latched by CAT, so the latch holds until `MX0` [verified bits].
- **VOX:** the VOX source re-requests on audio. The inhibit holds until VOX releases (hang
  time). That is the intended "until PTT release" semantics. Bench it.
- **ATU or ATAS tuning:** detect with 0xFF2021 b7 (internal ATU tuning) and 0xFF204E b5
  (ATAS), the same tests as 0x31676 and the meter force at 0x30C10.
  - Suspend the protection, keeping the cap at full, and reset the counters while either
    bit is set.
  - Stock already limits tuning to 10 W.
- **Settling window:** SWR is valid only while the TX-enable output **0xFFFBA4 b2** is set
  (0x30BA4 gate). That bit is set by 0x35B92 on the normal TX path and by the ATU
  sequencer (0x34900, 0x34AB2, 0x34CD0), and cleared at 0x35BA6 / 0x34838 [verified
  writes; role inferred].
  - Require b2 set for ≥ N ms (own counter, start N = 30 ms) and FWD ≥ 10 (maybe higher)
    before using a sample.
  - Stock T/R timings are not traced.
- **Invalid samples:** FWD < threshold, RX, b2 clear, or ATU tuning. These **hold** the
  current cap and counters; they never release them. The cap is released only on the
  TX→RX transition.
- **Mode behaviour:**

  | mode | behaviour |
  |---|---|
  | FM, AM | steady carrier; AM envelope varies but ρ is a ratio |
  | SSB, DATA | FWD follows modulation; pauses give invalid samples (held) |
  | CW | key-up gaps are invalid samples |

  Trip logic: "ρ ≥ ρ_trip in ≥ 80 % of valid samples over the last 200 ms, with ≥ k valid
  samples", so a voice syllable cannot trip alone.
- **Split:** the REF calibration and the cap follow the band group of the TX path
  (0xFF23D9 for cal, 0xFF2072 for power), which stock maintains [inferred]. Bench it
  with split across groups.
- **Extended TX:** the protection is independent and stays active. Outside the amateur
  bands, `cal` is extrapolated, so readings are less certain. Never relax it there.
- **Data PTT / rear jack:** one of the PTT source bits [inferred]. Same latch rule.

## 6. Settings storage

Candidates:

- **0xFFB445 bits 0–6.** No absolute reference [verified: 9 references at 0x173AE,
  0x17F64, 0x18A08, 0x1945E, 0x1A276, 0x1DD06, 0x1DD12, 0x1EA78, 0x2F8C2, all bit 7].
  ROM default 0 (0x74DB). Inside the 200-byte EEPROM-backed menu block. Indexed walks
  (0x150AC, 0x1522C, clone E0) are not excluded [inferred safe].
- **0xFFB46D bits 5–7.** Free per `menu.md` §7.3, but wanted by CW decode.

Proposal:

- **Phase 1:** menu item 163 **SWR PROTECT ON/OFF**, stored inverted at **0xFFB445 bit 0**
  (1 = OFF). Fixed thresholds: START ρ = 34 (2:1), TRIP ρ = 50 (3:1) held 200 ms, MIN 5 W.
  - Default ON, with is-default = bit clear.
  - Radios that update keep the zero in that EEPROM byte, so they come up ON.
  - Settings clones copy it.
  - A menu reset sets ON.
- **Phase 2 (configurable):** 0xFFB445 bits 1–6:
  - START: 2 bits {1.5, 1.8, 2.0, 2.5}, default code 0 = 2.0;
  - TRIP: 2 bits {2.5, 3.0, 4.0, 5.0}, default 0 = 3.0;
  - MIN: 2 bits {5, 10, 20 W}, default 0 = 5 W.

  Encode each so that 0 means the default. Items 164–165 (or one combined item).
- **CAT:** a read-only vendor command (for example `YS;` → state, last trip reason, last
  ρ) for logging, registered per ADR 0006. A set could be allowed for ON/OFF, since it
  only reduces TX. Decide in the ADR.
- Register the bits and items in `menu.md` §7.3 before building.

## 7. Code and RAM budget

- **Flash.** Allocated up to 0x408FF on current worktrees:
  - `menu-waterfall` 0x40200–0x405FF;
  - `rx-state-bits` 0x40600–0x406FF;
  - `cat-ext` 0x40700–0x407FF;
  - `cat-dnr` 0x40800–0x408FF.

  WS8 0x3E200–0x3EFFF and the WS7 rows below 0x40200 are avoided.

  **Proposed row: 0x40900–0x40BFF `swr-protect`.** Estimated content:
  - main-loop stage hook, chained like the 0x2793C pattern, so coordinate with other
    stage hooks;
  - three helpers (cap at 0x31542, unkey at 0x355C6, inhibit at 0x28324);
  - the ρ calculation;
  - ramp and trip state;
  - menu descriptor and cases.

  About 600–1000 bytes.
- **RAM.** 0xFF2D9C–0xFF2D9F (4 bytes, unallocated tail of the dirty bitmap, zeroed at
  start-up):

  | byte | use |
  |---|---|
  | 0 | cap W (0 = none) |
  | 1 | flags: latch, active, valid-run |
  | 2 | settle/valid counter |
  | 3 | over-trip counter |

  A sliding 200 ms window would need more. The candidate region 0xFF3800+ still needs the
  indirect-access audit (KB).
- **CPU.** O(1) per pass with one 16/8 divide. Negligible.

## 8. Draft ADR and SAFETY.md points

**ADR (for example "SWR PROTECT: software reflected-power backstop, default on"):**

- **Context:** stock MAIN has no software SWR foldback [verified]. The maintainer wants a
  backstop.
- **Decision:**
  - A default-ON menu item that **only ever reduces** drive or ends TX.
  - It never raises power above the stock path, and never writes the stored power,
    TX MAX POWER or calibration.
  - The cap is applied after all stock limits (single hook at 0x31542).
  - Release happens only at the TX→RX transition. The inhibit lasts until every PTT
    source is released.
- **Explicitly a change to stock TX behaviour by default.** The justification is safety.
  OFF restores stock exactly: the golden test proves that every helper is identical to
  stock when OFF.
- **Validity rules are mandatory:** ignore FWD < threshold, the settle window,
  TX-enable-off and ATU/ATAS tuning. Invalid samples hold state and never release.
- **Failure modes and mitigations:**

  | failure | mitigation |
  |---|---|
  | false trips (voice, transients, out-of-band cal) | majority window; user can turn it OFF |
  | missed trips (FWD below threshold at low power, a detector fault) | documented as a backstop only |
  | stuck cap or stuck inhibit (latch not cleared because a PTT bit stays set) | clear on every RX entry with all sources idle; bench test; power cycle clears RAM |
  | interaction with VOX, CAT `MX`, data PTT | bench test each source |
  | wrong band-group cal in split | bench test across groups |

- **No CAT command can disable it unless the ADR says so;** reading the state is
  allowed.
- **Gates:** golden tests (OFF = stock bytes and behaviour in an interpreter; helpers'
  CCR contracts), mutation tests on a host model of the state machine, and a WS9 bench
  procedure (§4 outline). It is not released without the bench reaction-time
  measurement.

**SAFETY.md section:**

- SWR PROTECT is a **software backstop, not a substitute** for a matched antenna, the
  ATU, or hardware protection, which is outside our view.
- It reduces power between about 2:1 and 3:1, and stops transmitting above about 3:1 held
  for about 0.2 s. Release PTT to try again.
- Readings below about 10 % of meter scale, in the first tens of ms after key-up, and
  during ATU tuning are ignored. A badly mismatched antenna can still see a short burst
  at full power.
- If power seems low or TX will not key, check the antenna. Turning SWR PROTECT off
  restores stock behaviour.
- It is on by default (a change from stock). Settings clones carry the state.
- Accuracy depends on factory alignment and on the band. The thresholds are approximate.

## Open items

- Main-loop period (bench).
- Detector law and the real thresholds: the 5:1 stock bit (bench §4).
- Key-up T/R timing in normal TX (WS3 trace of the TX sequencer).
- Exact roles of the PTT-source bits (WS3).
- External DAC identity and the channel roles of 0xFF2429/0xFF242B (inferred drive/ALC
  reference; bench by watching PO when the cap applies).
- Indexed walks over 0xFFB445 (WS3 confirmation).
- Coordination of main-loop stage hooks among patch sets.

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
