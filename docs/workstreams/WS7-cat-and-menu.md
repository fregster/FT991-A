# WS7: CAT and menu, including opt-in extended TX

## Goal

Give users control of the new features:
- vendor CAT commands (live tuning from a PC, build identification);
- menu items;
- the **opt-in, default-off extended TX** item defined in `SAFETY.md`.

## Why

DSP improvements need a way for users to select them. CAT is also how WS9 tests the
radio automatically.

## Inputs

- WS3: MAIN map (D3.1–D3.6).
- `analysis/cat/commands.yaml` and its notes: documented commands, undocumented and
  dangerous commands, free code space.
- The official CAT manual (local docs).
- `SAFETY.md` (extended TX rules) and `docs/PROGRAM.md` Phase 4.

## Owns

`docs/cat/vendor-commands.md`, `main/` (H8SX C or assembly sources and host tests),
`patches/cat-*/`, `patches/menu-*/`, `patches/ext-tx/`.

## Depends on

- D7.1: the CAT catalogue only (can start now).
- Everything else: WS3 and WS1.

## Deliverables

| ID | Deliverable | Gate |
|---|---|---|
| D7.1 | **ADR: vendor CAT namespace and grammar.** Codes clear of every documented and undocumented command. Yaesu-style grammar (`XX P1…;`). First commands: build/patch-set ID query; DNR mode, level and (for tuning) raw-parameter get/set; extended-TX state read. | ADR accepted by the maintainer. A collision test runs against the catalogue. |
| D7.2 | **H8SX toolchain spike** (binutils h8300 `-msx`, or GCC h8300-elf) plus a minimal "build ID" CAT command patch placed in free flash (WS3 D3.6). | The patch builds reproducibly. The handler is host-tested (parser and formatter in portable C). Bench test by the human. |
| D7.3 | **DNR v2 CAT controls**, wired to the WS4/WS6 parameters. | WS9 conformance suite (new commands plus the stock regression set). |
| D7.4 | **Menu items** for DNR v2 mode and any tuning exposed to users. | Values persist across a power cycle (bench). The default equals stock behaviour. |
| D7.5 | **Extended TX (opt-in)**: patches the stock selection to "region allows wide limits **or** menu flag set". Off by default and stored in EEPROM, with a confirmation step, an on-screen indicator and CAT read-back. | Golden test: flag off gives limits identical to stock. Bench: off is identical to stock; on gives the documented ranges. |
| D7.6 | **SWR PROTECT curve and host model** (plan `docs/plans/swr-and-cw-decode.md`) P1 (ADR 0013): table generator in `src/ft991a/`, dynamics model. | 100 % branch and mutation gates; property tests (monotone, continuous at 4:1, 5–100 W); envelope model tests. |
| D7.7 | **SWR PROTECT MAIN patch set** (plan `docs/plans/swr-and-cw-decode.md`) P2–P3: `patches/swr-protect/`, menu item (default ON), `YS` read, `SAFETY.md` section. | OFF identical to stock (golden); interpreter tests against D7.6; needs WS3 D3.7. |
| D7.8 | **`YW` sweep command design** (plan `docs/plans/swr-and-cw-decode.md`) W2 (ADR 0012): prepare/start token, paging, dead man (500 ms), stop forms; registry **transmits** column. | Registry PR; conformance cases written. |
| D7.9 | **MAIN SWR sweep** (plan `docs/plans/swr-and-cw-decode.md`) W3: `patches/swr-sweep/` meeting all twelve ADR 0012 controls and the D7.7 cap. | No `YW` gives stock (golden); interpreter test per control. |
| D7.10 | **CW decoder MAIN text path** (plan `docs/plans/swr-and-cw-decode.md`) C4: query/reply hooks, poller, ring, `YC` read, menu items CW DECODE and CW DEC BW. | Off is stock; poll/ack tests against a model DSP; no 0x15 first byte possible. |
| D7.11 | **CW header ticker** (plan `docs/plans/swr-and-cw-decode.md`) C5: decoded text in the 12-character header field, VFO mode (WS8 reviews against the layouts). | Interpreter test of frame bytes; TFT draw path unchanged. |

## Approach notes

- Parsers and formatters in portable C with host tests. Keep the H8SX glue minimal.
- Never expose commands WS3 flags as dangerous (calibration or alignment).

## Risks and open questions

- Interaction with existing PC software (logging programs, WSJT-X): vendor commands must
  never change the answers to existing commands.

## Status

- D7.2 prerequisite: `ft991a build` places new MAIN bytes in unused flash (`[[section]]`
  on MAIN, `MainFirmware.add_section`). Merged in #46.
- D7.1: ADR 0006 (vendor CAT namespace and grammar) **accepted** by the maintainer
  (2026-12-02). Registry `docs/cat/vendor-commands.md`, collision test
  `tests/test_vendor_commands.py`. Six newer CAT manuals checked: no H\*, W\* or Y\* codes.
- Shared menu extension (`patches/menu-ext/`): switch wrappers, name hook, run-time item
  count and a slot table for items 154–160, no Yaesu table copied; no visible change on
  its own (interpreter golden test). Registry: item 154 extended TX, 155–157 reserved for
  WS8 (`analysis/main/menu.md` §7). PR #67.
- `menu-ext` slot table extended to 16 slots (items 154–169) for the DNR/DNF items (#84).
  Merged in #91.
- D7.2 build-ID command `YI`: merged in #52. D7.5 part 1 (extended TX, MAIN core): merged
  in #55.
- D7.5 part 2: `patches/ext-tx/ext-tx-menu.toml`, menu item 154 `EXT TX` on `menu-ext`.
  OFF → `+` → `SURE? TURN -` → `-` → ON; any step from ON turns it off; `EX154` reads
  0/1 and refuses every set. The armed state never persists (edit exit, menu close and
  the start-up load clear it). While on, MAIN sets bit 0 of frame 0x21 byte 0x52 for WS8's
  label (issue #53). Bench procedure `docs/bench/ext-tx.md` (dummy load only, clone
  note). Golden test over all 256 flag values. Waiting for WS8's TFT label and the bench
  run; no release without WS8's TFT label (maintainer's release condition).
- Menu items 158 SCOPE LAYOUT and 159 DISPLAY STYLE for WS8 (issue #81):
  `patches/menu-display/`, setting byte 0xFFB46C, sent in frame 0x21 byte 0x52 bits 1–3.
  PR #86.
- Items 160 DNR RESPONSE, 161 DNF SPEED and 162 DNR ALGORITHM and the MAIN→DSP IDs 0x7A
  (mode class), 0x7B, 0x7C, 0x7D for WS6's DNR v2b (issue #84): `patches/menu-dsp/`, PR
  #94.
- Next: D7.3 (YN/YL/YP) and D7.4.
