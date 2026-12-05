# `YW`: the SWR sweep command (design, WS7 D7.8)

- Status: design for review (D7.8, plan item W2). The MAIN patch is D7.9 (W3).
- Decisions it follows: [ADR 0006](../adr/0006-vendor-cat-namespace.md) (grammar),
  [ADR 0012](../adr/0012-vendor-commands-that-transmit.md) (the twelve controls),
  [ADR 0013](../adr/0013-swr-protect.md) (power cap and trip),
  [ADR 0014](../adr/0014-cat-client-keys-only-for-the-swr-scan.md) (the PC client),
  ADR 0015 (PR #268) (park on the minimum, the curve always
  applies, 512 B of RAM, bench conformance may send `YW`; maintainer, 2026-12-05).
- Evidence: `analysis/main/swr_scan.md` with its Corrections, and `analysis/main/f0_facts.md`,
  which wins where they disagree.
- Code: grammar, codes and conformance cases in `src/ft991a/cat/yw.py`; the host model in
  `src/ft991a/cat/yw_sim.py`; the bench entry point in `src/ft991a/cat/yw_bench.py`; tests in
  `tests/test_cat_yw.py`, `tests/test_cat_yw_sim.py`, `tests/test_cat_yw_bench.py` and
  `tests/test_vendor_transmits.py`. The registry entry is in
  [`vendor-commands.md`](vendor-commands.md#yw-swr-sweep-reserved-transmits).

## What it does

The host asks the radio to sweep a range of at most 1 MHz in at most 101 points. MAIN
keys once, at no more than 10 W of AM or FM carrier, steps the frequency itself, reads the
SWR meter at each point, and unkeys. The host polls while it runs and reads the results
point by point afterwards. A complete sweep leaves the VFO on the best match (ADR 0015 §1). Nothing is shown on the TFT beyond the stock TX display and the
meter, which is forced to SWR.

## Grammar

ADR 0006 style: two code letters, fixed-width decimal fields, `;`. No reply to a
successful set. `?;` for every error. No auto-information output.

| form | send | answer | kind |
|---|---|---|---|
| prepare | `YW1;` | `YW1tttt;`: token `0001`–`9999` | read (with an effect) |
| start | `YW2` token(4) start Hz(9) span Hz(7) points(3) mode(1) `;` | none | set |
| status | `YW;` | `YW` state(1) reason(2) measured(3) points(3) `;` | read |
| page | `YW3` index(3) `;` | `YW3` index(3) Hz(9) swr(3) po(3) flag(1) `;` | read |
| stop | `YW0;` | none, in every state | set |

Example, 14.100–14.200 MHz, 11 points, AM:

```
PC → YW1;                            radio → YW10471;
PC → YW2047101410000001000000115;    (no answer: keyed)
PC → YW;  every ≤ 500 ms             radio → YW200004011; … YW401011011;
PC → YW3000;                         radio → YW30000141000000711200;
```

- **Points:** point i is at start + i × span ÷ (points − 1), rounded down, so the last is
  at start + span. Span is from points − 1 Hz (1 Hz steps) up to 1 000 000 Hz.
- **Mode:** the `MD` code, `4` FM or `5` AM. Nothing else.
- **No power field.** The radio chooses the power (control 2).
- **State:** 0 idle, 1 prepared, 2 sweeping (keyed), 3 unkeying (waiting for receive,
  then restoring), 4 done, 5 stopped.
- **Reason:** the last refusal of a prepare or start, or why the last sweep ended. The
  table is in the registry entry. A refusal answers `?;` (ADR 0006); the host reads `YW;`
  to learn which reason it was.
- **Page:** the SWR field is the raw RM6-equivalent 000–255 **only** when the flag is 0
  (valid). For every other flag it is `999`, which no 0–255 decoder can turn into 1.0:1.
  PO is the raw RM5-equivalent, or `999` if none was taken. Flags: 0 valid, 1 low PO,
  2 over range, 3 no reading (the point timed out), 4 not reached. A page beyond the sweep,
  or before any sweep since power-on, answers `?;`.
- Longest frame: the start form, 28 characters; longest answer: a page, 23 characters.
  Both fit the 60-byte CAT buffers.

## State machine

```mermaid
stateDiagram-v2
  [*] --> Idle: power-on (RAM cleared)
  Idle --> Prepared: YW1; preconditions met (token)
  Prepared --> Idle: any other frame, either port (11)
  Prepared --> Idle: YW2 refused (10-35)
  Prepared --> Sweeping: YW2 with the token within 2 s
  Sweeping --> Unkeying: last point (01), or any stop (40-57)
  Unkeying --> Done: receive confirmed, restored (after 01)
  Unkeying --> Stopped: receive confirmed, restored
  Done --> Prepared: YW1;
  Stopped --> Prepared: YW1;
  Done --> Idle: power cycle
  Stopped --> Idle: power cycle
  Sweeping --> Idle: power cycle (receive)
```

Per point: retune through the stock frequency path; wait for the settle time after RF
enable or the retune; then sample every meter pass (10 ms) until two samples agree within
3 counts (valid), or PO stays low, or the 500 ms point timeout passes (flags 1 and 3). Two
invalid points in a row stop the sweep (55). Over range (RM6 255 or the high-SWR bit) is a
result, not an invalid reading; the SWR PROTECT trip (56) stops.

**After receive is confirmed** (ADR 0015 §1): mode and meter selection are restored (power
and split were never changed). The frequency goes to the valid point with the lowest SWR
if the sweep finished with at least one valid point; a tie goes to the point nearest the
original frequency, then to the lower one. A stopped sweep, or one with no valid point,
restores the original frequency. Every point passed the stock region check before keying,
so a parked frequency is always one the radio may transmit on.

## The twelve controls

Each row names the grammar, the D7.9 behaviour, and the host-model tests
(`tests/test_cat_yw_sim.py`, `test_<control>_…`) and conformance cases (`CONFORMANCE` in
`yw.py`) that show it.

| # | ADR 0012 control | grammar | D7.9 behaviour | model tests |
|---|---|---|---|---|
| 1 | Deliberate start, two-step | `YW1;` → token; `YW2` must echo it within 2 s, same port, nothing between; token used once; 0000 never issued | token and its time in RAM; cleared by any dispatched frame on either port, by its use, and at start-up | `test_1_*`, including a Hypothesis property: only a prepare answered and then echoed at once can start |
| 2 | ≤ 10 W, or the stored power if lower, never above the PROTECT curve (ADR 0015 §2: whether or not the SWR PROTECT menu is on); at the stock power path; stored setting unchanged | no power field; no refusal for PROTECT off | min(10 W, stored, curve cap) applied at the power routine 0x31542, the one that forces 10 W for ATU tuning [site verified, f0_facts §3]; D7.7 exposes the curve as a routine independent of the menu; the cap released at key-up. The model uses `ft991a.swr_protect.cap_watts` | `test_2_*` |
| 3 | Carrier mode the radio chooses; restored | mode field AM or FM only (22) | mode set **before** keying (a mode change while keyed blanks RF 100 ticks, f0_facts §2.3); restored with control 9 | `test_3_*` |
| 4 | Stock region table always; whole range before keying; refused, never clipped; stock band-edge check every step | 23; 24 (one LPF slot) | the sweep checks both ends against the **region** table itself, whatever extended TX selects (f0_facts §6.2); each step goes through the stock frequency path, so 0x35BFC's check still runs (57) | `test_4_*` |
| 5 | ≤ 1 MHz, ≤ 101 points, ≤ 60 s, per-point timeout, TOT ≤ 60 s | 20, 21 | session timer (45); 500 ms per point (flag 3); the TX TOT forced to at most 1 min while sweeping (46) | `test_5_*` |
| 6 | Dead man 500 ms | `YW;` from the session port | timer reset only by `YW;` on the session port; unkey on expiry (44) | `test_6_*` |
| 7 | Stop on anything | `YW0;`/`TX0;` (40); any other set, including `TX1;`, `MX1;`, a second prepare or start (41); a rejected frame (42) | hook on the dispatcher; events 50–57 from the arbiter, PLL, TX-enable, PROTECT; `TX1;`/`MX1;` answer `?;` until receive is confirmed | `test_7_*` |
| 8 | Never resumes | only a new pair starts | RAM-only state, zeroed by the start-up clear 0x98A (f0_facts §5.2) | `test_8_*` |
| 9 | Restore after receive is confirmed; park on the minimum (ADR 0015 §1) | state 3 until then | mode and meter selection restored only when the TX flag (0xFF200B b7) has cleared, never on a timeout; FA parked on the minimum after a complete sweep with a valid point, otherwise restored; split and power are never changed | `test_9_*` |
| 10 | Honest data | flag in every page; SWR `999` unless valid | PO threshold; over range by 255 or the high-SWR bit; two agreeing samples | `test_10_*`, `test_an_invalid_point_…` |
| 11 | Preconditions | prepare and start refused (30–35), checked at both | VFO mode, receiving, not scanning, tuner off and not tuning, split, RIT and XIT off | `test_11_*` |
| 12 | Visible | state 2 | the stock TX display; meter forced to SWR (`MS3`) | `test_a_full_sweep` |

The ADR's golden requirement "no transmit path without a valid pair, and every other CAT
command as stock" has a model-level form now (`test_1_no_transmission_…`, the Hypothesis
property, `test_every_stock_read_answers_as_stock_when_idle`). The firmware golden test is
D7.9's.

## Where the design is stricter than the ADR

- A frame the radio rejects (`?;`) also stops a sweep (42): line noise means the link is
  unhealthy.
- The range must stay inside one LPF slot (24): the LPF relays switch while keyed with no
  RF blanking (f0_facts §6.3).
- "Consecutive" invalid points is 2.

## Open points

The maintainer decided the D7.8 flags on 2026-12-05 (ADR 0015):

- **Park vs restore:** park on the minimum after a complete sweep (§1). Done in the grammar,
  the model and the tests.
- **SWR PROTECT off:** the curve always applies to the sweep; reason 36 is dropped and never
  reused (§2).
- **RAM:** 512 B in the project area from 0xFFB500 (§3). The sweep needs about 272 B: results
  101 × (SWR, PO) = 202 B, 3-bit flags 38 B, state and saved settings about 32 B.
- **Bench conformance:** the cases may be sent to a radio through one entry point,
  `ft991a.cat.yw_bench.run_yw_bench` (§4). It refuses to run unless it is given
  `docs/bench/swr-sweep.md` and that procedure's header says *Radio activity: transmit into
  a dummy load*. That procedure does not exist yet: D7.9 writes it (W4), so today the entry
  point cannot run against anything but a test procedure. `YW` frames go through
  `CatClient.send_yw`, which only that module calls (a test fails otherwise). Every other
  frame goes through the deny-list, so no case can send `TX1;`. The `CatClient.read` and
  `set` methods still refuse `YW`. Wiring it into the `ft991a cat` command line is left to
  WS9.

Moved to **WS3 D3.8** (ADR 0015, Follow-ups):

- whether stock writes the sweep's frequency, mode or meter changes to EEPROM, which decides
  what a power cut mid-sweep leaves (the model assumes no writes);
- a verified hook for "any front-panel action" (control 7). D7.9 does not ship without it.
  D7.9 also sees only frames that reach the dispatcher; the receive path drops lower-case
  codes before dispatch [verified, ADR 0006].

Still for D7.9 to settle:

1. **Session limit (control 5).** With 101 points and a 500 ms point timeout a sweep always
   ends before 60 s, so the session timer is a backstop. The stock TOT can only be set in
   whole minutes; the 60 s ceiling means D7.9 forces it to at most 1 min while sweeping.
2. **Retuning while keyed.** Stock refuses `FA` in TX, and `FB` in TX drops RF one pass
   later without the band-edge recheck (f0_facts §6.2). D7.9 must retune through the stock
   frequency path and check the region table **before** each step; if it does not, the stock
   exposure is one main-loop pass of carrier on a refused frequency.
3. **Which TX source the sweep uses.** The proposal is the CAT TX request (0xFF202E b7). The
   arbiter already clears it when another source keys [verified], which gives control 7's
   "another TX source" for free; `TX;` then answers 1 while sweeping. That the arbiter path
   is enough is **inferred**; D7.9 proves it with an interpreter test.
4. **The trip window.** The model trips as soon as rho reaches the trip level; D7.7's
   200 ms window applies in firmware.
5. **Provisional numbers** (bench B0): PO threshold 20, settle 100 ms after RF enable or a
   retune, agreement 3 counts, key-up 50 ms. The 4-digit token protects against noise and a
   misbehaving program, not against a hostile one.

## Bench (W4)

The conformance cases marked `keys` run only into a dummy load. Operator events (PTT, a
key, menu, band or mode change, PLL unlock, TX-enable, TOT), the cable pull for the dead
man, a power cycle mid-sweep (WS3 D3.8), parking on the minimum, and the power reading at each cap (control 2) are
bench procedure steps for `docs/bench/swr-sweep.md`, written with D7.9.
