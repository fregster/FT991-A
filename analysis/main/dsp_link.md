# FT-991A MAIN→DSP link and parameter block (WS3 D3.1)

Static analysis of MAIN V02-07 (decoded `AH067_V0207.SFL`, SHA-256 of the 512 KiB image
`65ac45c0…0a879a`) and DSP V01-12 (`AH067_V0112.dat`, flat L2 image from
`analysis/dsp/scripts/parse_dat.py`). Nothing was executed. Every claim is tagged
**verified** (read directly from bytes or code), **inferred** or **unverified**.

`scripts/dsp_link.py MAIN.bin [DSP_L2.bin]` re-checks every byte pattern this note relies
on and prints the parameter-ID table (§4). All 21 checks pass on the stock images.

## TL;DR

- **Transport: an asynchronous UART**, MAIN SCI2 ↔ DSP UART0, 38400 baud 8N1. Not HPI, not
  SPI. [verified both ends]
- **Message: 3 bytes `id, value_lo, value_hi`.** The DSP stores the little-endian value at
  **`0x1183200C + 2·id`** and answers `0x06` (ACK). [verified]
- The "parameter block" is therefore a **128-entry halfword array at 0x1183200C**, indexed by
  the message ID. The DNR level (DSP `0x11832096`) is **ID 0x45**. [verified]
- MAIN sends a parameter only when it changes (one shadow byte per sender), through a
  100-entry ring buffer drained one message at a time with ACK and timeout. [verified]
- **DNR level, end to end** [verified at four points]: front panel (MULTI knob item 0x10) or
  CAT `RL` → low nibble of settings byte `0xFF2070` (bit 4 = DNR on) → apply routine →
  sender `0x5E1C` sends ID 0x45 with value 0 (off) or 1–15 → DSP parser stores the value
  at `0x11832096` → `dnr_process()` reads it and clamps to 0..15 (`analysis/dsp/NOTES.md` §3).

## 1. Transport [verified]

| item | MAIN (H8SX) | DSP (C674x) |
|---|---|---|
| peripheral | SCI register block 0xFFFF60–0xFFFF66 (SMR, BRR, SCR, TDR, SSR, RDR, SCMR); ISRs on vectors 152 (ERI, 0x69CA), 153 (RXI, 0x69EC), 154 (TXI, 0x6980), which is SCI channel 2 by the H8SX/1650 vector numbering [vector numbers verified; channel name inferred] | UART0, 0x01C42000 (RBR/THR, IER +4, IIR +8, LSR +0x14, PWREMU +0x30), driver around 0x1180F100–0x1180F5C8 |
| init | 0x58AE: SCR=0, SMR=0x00 (async, 8 data bits, no parity, 1 stop, clock Pφ), BRR=0x11, SCR=0x20 (TE), SCMR=0xF2 | not traced (WS2) |
| rate | BRR 0x11 at Pφ = 22.1184 MHz = **38400 baud** (same BRR table as the CAT ports) | — |

Supporting evidence for the pairing:

- MAIN's **DSP firmware-update bridge** (0x6C54) pulses port pin 0xFFFF51 bit 3 in a fixed
  pattern (DSP reset or boot-mode line [inferred]). It then copies bytes both ways between
  SCI4 (CAT port 1) and this SCI until an error flag appears. The official DSP updater
  sends the `.dat` file unchanged over the USB "Enhanced COM port", so MAIN is a
  transparent pipe to the DSP's UART boot loader. [bridge verified; boot-loader role
  inferred]
- It follows that **CAT port 1 (SCI4) is the USB Enhanced COM port**. [inferred, strong]

## 2. Message protocol

### MAIN side [verified]

- **Enqueue** `0x5786(r0l = id, r1 = value)`: a ring of 100 three-byte entries at 0xFF2C37
  (count 0xFF2C35, read index 0xFF2C36). Each entry is `id, value_lo, value_hi`. When the
  ring is full the oldest entry is dropped.
- **Dequeue** at 0x5602, from the main loop: if no message is in flight (bit 5 of 0xFF2026),
  it copies the next entry to 0xFF2D69..6B. Then:
  - IDs 0xA1, 0xA2, 0xA5 and 0xF0 are **queries**: only the ID byte is written to TDR, and a
    2-byte reply is expected. The reply type is remembered in 0xFF2C25 (1, 3, 5, 6).
  - Every other ID is a **write**: TIE is set and the TXI ISR (0x6980) sends the 3 bytes.
- **Reply** (RXI ISR 0x69EC): for a write, `0x06` clears the in-flight flags. For a query,
  two bytes are collected (0xFF2D66/67) and routed by type: 0xA1 → running average in
  0xFF2C26, 0xA2 → handler 0x59F2, 0xA5 → 0xFF2C2B, 0xF0 → 0xFFB1F0/0xFFB1F1 and a
  "DSP ready" flag (bit 7 of 0xFF2026).
- **Timeout and retry** (0x5722): with no reply after 15 ticks of 0xFF23FA (0xFF2D64), the
  message is marked for retry (bit 6 of 0xFF2026). It is resent up to 3 times (counter
  0xFF2D63) and then dropped; the 0xF0 handshake is resent without limit. [verified code;
  tick period unknown]
- If the DSP is up (bit 7 of 0xFF2026), a reply is half received and its first byte is
  0x15, the timeout path jumps to 0x6C2. That code writes 0xA500 to the watchdog TCSR
  (0xFFFFA4) and falls into the reset entry, so **MAIN restarts itself**. [verified code;
  meaning of 0x15 (NAK?) inferred]
- The 0xF0 query is sent at start-up (0x5874). The `VE` CAT handler reads 0xFFB1F0/1, so the
  0xF0 reply is probably the DSP firmware version. [inferred]
- The A1/A2/A5 queries are periodic (each has its own tick counter, e.g. 0x5960 every 30
  ticks). They are probably meter or level readings. [inferred]

### DSP side [verified]

The receive routine at 0x1180EB24 keeps its state at 0x11832008: state byte, then the ID
(+1), value_lo (+2) and value_hi (+3). Once a complete 3-byte write has arrived it computes
`0x11832008 + 4 + 2·(id & 0x7F)` (0x1180EBC8 `addah`) and stores `(hi << 8) | lo` there
(0x1180EBD4 `sth`). It then calls the UART send routine 0x1180F2E0 with 6 (ACK). Other
paths in the same routine handle 0xA1, 0xA5 and 0xF0, and IDs with bit 7 set read back
`param[id & 0x7F]` as two bytes.

Elsewhere the DSP reads fields through the same base. For example, 0x118110B0 loads
`0x1183200C + 2·index` (`mvk 8204` / `mvkh 0x11830000`).

Details for WS2 (not verified here; raised as a `[WS3→WS2]` issue):

- the store is skipped when a halfword at `0x1183210C + 2·id` is zero, so this is a
  per-ID gate or "valid" table [inferred];
- the meaning of the query replies;
- the DSP-side defaults written by the initialiser at 0x1180EF84.

## 3. DNR level end to end [verified]

1. **Front panel.** The MULTI-knob dispatcher 0x14212 calls 0x14408 for the selected
   function and switches on it (table at 0x1421C; entry 0x10 → 0x148E8). Item 0x10 runs
   only while DNR is on (bit 4 of 0xFF2070). It steps the **low nibble** of 0xFF2070 between
   1 and 15 (helper 0x14B88: mask 0xF0, min 1, max 15; the direction comes from bit 2 of
   0xFF2010). It then calls 0x978E (copy the working record back to the active VFO store),
   0x8944 (display [inferred]) and 0x97E8, which sets the "apply" flag (bit 5 of 0xFF200C).
   The DNR key (0xF91E) toggles bit 4 of 0xFF2070 and calls the same routines.
2. **CAT.** `RL0nn;` (handler 0x23A42) accepts nn = 01–15 (0 and ≥16 answer `?;`). It
   writes the low nibble of 0xFF2070, then calls 0x978E, 0x96A0 (marks the VFO record dirty
   for EEPROM, bits 7/5 of 0xFF2007) and 0x97E8. `NR0n;` (0x22E12) sets or clears bit 4.
3. **Settings.** 0xFF2070 is byte +6 of the 0x60-byte working record 0xFF206A–0xFF20C9.
   That record is a copy of VFO-A (0xFF20CA) or VFO-B (0xFF212A); bit 3 of 0xFF200C
   selects which. So **DNR on/off and level are stored per VFO**. 0xFF206A is the mode
   byte. [verified copy loops 0x975C–0x97E6]
4. **Apply.** The main-loop routine 0x27966 runs when bit 5 or bit 7 of 0xFF200C is set. It
   recomputes the radio state and calls about 25 parameter senders, including 0x5E1C, then
   clears the flags.
5. **Sender 0x5E1C.** It does nothing while bit 6 of 0xFF200B is set (TX [inferred]).
   Otherwise `value = DNR on ? (0xFF2070 & 0x0F) : 0`. If the value differs from the shadow
   at 0xFF2C34, it updates the shadow and enqueues **ID 0x45**.
6. **Wire.** `45 nn 00` on SCI2; the DSP replies `06`.
7. **DSP.** The parser stores nn at `0x1183200C + 0x8A = 0x11832096`. `dnr_process()`
   (0x1180DA06) reads it, clamps it to 0..15 and treats 0 as bypass.

This settles the open point in `analysis/dsp/NOTES.md` §3: MAIN sends **0 for OFF and 1–15
for levels 1–15**, never 16. [verified]

**Consequences for WS4 and WS7** [inferred from the above]:

- A DNR v2 control can reuse ID 0x45 (values 1–15). New controls need new IDs: no MAIN
  sender uses 0x00–0x0F, 0x11–0x31, 0x73–0x7F or many gaps in between (§4). The DSP side
  must accept them; see the gate table in §2.
- A new MAIN sender follows the pattern of 0x5E1C: compute the value, compare it with a
  shadow byte, call `0x5786` with r0l = ID and r1 = value. It must be called from the apply
  routine 0x27966 (or on its own change flag).
- Changing the DNR **level range** in MAIN means changing the helper limits at 0x148E8
  (max 15 via 0x14B88) and the CAT `RL` range check at 0x23A90. The 4-bit field cannot
  hold more than 15.

## 4. Parameter IDs sent by MAIN [verified IDs and addresses; names inferred]

There are 60 enqueue call sites. Each sender compares with its own shadow byte in
0xFF2C14–0xFF2D7A before sending. The field address is `0x1183200C + 2·id`. Names come
from the CAT handler that writes the same settings byte, or from the FTDX10 cross-reference
in `analysis/ftdx10/NOTES.md`. Names without a tag are unnamed.

| ID | DSP field | sender(s) | settings source | name |
|---|---|---|---|---|
| 0x10 | 0x1183202C | 0x650E | 0xFF200B | |
| 0x32 | 0x11832070 | 0x5A5C | 0xFF206A (mode) | mode-related [inferred] |
| 0x39, 0x3A | 0x1183207E, 0x11832080 | 0x662E, 0x6624 | constants | |
| 0x3B–0x40 | 0x11832082–0x1183208C | 0x6744 … 0x688C | 0xFF2017, 0xFF2044, 0xFFB3B8/BA | |
| 0x42 | 0x11832090 | 0x68E4 | 0xFF24D6 | |
| **0x45** | **0x11832096** | **0x5E1C** | **0xFF2070** | **DNR level, 0 = off** [verified] |
| 0x46 | 0x11832098 | 0x6870 | 0xFF200B | |
| 0x47 | 0x1183209A | 0x6946 | 0xFF24B9 (written by CAT `LM`) | |
| 0x49 | 0x1183209E | 0x669A | | |
| 0x4A–0x4C | 0x118320A0–0x118320A4 | 0x5F14–0x5F4E | 0xFF207E (CAT `CO`), menu 112 CONTOUR LEVEL (0xFFB3F6), 113 CONTOUR WIDTH (0xFFB3F2) | contour/APF [inferred from sources] |
| 0x51, 0x52 | 0x118320AE, 0x118320B0 | 0x6572, 0x6932 | | |
| 0x55, 0x56 | 0x118320B6, 0x118320B8 | 0x6618, 0x62BC | 0xFFB35A (written by CAT `PL`) | |
| 0x59 | 0x118320BE | 0x64BC, 0x64F4 | 0xFF2382/86 | |
| 0x5A | 0x118320C0 | 0x666A | bits 2–3 of 0xFFB3AE (+1), CW modes only | menu 058 CW WAVE SHAPE [inferred: source byte shared with 013/055; agrees with the FTDX10 xref] |
| 0x5B | 0x118320C2 | 0x691C | | |
| 0x5C–0x64 | 0x118320C4–0x118320D4 | 0x6094–0x61E8 | 0xFFB3F3–0xFFB404 (two banks) | parametric mic EQ: menu 119–127 (bank 1) and 128–136 (processor bank) [inferred from sources] |
| 0x65–0x68 | 0x118320D6–0x118320DC | 0x6360–0x647E | | biquad designers read +0x0D6/+0x0DA [inferred, FTDX10 xref] |
| 0x69 | 0x118320DE | 0x5EBA | 0xFFB352, 0xFFB447 (menu 062/063/111 share this byte) | FIR/IF filter function [inferred, FTDX10 xref] |
| 0x70 | 0x118320EC | 0x697A | | the block inside DNR that uses +0x0EC [inferred] |
| 0x71, 0x72 | 0x118320EE, 0x118320F0 | 0x592C, 0x595A | 0xFFB405 (menu 023–025 NB WIDTH/REJECTION/LEVEL; CAT `NL`), 0xFF206C | noise blanker [inferred from sources] |
| 0xA1, 0xA2, 0xA5 | — (query) | 0x599C, 0x59E8, 0x6278 | — | periodic readings |
| 0xF0 | — (query) | 0x5874 | — | start-up handshake / version [inferred] |

`scripts/dsp_link.py` regenerates the ID and call-site columns.

## 5. Open questions

- The tick period of 0xFF23FA, which sets the reply timeout.
- The meaning of the 0xA1/0xA2/0xA5 replies (S-meter, ALC, …).
- The DSP-side gate table at 0x1183210C and the defaults the DSP applies before MAIN's
  first messages (WS2).
- Whether CAT port 2 (SCI0) is the rear RS-232 jack. Port 1 being USB is inferred from the
  update bridge.
