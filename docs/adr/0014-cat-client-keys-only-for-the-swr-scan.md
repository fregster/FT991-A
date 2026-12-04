# ADR 0014: The CAT client keys the transmitter only for the tier A SWR scan

- Status: proposed (WS9 D9.5; for the maintainer to accept)
- Date: 2026-12-04
- Amends: ADR 0005, "The deny-list lives in the transport layer". The deny-list itself
  is unchanged.

## Context

The approved SWR plan (WS7 PR #232, deliverable W1) asks WS9 for a PC tool that sweeps
SWR with stock CAT commands: for each point, `FA` in receive, `TX1;`, read the meters,
`TX0;`. Stock refuses `FA` while transmitting, so the tool must key and unkey once per
point (WS3 SWR-scan note, PR #240).

ADR 0005 put a hard deny-list in the transport, and the deny-list refuses every `TX` set
except `TX0;`. ADR 0005 also says the deny-list "is not configurable, so no caller of the
package's API can bypass it". The plan says W1 needs no ADR, because it uses only stock
commands. Stock commands are not the issue; the client's own rule is. So the change is
recorded here rather than made silently.

Options considered:

1. **Make the deny-list configurable** (an "allow keying" flag). Rejected: any caller
   could then send any `TX`, `MX`, `AC` or `KY` frame, which is exactly what ADR 0005
   forbids.
2. **Send `TX1;` from the scan through the raw channel.** Rejected: it would bypass the
   transport, so frames would no longer all pass one checked path.
3. **One fixed keying method on the client.** `CatClient.key()` sends exactly `TX1;`
   and nothing else. It takes no parameters, so it cannot carry another frame. The
   deny-list keeps refusing `TX1;` through `set`.

## Decision

Option 3.

- `CatClient.key()` writes the constant `KEY_FRAME = "TX1;"` and checks for a `?;`
  rejection, like a set. It is the only transmit frame the package can send.
- **Only the tier A SWR scan (`src/ft991a/cat/swr_scan.py`) calls it**, and only inside
  the scan's guard. A test fails if any other module in `ft991a.cat` calls `.key()`, or
  if the scan calls it more than once in its source.
- The scan's guard carries the controls of ADR 0012 that a PC can carry:
  - preconditions checked by reads first, before anything changes: receiving, AI off,
    MOX off, no split, tuner off, not scanning, PLL locked, VFO mode, RIT/XIT and
    repeater shift off, and menu 036 TX TOT set to 1-3 minutes;
  - a band the user names, a range inside it (3 kHz in from the edges), a span of at
    most 1 MHz and at most 51 points;
  - AM or FM carrier at 5-10 W, both read back before the first key-up;
  - a 60 s session cap and a per-point timeout;
  - an abort on any unexpected answer, timeout, TX state change, or change of
    frequency, mode, power or VFO state;
  - `TX0;` on every exit path (`try`/`finally`, Ctrl-C, SIGTERM and the other stop
    signals, with further signals ignored during cleanup), and receive confirmed by
    `TX;` before frequency, mode and power are restored;
  - honest data: a point with low PO, or an over-range `RM6`, is invalid and has no
    SWR.
- The command-line entry needs an explicit `--i-have-a-dummy-load-or-antenna` flag.
- The tool is for the maintainer and for users who run it on their own radio. Agents
  never run it against a radio (CLAUDE.md rule 3); tests use the simulated radio.

## Consequences

- ADR 0005's sentence now reads: *no caller of the package's API can bypass the
  deny-list; the one exception is `CatClient.key()`, which sends only `TX1;` and is
  called only by the SWR scan (ADR 0014).*
- A PC tool cannot stop a carrier if the PC itself stops: a crash, a cable pulled or a
  PC asleep leaves `TX1` held. The radio's TX TOT is the only backstop, so the scan
  refuses to start unless menu 036 is 1-3 minutes. Bench B0 (`docs/bench/swr-scale.md`)
  checks how the radio behaves when the link drops while keyed.
- A future feature that wants to key from the PC needs its own ADR. It does not get to
  call `key()` because the scan does.
