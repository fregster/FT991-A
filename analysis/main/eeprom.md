# FT-991A MAIN settings storage (WS3 D3.4, partial)

This note covers static analysis of MAIN V02-07. Nothing was executed.

Every claim is tagged **verified**, **inferred** or **unverified**.

Factory, identity and calibration areas are listed only as **reserved**, in line with the
project's publication policy.

## TL;DR

- **Device.** Settings live in an external serial memory on a **bit-banged SPI bus**. It uses
  25-series commands: READ 0x03, WREN 0x06, WRSR 0x01, WRITE 0x02 and WRDI 0x04, with
  **16-bit addresses**. [verified]
  - The highest address used is near 0x7FFF, so the part is **32 KiB** [inferred].
  - Writes never poll for completion. One WRITE command streams up to 0x1A5 bytes across
    any page boundary, and single-byte writes follow each other back to back. Only
    **FRAM** behaves correctly under those conditions (for example a 25-series FRAM such as
    the FM25V02 class), so the part is very probably FRAM [inferred, strong].
  - On FRAM, write wear is not a practical concern.
- **Driver** [verified]:

  | routine | function |
  |---|---|
  | 0x94B4 | block read (r1 = address, r2 = length, er3 = RAM) |
  | 0x9594 | block write (same arguments) |
  | 0x947A | single-byte read |
  | 0x94FA | single-byte write (r0l = data) |

  - Every access kicks the watchdog first (0x32436).
  - Each write is bracketed by WRSR ← 0x02 before and WRSR ← 0x0E after. Those values
    clear and then set the block-protect bits [inferred], so the array stays
    write-protected between writes.
  - The bus is chip select 0xFFFF5A bit 0, clock 0xFFFF5E bit 6, data out 0xFFFF5E bit 7
    and data in 0xFFFF49 bit 6. Bit 5 of 0xFFFF5E is raised during writes, probably the WP
    pin [inferred].
- **Layout.** §1 lists the blocks found from the arguments at about 70 block-access call
  sites. Many more single-byte accesses use computed addresses (memory channels and
  similar), so the map is **not complete**.
- **Free space for new settings.** Use the spare bits of the **menu block** rather than
  new EEPROM areas (`menu.md` §4.2). The menu block is already loaded at boot, saved on
  menu exit and on `EX` set, and reset with the menu defaults. Raw gaps in the address map
  could not be proven unused (§2).

## 1. Blocks with fixed addresses [verified call arguments; meanings inferred]

| address | length | RAM image | written when | meaning |
|---|---|---|---|---|
| 0x0000–0x0124 | — | various | — | **reserved**: header bytes and factory data. Not documented |
| 0x0125 | 0x96 | 0xFFB310 | 0x8406 (save), the full reset at 0x707E (with the menu block: 0x15E bytes from the ROM default image at 0x73A6) | general settings (menu cursor, ARS, contest number, …). Sub-ranges are also written on their own: 0x13E (10 bytes), 0x153, 0x189, 0x1A5, 0x1AA |
| 0x01BB | 0xC8 | 0xFFB3A6 | 0x8420 on menu exit or `EX` set; 0x82EA menu reset | **menu block** (`menu.md`). Sub-ranges 0x1FD (3 bytes, time zone) and 0x279 (4 bytes) |
| 0x0283 | 0x98 | — | full reset only (from ROM 0x7CF0) | initialised data (meaning unknown) |
| 0x057B, 0x067F | 0x34, 0x32 | 0xFF2B19 (read) | reset (from ROM 0x7DB0/0x7E78) | text-like blocks (possibly CW or message memories) [unverified] |
| 0x0873 | 0x192 | 0xFF97C2 | 0x3500E | unknown block |
| 0x2F85 | 3 | 0xFFB46E | single-byte writes | channel-in-use bitmap or flags [inferred] |
| 0x2F88 + 0x60·n and similar | 0x60 | 0xFF206A / 0xFF218A | 0x8D94 / 0x8EA6 | **96-byte channel/VFO records**, the same format as the working record in `dsp_link.md` §3 [inferred] |
| 0x3214, 0x3228, 0x3249 + 0x60·n, 0x3295 + 0x60·n | 4, 0x21, 0x60, 4 | 0xFF20B6, 0xFFB471, 0xFF206A/0xFF21EA, 0xFF2398 | various | VFO, home and band-stack style records [inferred] |
| 0x7000–0x7FE9 | 0x56 / 0x180 / 0x33 / 0x1A5 / 0x181 / 0x6F | 0xFFA799, 0xFFA370, 0xFFA90E, 0xFFA973, 0xFFAFAB, 0xFFB15E | from about 0x3C000 code and from reset images | several upper blocks (possibly C4FM or WIRES-X data, given the code that uses them) [unverified] |
| 0x7FEA–0x7FFF | — | — | — | **reserved** (identity). Not documented |

**When VFO and channel records are written** [verified code; triggers inferred]:

- They are marked dirty in 0xFF2007 (bits 7–4, for VFO-A and VFO-B), for example by the
  CAT `RL` path through 0x96A0.
- They are flushed by 0x8AB2. That routine is called from band, mode and VFO-change code.
- They are also flushed by **0x8810 inside the IRQ handler at 0x10E0** (vector 66). That
  handler checks port 0xFFFF40 bit 2 first, so it is the **power-fail save**: the working
  state is written on power-down. [inferred]

## 2. Free space

- **Recommended:** spare bits in the menu block, as in `menu.md` §4.2: bits 0–6 of 0xFFB445
  and 0xFFB468–0xFFB46D. They map to EEPROM 0x1BB + (address − 0xFFB3A6), that is
  0x1BB + 0x9F = **0x25A** for 0xFFB445 and **0x27D–0x282** for the tail. Those bytes are
  loaded, saved and defaulted with no new code. [inferred; the absolute-reference evidence
  is in `menu.md`]
- **Raw gaps.** No fixed-address access falls in 0x031B–0x057A, 0x06B1–0x0872 or
  0x0A05–0x2F84. However:
  - 94 single-byte writes and 5 reads use computed addresses;
  - the channel arrays have bases that were not all resolved.

  These gaps are therefore **unverified** and must not be used until every computed base
  has been traced.

## 3. Open questions

- Confirm the part (FRAM, 32 KiB) from the board or the service manual. The maintainer can
  check visually; that is not a firmware action.
- Resolve all computed-address arrays: memory channels, PMS, QMB and the upper blocks.
- What the 0x0283, 0x057B, 0x067F and 0x0873 blocks hold.
