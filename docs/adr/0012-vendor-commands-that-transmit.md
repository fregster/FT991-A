# ADR 0012: Vendor commands that transmit (amends ADR 0006)

- Status: proposed
- Date: 2026-12-04
- Amends: ADR 0006, "Safety and compatibility rules", first bullet of "No vendor command
  can". The rest of ADR 0006 is unchanged.

## Context

ADR 0006 says no vendor CAT command can key the transmitter. That rule was written before
any feature needed it. The SWR scan (an antenna-analyser sweep) now does.

Keying over CAT is not new. Stock `TX1;`/`TX0;`, and RTS/DTR on the USB ports, already
key the radio, and WSJT-X, fldigi and loggers rely on them every day. A PC can already run
a sweep with stock commands (unkey, `FA`, key, read `RM6;`, unkey), but stock refuses `FA`
while transmitting, so every point costs two T/R relay operations and about 0.3–0.6 s.
A sweep run inside MAIN can hold one transmission and step the frequency, which is
faster and kinder to the relays. (Source: the WS3 SWR-scan investigation; the
`analysis/main/` note carrying its evidence lands separately.)

There is one real difference from stock keying. With `TX1;` the radio transmits on the
frequency, mode and power the user set. A firmware sweep transmits on frequencies **the
firmware chooses**, and changes them while keyed. That needs controls stock keying does
not.

Two facts from the investigation shape the controls:

- Stock MAIN has **no software SWR protection**. Every reader of the high-SWR bits only
  drives an indicator [verified]. Whether the hardware folds back power is not visible
  from firmware.
- When forward power is below 10 ADC counts, or the radio is receiving, the stock SWR
  value is 0, which reads as 1.0:1 [verified]. A sweep must never show that as a good
  match.

## Decision

The first bullet of ADR 0006's list is replaced by:

> A vendor command may key the transmitter **only** if its registry entry is marked
> **transmits**, and it meets every control in ADR 0012. No other vendor command can key
> the transmitter.

A vendor equivalent of `TX1;` is not allowed. Stock already provides it, and a vendor
command must add a capability, not a second way to key.

### Controls every transmitting vendor command must meet

1. **Deliberate start, no menu arming.** The command needs no menu item (maintainer,
   2026-12-04). To stop line noise or a misbehaving program starting it by accident, a
   start is two-step: a "prepare" form returns a one-time token, and the "start" form
   must echo that token within 2 s. Anything else between them cancels the prepare.
2. **Low, fixed power.** The command transmits at no more than 10 W, or the stored power
   setting if that is lower, and never more than the SWR protection curve allows at the
   measured SWR (ADR 0013). It applies the cap at the stock power path, the
   routine that already forces 10 W while the ATU tunes. It never changes the stored
   setting.
3. **A carrier mode the radio chooses.** For the sweep this is AM or FM carrier. The mode
   is restored afterwards.
4. **Stock limits, always.** Every frequency the command transmits on must be inside the
   **stock** region transmit table, even when extended TX is on. The whole range is
   checked before keying; a range that crosses a limit is refused (`?;`), never clipped.
   The stock band-edge check still runs on every step.
5. **Bounded.** The sweep has at most 1 MHz span and at most 101 points. A session lasts
   no more than 60 s. Each point has its own timeout, and the stock TOT applies with a
   60 s ceiling whatever the user's TOT setting.
6. **Dead man.** The host must poll (a read of the command's state) at least every
   500 ms. If it stops, because the cable is unplugged, the program crashed or the PC
   slept, the radio unkeys.
7. **Stop on anything.** The command unkeys at once on any of these:
   - `TX0;`, a stop form of the command, PTT, a key or a front-panel action;
   - a menu, band or mode change;
   - any CAT set command other than its own stop;
   - another TX source asking (the stock PTT arbiter rules);
   - PLL unlock, or a TX-enable output that drops;
   - an invalid meter reading on consecutive points;
   - SWR above the trip level (ADR 0013 provides the level).
8. **Never resumes.** After a stop, a fault, a reset or a power cycle, the radio stays in
   receive. State is RAM-only. Nothing restarts a transmission except a new
   prepare/start pair from the host.
9. **Restore after receive is confirmed.** Frequency, mode, power, split and meter
   selection return to what they were, and only once the radio is confirmed back in
   receive. A timeout alone is not taken as confirmation.
10. **Honest data.** A point whose forward power is invalid is reported as invalid,
    never as 1.0:1. Values over the meter's range are reported as "over range".
11. **Preconditions.** The command refuses (`?;`) unless the radio is in VFO mode,
    receiving, not scanning, the internal ATU is off or bypassed, and split, RIT and
    XIT are off.
12. **Visible.** The radio shows transmit as usual, and the meter is forced to SWR while
    the sweep runs.

### Still forbidden for every vendor command

Unchanged from ADR 0006: changing transmit limits, turning extended TX on, reading or
writing identity, calibration or the configuration word, and reaching deny-listed
service commands.

### Tests and release

- A golden test shows that no transmit path is reachable without a valid
  prepare/start pair, and that every other CAT command behaves as stock.
- Each control above has a host-model test, through the WS9 CAT simulator, before the
  firmware patch is written.
- A dummy-load bench procedure (`docs/bench/`) covers every stop condition, the dead man,
  restore, and power-cycle behaviour. No release without a PASS log (ADR 0008).
- `SAFETY.md` gains a section for the SWR scan before it ships, in the same PR as the
  command.

## Consequences

- An on-radio SWR sweep (tiers B and C of the investigation) is now allowed, behind a
  two-step start and twelve controls.
- The PC-only sweep with stock commands (tier A) needs no ADR and stays available; it
  should apply the same data rules (item 10) on the PC side.
- WS7's registry (`docs/cat/vendor-commands.md`) gains a **transmits** column. Its tests
  check that only marked commands reach a keying path.
- Each new transmitting command needs its own registry entry and review against these
  controls. A command that needs to break one needs a new ADR.

## Decisions taken with this ADR (maintainer, 2026-12-04)

- **No menu arming:** the sweep is available without a menu item; control 1 is a
  two-step start instead.
- **Power:** a 10 W ceiling, further limited by the SWR PROTECT curve (ADR 0013), which
  drops it to 5 W above about 6:1.

## Open questions for the maintainer

1. Dead-man interval: 500 ms, or longer (for example 1 s) to suit slower host programs?
