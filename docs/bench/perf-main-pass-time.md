# Bench procedure: MAIN super-loop pass time, measured passively on the DSP and TFT links

| field | value |
|---|---|
| ID | perf-main-pass-time |
| Version | 1 |
| Owner | WS10 D10.5 |
| Targets | none |
| Radio activity | receive only |
| Needs first | none |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**. Nothing is flashed and nothing is sent to the radio over CAT.

## Safety

**General.** Agents wrote this procedure; only the human maintainer runs it. Use a stable
13.8 V supply that can deliver at least 25 A. Stop at once if the radio gets hot, smells,
draws unusual current or behaves in a way you do not understand; stopping is always
allowed. Keep the official stock files and updaters, with their hashes checked, on the PC
before you start.

**Receive only.** Do not transmit at any point in this procedure. Turn VOX off, set TX
power to minimum, and close every PC program that can key the radio (logging, digital
modes, CAT tools) except the one the procedure names.

**Probing inside the radio.** This procedure clips logic-analyser probes onto two serial
links inside the radio. Switch the radio off **and disconnect the supply** before removing
a cover or attaching or moving a probe. Use an ESD strap. The probes only listen: use
high-impedance logic inputs (no pull-ups, no outputs enabled on those channels) and
connect the analyser ground to chassis ground only. Route the leads so that no cover
closes on them and nothing touches the PA or the supply wiring. If you are not
comfortable opening the radio, stop: steps 5.2 and 5.3 cannot be done without it, and the
result is then "not run".

## 1. Purpose

Measure how long one pass of the MAIN CPU's super-loop (0x278E8, 22 stages,
`analysis/main/code_placement.md` §5) takes on the stock radio, at rest and while the
operator turns knobs and changes mode. This is WS10 deliverable D10.5 (M1). The result
decides whether any further MAIN or TFT performance work is worth doing (decision rule in
section 8).

**Two ways to measure; only the passive one is ready.**

- **Pin toggle (not in this version).** The brief asks for the WS3 test hook to toggle a
  spare pin once per pass. The hook point is known: the last stage call at 0x2793C
  (`jsr @0x511C`) can be redirected to new code at 0x3E000, which does its work and then
  jumps to 0x511C (`code_placement.md` §5; the structure is verified, the patch is
  inferred). Two pieces are **missing**, so that variant is blocked:
  1. a MAIN port pin that is verified unused by the stock firmware **and** reachable on
     the board. None has been identified (no spare-pin analysis exists);
  2. a MAIN patch set that builds that hook. None exists yet. It would also conflict with
     `cat-build-id`, which already places its code at 0x3E000.

  Once both exist, a version 2 of this procedure adds a flash step and a pin capture.
- **Passive link timing (this version).** It runs on stock firmware, with probes on two
  existing serial links, so it changes nothing in the radio:
  - **MAIN → DSP**: MAIN SCI2 to DSP UART0, 38400 baud 8N1. Messages are 3 bytes
    (`id, value_lo, value_hi`) and the DSP answers `06`. MAIN keeps at most one message
    in flight. Its main-loop routine 0x5602 copies the next message out of a 100-entry
    ring only when no reply is pending, and the RXI interrupt that receives the `06` only
    clears the in-flight flag (`analysis/main/dsp_link.md` §2) [verified].
    - So while the ring holds a backlog, the gap from the end of a `06` to the first byte
      of the next message ends at the next run of 0x5602. If 0x5602 runs once per pass,
      the largest gap in a long backlog approaches one pass time [inferred: that 0x5602 is
      called on every pass is not verified].
    - A mode or band change makes the apply routine 0x27966 call about 25 parameter
      senders at once (`dsp_link.md` §3, step 4), which gives that backlog.
  - **MAIN → TFT**: SCI5, 115200 8N2. Frames end in an 8-bit sum and are sent only when
    their content changes (`analysis/tft/NOTES.md`) [verified]. The spacing of frames
    during a continuous dial turn gives a second, rougher view of how often MAIN gets
    round to sending [inferred].

**What the pass time is expected to contain** (`analysis/perf/NOTES.md` §7):

- **A/D busy-wait, every pass.** The second stage 0x300A4 calls 0x30A2C on every pass,
  and that routine spins on the A/D end flag [verified code].
  - Normally it does 3 channels × 2 conversions (6 conversions).
  - When bit 1 of 0xFF2007 is set, it does up to 38 conversions.
  - The conversion time is unverified.
  - *Histogram signature:* a fixed floor under every pass. If bit 1 of 0xFF2007 is set
    in some states, there is a second, higher floor, so the minimum gap is **bimodal**
    and the two modes differ by about 32 conversion times.
- **Synthesiser bit-bang, per scope-sweep step.** 0x2A2B0 sends 12 bytes bit by bit with
  the delay loop 0x2B592. It is reached from 0x2C18C and 0x2C23A in the sweep code
  [verified call sites], at about 7k states per call [inferred; CPU clock unverified].
  - *Histogram signature:* an extra component of a few hundred µs that is present only
    while the scope sweep runs. It disappears in step 5.3 when the scope is stopped.

## 2. Images under test

none. The radio runs stock firmware throughout (MAIN V02.07, DSP V01.12, TFT V02.00).
Record the version screen in the log.

## 3. Equipment and setup

- FT-991A, stock firmware, on a stable 13.8 V supply. A 50 Ω termination on the HF/50 MHz
  antenna socket (and on the VHF/UHF socket if it is separate in your setup).
- A logic analyser with at least 4 channels, ≥ 2 MS/s per channel, 3.3 V-compatible
  high-impedance inputs, and UART decoders (for example sigrok/PulseView or the vendor's
  software). Capture memory of at least 60 s at 2 MS/s.
- Probe points for the four signals below. **Their location on the boards is
  unverified**: find them from the FT-991A service manual (MAIN CPU SCI2 and SCI5 TxD/RxD,
  or the inter-board connectors carrying them), and record what you used.

  | channel | signal | settings for the decoder |
  |---|---|---|
  | 0 | MAIN SCI2 TxD (MAIN → DSP) | 38400 baud, 8N1 |
  | 1 | DSP UART0 TxD (DSP → MAIN, the `06` replies) | 38400 baud, 8N1 |
  | 2 | MAIN SCI5 TxD (MAIN → TFT) | 115200 baud, 8N2 |
  | 3 | spare, or the TFT → MAIN line if you want it | 115200 baud, 8N2 |

- Radio settings held fixed:

  | setting | value |
  |---|---|
  | starting mode and frequency | USB, 14.200 MHz |
  | DNR, NB, DNF, NOTCH, CONTOUR, APF | off |
  | scope | on, span 100 kHz (step 5.3 also turns it off) |
  | AF gain | low |
  | USB cable | disconnected, or connected with no program open (no CAT at all) |

## 4. Before you start

1. Read the **Probing inside the radio** block in Safety. Radio off and supply
   disconnected before any cover comes off.
2. Fit the probes (section 3), close the radio as far as the leads allow, reconnect the
   supply and switch on.
3. Check that the decoders show sensible traffic: a mode change (front panel) gives a
   burst of 3-byte messages on channel 0, each answered by `06` on channel 1. The display
   updating gives frames on channel 2. If channel 0 shows no burst on a mode change, the
   probe is on the wrong line: stop and recheck.
4. Record the version screen (hold [A=B] and [A/B], press [POWER]).

## 5. Steps

### 5.1 At rest

1. Leave the radio receiving on 14.200 MHz, scope on, no input. Capture 30 s.
   **Expect:** little or no DSP-link traffic; TFT frames only when something on the
   display changes.
   **Record:** message and frame counts per channel, the capture file name.

### 5.2 Mode-change bursts (the pass-time measurement)

1. Start a 60 s capture. Every 5 s, change mode on the front panel in the cycle USB → CW →
   AM → FM → USB (about 12 changes).
2. In the decoded trace, for each burst on channel 0, list for every message after the
   first: **gap = start of its first byte − end of the previous `06` on channel 1**.
   Also list **ack = start of `06` − end of the message's third byte** (the DSP's reply
   latency).
   **Expect:** bursts of tens of messages per mode change. Gaps vary from close to 0 up
   to a maximum that is roughly one pass time.
   **Record:** the number of bursts and gaps; min, median, 95th percentile and max gap;
   the same for ack; a histogram of gaps (bin 100 µs).
3. Repeat with band changes (front panel [BAND]: 14 → 7 → 21 → 14 MHz, every 5 s).
   **Record:** the same quantities.

### 5.3 Scope off (bit-bang component)

1. Turn the scope sweep off (front-panel scope control; record how). Repeat step 5.2.1.
   **Expect:** if the synthesiser bit-bang is a large part of the pass, the max and the
   upper percentiles of the gap fall by a few hundred µs. The floor (A/D) stays.
   **Record:** the same quantities as 5.2, and the difference from 5.2.
2. Turn the scope back on.

### 5.4 Dial turn (TFT view)

1. Start a 30 s capture. Turn the main dial steadily, about one turn per second, for 20 s.
   **Expect:** a stream of frames on channel 2.
   **Record:** frames per second, and min, median and max spacing between frame starts.
   Note any spacing above 50 ms.
2. Repeat with the MULTI knob changing the IF width (front panel).
   **Record:** the same, plus any DSP-link messages that the knob turn causes on
   channel 0 and their gaps (as in 5.2).

## 6. Stop conditions

Stop, record the step, and go to section 7 if any of these happen:

- The radio behaves differently after the probes are fitted (no receive, display errors,
  resets). A probe may be loading a line.
- The analyser shows a line that does not idle high or decodes only framing errors: wrong
  line or wrong level; do not keep probing blindly.
- Anything gets hot, or a lead is near the PA or the supply wiring.
- The radio transmits for any reason.
- Anything makes you unsure whether the radio is safe. Stopping is always allowed.

## 7. Rollback

Nothing is flashed, so there is no firmware rollback (not applicable). To return the
radio to its normal state: switch off, disconnect the supply, remove the probes, refit
the covers, reconnect and check that it receives normally (`smoke-test` section 5, receive
part only, no CAT).

## 8. Results log

Copy `logs/TEMPLATE.md` to `docs/bench/logs/perf-main-pass-time-<YYYY-MM-DD>.md`, fill in
its common header, and paste this below it. Keep the analyser captures off the
repository unless the maintainer decides otherwise; list their names and SHA-256.

```
Probe points used (connector / pin / test point, from the service manual):
  ch0 MAIN→DSP: …   ch1 DSP→MAIN: …   ch2 MAIN→TFT: …   ch3: …
Analyser and sample rate:

| step | bursts / frames | gap or spacing min | median | p95 | max | ack median | ack max |
|---|---|---|---|---|---|---|---|
| 5.1 at rest | | — | — | — | — | | |
| 5.2 mode changes | | | | | | | |
| 5.2 band changes | | | | | | | |
| 5.3 scope off, mode changes | | | | | | | |
| 5.4 dial turn (TFT frames) | | | | | | — | — |
| 5.4 MULTI width (TFT frames) | | | | | | | |
| 5.4 MULTI width (DSP messages) | | | | | | | |

Gap histogram 5.2 (100 µs bins), bimodal floor seen: yes/no (modes at … µs)
Max gap 5.2 minus 5.3: … µs
Stop condition hit (where): none / …
Captures (file, SHA-256):
Notes:
```

**Decision rule (D10.5).** Take *T* as the largest gap seen in step 5.2 (mode and band
changes together). That is the passive estimate of the worst MAIN pass time under load.

- *T* ≤ 5 ms **and** the dial-turn frame spacing in 5.4 never exceeds 50 ms: no further
  MAIN or TFT pass-time work. M2 (A/D) and M3 (bit-bang) stay unselected.
- 5 ms < *T* ≤ 20 ms: worth a look only for the component the histogram points to.
  - If the 5.2 − 5.3 difference is most of *T*, propose M3 (bit-bang).
  - If the floor is most of *T*, propose M2 (A/D busy-wait).
  - Write either up as a new WS10 deliverable for the maintainer to select. Nothing is
    started automatically.
- *T* > 20 ms, or any dial-turn spacing above 100 ms: MAIN responsiveness is a real
  user-visible limit. Build the pin-toggle variant (version 2) to measure it directly
  before any change.

The thresholds are judgement calls, not derived limits: the watchdog is fed once per
pass and times out after about 0.38 s [unverified], and a dial update every 50 ms or
less looks smooth.
