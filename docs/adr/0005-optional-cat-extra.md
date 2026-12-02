# ADR 0005: pyserial as an optional `cat` extra for the CAT client

- Status: accepted (2026-12-02, maintainer)
- Date: 2026-12-02

## Context

WS9 D9.2 adds a host CAT client and a conformance suite (`src/ft991a/cat/`). The suite
checks the radio's answers to the documented CAT commands, and records stock answers so
that a modified firmware can be diffed against them. To reach the radio it needs a serial
port: the FT-991A's USB Enhanced COM port (a CP2105 bridge) or the rear RS-232 jack.

ADR 0002 says the runtime is **standard library only**, so that the package has a small
supply-chain surface. The standard library has no portable serial-port API. `termios`
covers POSIX only, and Windows (where the maintainer runs the official updaters) would need
hand-written Win32 calls through `ctypes`.

Options considered:

1. **Write our own serial layer** (`termios` on POSIX, `ctypes` + Win32 on Windows). This
   keeps the runtime stdlib-only, but adds a few hundred lines of platform code that CI
   can only partly test (no serial hardware on the runners) and that would be our own
   unreviewed driver shim.
2. **pyserial as a required runtime dependency.** Every user would install it, including
   those who only build images and never use CAT. Rejected.
3. **pyserial as an optional extra, `ft991a[cat]`**, used only by the CAT client's serial
   adapter.

## Decision

Option 3.

- **pyserial** (BSD-3-Clause, on the dependency-review allowlist) is declared under
  `[project.optional-dependencies] cat`. `pip install ft991a` and plain `uv sync` do not
  install it. The maintainer runs `uv sync --extra cat` on the PC that talks to the radio.
- **The core stays stdlib-only.** Firmware parsing, patching, building and the guard never
  import pyserial or the CAT package. An import-linter contract enforces the layering:
  `ft991a.cat` is an independent sibling of `ft991a.cli` and `ft991a.guard` in the top
  layer. It may use the lower layers (for example `ft991a.errors`), but nothing below it,
  and neither of its siblings, may import it.
- **pyserial is reached only through one adapter** in `ft991a.cat`. The adapter loads it
  lazily, when a real port is opened, so `import ft991a.cat` works without the extra. The
  rest of the CAT package talks to a small byte-channel interface. That interface has two
  implementations: the serial adapter and a **simulated radio**. The conformance suite is
  tested 100 % against the simulated radio, in CI, on every platform. The adapter is
  tested with a fake `serial` module; only the human maintainer ever opens a real port
  (CLAUDE.md rule 3).
- **The deny-list lives in the transport layer.** Every frame passes through it, whichever
  channel is used (see `src/ft991a/cat/` and `analysis/cat/NOTES.md` §3). It is not
  configurable, so no caller of the package's API can bypass it.
- **Supply chain.** The extra is in `uv.lock`, so it is pinned and hashed like everything
  else. The CI audit job exports `--all-extras`, so pip-audit covers pyserial. Dependabot
  already watches the `uv` ecosystem. pyserial is not a network library; the
  "no network or subprocess" import contract is unchanged.
- ADR 0002's "standard library only at runtime" now reads: *the core runtime is standard
  library only; an optional extra may add a dependency when an ADR approves it.*

## Consequences

- Users who never touch CAT are unaffected: same install, same dependency set.
- pyserial's last release (3.5) dates from 2020. It is mature and widely used (hamlib's
  Python users, flrig tools and most ham-radio scripts), but it is slow-moving. If it
  becomes unmaintained or vulnerable, option 1 can replace the adapter without touching
  the suite, because the suite depends only on the byte-channel interface.
- CI never exercises a real serial port. Behaviour that depends on the operating system
  (driver names, RTS/DTR on open, CP2105 quirks) is covered by the bench procedures
  (`docs/bench/README.md`, `docs/bench/smoke-test.md`), not by tests.
- **Decision for the maintainer:** accept this ADR (pyserial as an optional extra), or ask
  for option 1. Until it is accepted, the CAT package still works and is fully tested
  against the simulated radio; only `--port` on a real radio needs the extra.
