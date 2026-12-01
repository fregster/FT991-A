# FT-991A CAT command dispatch (MAIN V02-07)

Static analysis of `analysis/main/out/stock.bin`, the decoded MAIN image (H8SX/1653, big-endian).
The documented command set is in `commands.yaml`, which was built from the official CAT manual with
summaries only. Each claim is tagged **verified**, **inferred** or **unverified**.

## 1. Dispatch tables [verified]

- **Command codes:**
  - The code string sits at 0x20626: 113 two-letter codes, starting `AB AC …` and ending `… E8`.
  - The two digit codes E0 and E8 are included.
- **Port 1:**
  - dispatcher 0x203A6;
  - linear scan of the code string, count 0x71;
  - handler table at 0x20462: 113 longword pointers, inline after `jsr 0x2C38E` (switch helper,
    max index 0x70). An out-of-range index returns silently.
- **Port 2:**
  - dispatcher 0x25466, handler table at 0x2551E;
  - same code string, but the scan count is 0xE2 (226), apparently a doubled count. It is a
    harmless bug [verified]: none of the extra byte pairs read past the string forms a valid code,
    and an index above 0x70 returns without an answer;
  - port 2 maps AI, SP, JP, ZZ, E0 and E8 to the `?;` reply.
- **Handler convention:**
  - r3l = parameter length; parameters start at 0xFF8FF6;
  - 0x203FA sends `?;`; 0x203F6 sends an acknowledgement used by service subcommands.
- **Serial ports:**
  - Port 1 transmits on SCI4; port 2 on SCI0.
  - Both use the BRR table 0x8E/0x47/0x23/0x11 for 4800/9600/19200/38400 at Pφ = 22.1184 MHz
    [verified].
  - Port 1 (SCI4) is the USB Enhanced COM port [inferred, strong: MAIN's DSP-update bridge
    pipes SCI4 to the DSP UART, and the official DSP update uses the USB Enhanced COM port; see
    `analysis/main/dsp_link.md`]. Port 2 (SCI0) is presumably the rear jack [unverified]. The
    menu bytes 0xFFB3DB/0xFFB3DD select the rates.
  - Answers return on the port the command came from (bit 1 of 0xFF202D selects the path in
    the shared answer routine 0x2040C) [verified]. Dispatcher mechanics and the handler
    contract are in `analysis/main/cat_dispatch.md`.
- Script: `scripts/cat_table.py`. Output: `out/cat_table_v0207.json`, which lists code, index and
  handler.

## 2. Counts

| | count |
|---|---|
| Documented in the manual (`commands.yaml`) | 91 |
| Documented and present in firmware | 91 [verified] |
| Implemented in the firmware table | 113 [verified] |
| Undocumented | 22 |
| of which `?;` stubs | 15 [verified] |
| of which real handlers | 7 [verified] |

Manual errata are recorded in `commands.yaml`:

- NA is printed as "MA";
- the digit counts for menu 068/069 are swapped;
- FT's set and answer codes differ;
- the VM title is inconsistent.

## 3. Undocumented codes

**Stubs**, which reply `?;` (a 4-byte `bra 0x203FA`) [verified]:
AN BG DP DS EM EN FK FR KC MK RF RO SF VF VS. These are probably slots reserved for commands on other
Yaesu models [unverified]. Avoid reusing them.

**Real handlers.** None is accepted on port 2 except PE and VE.

| code | handler | what it appears to do | risk |
|---|---|---|---|
| PE | 0x23154 | Set/read of settings in menu groups 0/1/2. Probably the **parametric mic-EQ** fields [inferred] | ordinary user setting [inferred] |
| VE | 0x24A0A | Version/ID query behind a fixed model key [inferred] | read-only [inferred] |
| SP | 0x244D0 | **Service/programming command** with letter-selected subcommands: radio ID/serial, raw EEPROM access, alignment (calibration) table access, calibration reset and commit, a meter read [verified dispatch; meanings inferred] | **DANGEROUS** |
| JP | 0x20794 | Guarded write of the region/option configuration word [inferred] | **DANGEROUS** |
| ZZ | 0x20708 | Guarded test/factory-mode entry [inferred] | **DANGEROUS** (treat as service) |
| E0 | 0x24CC8 | Bulk settings block transfer, probably clone [inferred] | potentially dangerous (bulk settings write) |
| E8 | 0x24DAA | Bulk EEPROM transfer, probably memory-channel clone [inferred] | potentially dangerous (bulk EEPROM write) |

**Publication policy.** This public repository records these commands only as far as a
deny-list needs: code, handler address and risk class. Argument grammar, unlock prefixes and
target addresses are intentionally left out. Changing a radio's identity, calibration or
region over CAT is outside this project's scope; extended TX exists only as the opt-in menu
item in `SAFETY.md`. The CAT client (WS9) and vendor commands (WS7) must deny-list all
commands marked DANGEROUS or potentially dangerous.

## 4. Free code space

- 565 of the 676 letter pairs are unused (`out/cat_table_v0207.json` lists the used set).
- Completely free prefixes: **H\*, W\*, Y\*** (26 each). Nearly free: J\* (JP only), X\* (XT only),
  G\* (GT only), Z\* (ZI, ZZ).
- **Recommendation:** put new vendor-extension commands under **Y\*** (for example YS = scope,
  YT = trace…), with **W\*** as overflow.
  - Avoid the stub codes above.
  - Avoid codes that newer Yaesu radios use. The FTDX10 MAIN V01-15 code string (126 codes)
    uses no Y\*, W\* or H\* code [verified; it adds AO AV BM CF EO FD FN KT MB SS ST SY VT].
    FTDX101, FT-710 and FTX-1 were **not checked** [unverified]; do that before freezing the
    allocation.
- Adding a command means editing three places:
  - the code string;
  - the port-1 handler table and scan count 0x71;
  - the port-2 table (count 0xE2).

  All three are fixed-size and packed, so extending them means relocating them, or reusing a stub
  slot's table entry while giving it a new code letter pair [inferred].

## 5. Open questions

- Confirm that port 2 (SCI0) is the rear RS-232 jack.
- The exact semantics of PE, VE, ZZ, E0 and E8.
- What `SPN` does.
- Whether newer Yaesu models use any Y\*/W\* codes.
