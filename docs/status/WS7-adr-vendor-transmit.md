# WS7: ADR 0012, vendor commands that transmit

- In review: ADR 0012 (proposed), which amends ADR 0006 so that a registry-marked vendor
  command may key the transmitter under twelve controls. Its first user is the SWR sweep.
  Maintainer decisions so far: no menu arming (a two-step prepare/start instead), and a
  10 W ceiling limited by the SWR PROTECT curve (ADR 0013).
- Open: the dead-man poll interval (500 ms or longer).
- Next: once accepted, add a **transmits** column to `docs/cat/vendor-commands.md` and
  register the sweep command.
