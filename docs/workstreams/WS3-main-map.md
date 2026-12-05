# WS3: FT-991A MAIN map

## Goal

Produce a verified map of the FT-991A MAIN CPU firmware (Renesas H8SX, V02.07): the
MAIN↔DSP parameter path, the menu system, the CAT dispatcher, settings storage, the
transmit-limit selection and usable free flash. These are the prerequisites for every
menu or CAT feature.

## Why

WS7 (CAT, menu, extended TX) and WS8 (scope) patch MAIN. Users will control DNR v2 from
the radio, so WS4 and WS6 also need the DNR control path.

## Inputs

- `analysis/main/NOTES.md`; `ft991a extract` of the official `AH067_V0207.SFL`.
- **Rosetta stone:** the FTDX10 MAIN is also H8SX (`analysis/ftdx10/NOTES.md`), with
  menu and CAT code for a related parameter set.
- The CAT catalogue and dispatch-table findings in `analysis/cat/` (once merged), and the
  official CAT manual (local docs).
- The third-party TX-unlock diff: the branches at 0x284F0 and 0x28502, the limit table
  at 0x28552, and the region byte read from 0xFF2005.

## Owns

`analysis/main/`, `re/symbols/main.toml` (once D1.4 exists).

## Depends on

Nothing for D3.1–D3.6. Symbols need WS1 D1.4.

## Deliverables

| ID | Deliverable | Gate |
|---|---|---|
| D3.1 | **MAIN→DSP link and parameter block.** Find the transport (serial, HPI or other), the message format and the parameter-block layout. Trace the DNR level end to end: front panel → settings → DSP `0x11832096`. | Verified at three points. |
| D3.2 | **Menu system.** EX menu table structure (numbering, ranges, defaults, display strings, storage), and how to add or extend an item. | One existing item fully traced; the steps to add an item are written down. |
| D3.3 | **CAT dispatcher.** Table, handler calling conventions and the answer formatter, reconciled with `analysis/cat/commands.yaml`. Confirm the free code space. | Every documented command is mapped to a handler; undocumented ones are listed, with dangerous ones flagged. |
| D3.4 | **Settings storage.** EEPROM layout, write paths, free space and wear considerations. | Layout table; free bytes identified with evidence. |
| D3.5 | **Transmit-limit logic.** Where the region byte (0xFF2005) comes from, every limit table, and how the selection works. Enough for WS7 to implement "wide limits allowed **or** menu flag set". | Verified. The golden test pins today's stock selection behaviour. |
| D3.6 | **Code placement.** Confirm that 0x3D808–0x5FFFF is unused and safe for new code: not read, and not scanned by any boot or self-test outside the header checksum. Document the compiler's calling convention, the interrupt context and any watchdog constraints. | Evidence written down; WS7 can place a test routine with confidence. |
| D3.7 | **SWR and CW static facts** (plan `docs/plans/swr-and-cw-decode.md`) F0.1–F0.7: accesses to 0xFFB445 and what reset/clone write there; PTT-source bits and key-up timing; DAC channel roles; the main-loop stage-hook chaining convention; one RAM audit of 0xFF3800+ sized for the sweep and the CW ring; `FT3` + `FB` while keyed and filter/relay switching; the MAIN reply ISR 0x69EC for a new DSP query type. | Notes merged; every fact a patch relies on tagged verified. |
| D3.8 | **SWR sweep follow-ups** (ADR 0015): whether stock writes frequency, mode or meter changes to EEPROM during a sweep (what a power cycle mid-sweep leaves); and a verified hook for any front-panel action (key, dial, touch) for ADR 0012 control 7. | Notes merged, tagged verified; D7.9 does not ship without the front-panel hook. |

## Approach notes

- Use the FTDX10 MAIN to name structures quickly: the same vendor and compiler, with
  similar menu and CAT designs.
- Keep the third-party TX-unlock analysis to understanding the selection logic only.

## Risks and open questions

- MAIN may answer some CAT commands by asking the DSP or the TFT. Note the round trips.

## Status

- **D3.1 done** (this PR): `analysis/main/dsp_link.md`. MAIN↔DSP is a 38400-baud UART
  (MAIN SCI2 ↔ DSP UART0) carrying 3-byte `id, lo, hi` writes into a halfword array at
  0x1183200C; DNR level = ID 0x45 → 0x11832096, traced from the front panel and CAT `RL`.
- **D3.3 done** (PR stacked on D3.1): `analysis/main/cat_dispatch.md`. All 91 documented
  commands map to handlers; 15 stubs and 7 undocumented handlers, with SP/JP/ZZ/E0/E8
  deny-listed; handler contract, answer routing per port; Y\*/W\*/H\* also unused on FTDX10.
- **D3.6 done** (PR stacked on D3.3): `analysis/main/code_placement.md`. Flash
  0x3D815–0x5FFFF is unreferenced and not self-tested (new code at 0x3E000); HEW calling
  convention; WDT in interval mode, kicked once per main-loop pass; hook at 0x2793C.
  Open: exact WDT period, stack depth.
- **D3.2 done** (PR stacked on D3.6): `analysis/main/menu.md`. No descriptor table: name
  records + seven 153-way switches + ROM default image; menu block 0xFFB3A6–0xFFB46D ↔
  EEPROM 0x1BB. Item 116 (scope span) traced: 5/10/20 kHz blocked only by three clamps.
  Steps to add item 154 written down.
- **D3.5 done** (PR stacked on D3.2): `analysis/main/tx_limits.md`. Selector 0x284C2: bit 7 /
  bit 3 of 0xFF2005 select wide tables A/B, else the region table; patch points 0x284E8 and
  0x284FA for the opt-in flag. Pins in `scripts/tx_limits.py`; the production golden test
  for D7.5 is requested from WS1/WS7 (WS3 does not own `tests/`).
- **D3.4 partial** (PR stacked on D3.5): `analysis/main/eeprom.md`. 32 KiB SPI memory,
  very probably FRAM (no write polling); driver and fixed-address block map; power-fail
  save. New settings go in menu-block spare bits. Open: computed-address arrays (channels),
  so raw gaps are not yet proven free.
- Blocked/open across WS3: symbols file (`re/symbols/main.toml`) waits for WS1 D1.4; the
  D3.5 golden test is requested from WS1 (issue #17); DSP-side link facts with WS2 (issue #8).
