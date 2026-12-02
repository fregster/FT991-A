# ADR 0006: Vendor CAT namespace and grammar

- Status: accepted (2026-12-02, maintainer)
- Date: 2026-12-02

## Context

The project adds CAT commands that stock firmware does not have: build identification,
control of the new noise reduction, live parameter tuning from a PC, and read-back of the
opt-in extended-TX setting (`SAFETY.md`). They share one wire with every existing PC
program (loggers, WSJT-X, rig-control libraries), so they must never change the answer to
an existing command, and they must not collide with a code Yaesu uses now or is likely to
use.

What the firmware and the manuals show:

- **FT-991A MAIN V02-07** has 113 codes in its dispatch table: the 91 documented
  commands of CAT manual 1711-D, 15 stubs that answer `?;` and 7 undocumented real
  handlers, 5 of them service commands that are deny-listed (`analysis/cat/NOTES.md`,
  `analysis/main/cat_dispatch.md`). No code starts with H, W or Y.
- **FTDX10 MAIN V01-15** has 126 codes in its firmware table. None starts with H, W or Y
  (`cat_dispatch.md` §6).
- **The current CAT manuals of the newer radios** were checked on 2026-12-02. They were
  read statically and not committed. Five came from the product pages on yaesu.com; the
  FTDX5000 manual is no longer there, so it came from a third-party archive. The command
  list table was extracted and cross-checked against each manual's per-command pages.
  Every two-letter token in the full text was also searched.

  | radio | manual | codes | H\*, W\*, Y\* codes |
  |---|---|---|---|
  | FTDX101MP/D | CAT Operation Reference Manual 2308-L | 105 | none |
  | FT-710 | CAT Operation Reference Manual 2306-C | 92 | none |
  | FTX-1 | CAT Operation Reference Manual 2508-C | 90 | none |
  | FTDX10 | CAT Operation Reference Manual 2308-F | 102 | none |
  | FT-891 | CAT Operation Reference Book 1909-C | 89 | none |
  | FTDX5000 | CAT Operation Reference Book (2010) | 99 | none |

  The union over these six manuals is 119 codes. The first letters H, J, W and Y never
  occur. The only Y-word match in any text was an APRS symbol-table entry in the FTX-1
  manual, not a command. The manuals do not list service commands, so undocumented Y\* or
  W\* codes in other radios' firmware cannot be ruled out; the FTDX10 firmware table above
  is the one firmware cross-check.
- **The receive path accepts only upper-case letters** as the first code character, and
  upper-case letters (or, after `E`, the digits 0, 1, 8, 9) as the second. The test is
  the routine at 0x2533E (`cmp.b #0x41` / `cmp.b #0x5B`), called from the port-1
  receive ISR at 0x24F62. [verified] Lower-case codes never reach the dispatcher, so the
  manual's "case-insensitive" does not hold for this firmware.
- An unknown code answers `?;` (dispatcher 0x20340: no match → 0x203FA). [verified]

## Decision

### Namespace

1. Vendor commands use the **Y\*** prefix. **W\*** is the overflow once Y\* is full.
   **H\*** is left unused and unreserved.
2. A vendor code must be two upper-case letters, must not be in the FT-991A firmware
   table (documented, stub or undocumented), and must not be in any manual or firmware
   table listed above. `tests/test_vendor_commands.py` checks every code in the registry
   against all of these lists.
3. **The registry is `docs/cat/vendor-commands.md`**, owned by WS7. A workstream that
   needs a code (for example WS8 for an audio-spectrum feed) asks for one with an issue
   `[WS<N>→WS7] …`, and the code is added to the registry in a PR. A code is never
   reused for a different meaning; a retired code stays listed as retired.

### Grammar (Yaesu style)

The grammar follows the stock commands, so existing parsers and the WS9 CAT client need
nothing new:

- **Frame:** two code letters, then fixed-width ASCII parameters, then `;`. There are
  no spaces and no separators. Numbers are decimal, zero-padded to their full width.
  Raw values are upper-case hexadecimal of a fixed width.
- **Read:** the code alone (`YI;`), or the code plus an index for indexed values
  (`YP012;`). The answer repeats the code and the index and appends the value, then `;`.
- **Set:** the code plus the full parameter field. A successful set **gives no reply**,
  as stock sets do. Any error answers `?;`: an unknown code, the wrong length, a
  non-digit, an out-of-range value, a set on a read-only command, or a value this build
  does not support.
- **Auto-information:** vendor commands never emit unsolicited output, whatever `AI` is
  set to. A program that only listens sees exactly the stock traffic.
- **Ports:** vendor commands behave the same on both CAT ports. Answers go back to the
  port the command came from, through the stock answer routine 0x2040C.
- **Persistence:** a vendor value is saved only if the command's entry in the registry
  says so. Raw tuning values (`YP`) are RAM-only and return to the build's defaults at
  power-on.

### Safety and compatibility rules

- A vendor command never changes the answer to an existing command.
- No vendor command can:
  - key the transmitter;
  - change transmit limits or turn extended TX on;
  - read or write the radio's identity, calibration or configuration word;
  - reach any deny-listed service command.

  Extended TX is set only from the radio's menu, with its confirmation step (`SAFETY.md`).
- Every command that can be set can also be read.

### First commands

The full field definitions are in `docs/cat/vendor-commands.md`.

| code | function | forms | deliverable |
|---|---|---|---|
| `YI` | build / patch-set identification | read only: `YI;` → `YI P1P1 P2×8;` | D7.2 |
| `YN` | DNR engine selection (auto / LMS / Wiener) | set `YN P1;`, read `YN;` → `YN P1;` | D7.3 |
| `YL` | DNR level of the selected engine | set `YL P1P1;`, read `YL;` → `YL P1P1;` (provisional, fixed in D7.3) | D7.3 |
| `YP` | DNR raw parameter, for tuning only | set `YP P1×3 P2×8;`, read `YP P1×3;` → `YP P1×3 P2×8;` | D7.3 |
| `YX` | extended-TX state | read only: `YX;` → `YX P1;` (0 off, 1 on) | D7.5 |

### How codes enter the firmware (implementation note, not part of the decision)

The code string and the two handler tables are fixed-size, packed blocks
(`cat_dispatch.md` §6). The first vendor commands each take the slot of a stub. The
stubs used are those no newer radio uses: **BG, FK and KC**. Rewriting a slot's two
letters and its two table entries changes nothing visible for the old stub code: it
answered `?;` before, and as an unknown code it still answers `?;`. When more than three
commands exist, the tables are relocated to free flash instead (`cat_dispatch.md` §6).

## Consequences

- PC software can recognise a project build by sending `YI;`: a stock radio answers `?;`,
  and a project build answers with its identifier.
- Lower-case vendor codes do not work, because the stock receive path rejects them.
  Clients must send upper case, as they already must for stock commands on this firmware.
- New radios could start using Y\* or W\* codes. Adding their manuals to the collision
  test shows that the moment it happens.
- The registry is a second source of truth beside the firmware patch sets. D7.2 and later
  patch sets name their registry entry, and the WS9 conformance suite tests each entry on
  the radio.
