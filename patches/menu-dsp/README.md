# DNR and DNF menu items and DSP parameters (`patches/menu-dsp/`, WS7)

MAIN side of DNR v2b (WS6 stage B, issue #84). It adds three menu items on the shared menu
extension (`patches/menu-ext/`, 16 slots) and sends four new parameters to the DSP. A
stock DSP drops the new IDs (its gate table does not enable them, `analysis/main/dsp_link.md`
§2), so this set changes nothing audible on its own.

| Item | Screen line | Values | CAT |
|---|---|---|---|
| 160 | `160 RX DSP  DNR RESPONSE` | `NORMAL` (default: Wiener 512 points, 41 ms), `FAST` (256 points, 20 ms) | `EX160;` → `EX1600;`/`EX1601;`; set 0/1 |
| 161 | `161 RX DSP  DNF SPEED` | `SLOW`, `NORMAL` (default), `FAST` | `EX161;` → `EX1610;`…`EX1612;` (0 SLOW, 1 NORMAL, 2 FAST); set 0–2 |
| 162 | `162 RX DSP  DNR ALGORITHM` | `AUTO` (default: Wiener on voice, NLMS on CW/data), `WIENER`, `LMS`, `NLMS` | `EX162;` → `EX1620;`…`EX1623;`; set 0–3 |

The dial stops at both ends (no wrap). Item 162 is the user override of the maintainer's
default (Wiener on voice, NLMS on CW/data); AUTO leaves the choice to the DSP by
mode class.

**NLMS (value 3, #192).** It forces WS11's NLMS DNR in every mode, voice included. WS2
defined ID 0x7B value 3 for it (`patches/dnr-v2b/README.md`, "NLMS"). The DSP side is
`dnr-v2b-nlms`; only a DSP built from it acts on 3, and only with it does AUTO use NLMS on
CW and data. A stage-B DSP without NLMS treats 3 as an unknown value, that is as AUTO, so
the item is safe with every DSP image. The menu shows only the 16-character value text
(`AUTO`, `WIENER`, `LMS`, `NLMS`); the firmware has no help line, so "Wiener on voice,
NLMS on CW/data" for AUTO lives in this README, the registry and the bench procedures.

## How it works [verified]

**Setting byte 0xFFB46D (EEPROM 0x282)**, the last spare byte of the 200-byte menu block
(`analysis/main/menu.md` §4.2 and §7.3; same static evidence as 0xFFB468 in
`patches/ext-tx/README.md`, §Flag byte). Bit 0 = DNR response (1 = FAST); bits 1–2 = the
DNF speed as sent (0 NORMAL, 1 SLOW, 2 FAST; 3 is never written and reads as NORMAL);
bits 3–4 = the DNR algorithm as sent (0 AUTO, 1 WIENER, 2 LMS, 3 NLMS). The ROM
default byte 0x7503 is 0x00, so the default and both resets give NORMAL / NORMAL / AUTO.

**Menu slots 6–8** (0x3F818–0x3F823) point to the descriptors at 0x3FE00, 0x3FE46 and
0x3FE8C.
The cases follow the stock contracts (`menu.md` §7.2); EX set and read go through the stock
tails 0x1C95C / 0x1C958 and 0x1E37A.

**Senders.** The apply routine 0x27966 runs when a setting changes (bits 5/7 of 0xFF200C;
the menu increment and decrement entries set bit 7) and calls about 25 stock senders
(`dsp_link.md` §3). This set replaces its call of the DNR-level sender, `jsr 0x5E1C` at
0x27C2C, with `jsr` to new code that:

1. calls 0x5E1C as before;
2. saves er0–er3, so the next stock sender (0x5E54) sees the registers 0x5E1C left;
3. unless bit 6 of 0xFF200B is set (the stock senders' TX test), sends four values in
   the stock pattern: compare with a shadow byte, and only on change store the shadow and
   call the queue routine 0x5786 with r0l = ID and r1 = value:

   | ID | Value | Shadow |
   |---|---|---|
   | 0x7C | DNR response (0 NORMAL, 1 FAST) | 0xFF2D98 |
   | 0x7D | DNF speed (0 NORMAL, 1 SLOW, 2 FAST) | 0xFF2D99 |
   | 0x7B | DNR algorithm (0 AUTO, 1 WIENER, 2 LMS, 3 NLMS) | 0xFF2D9B |
   | 0x7A | mode class (below) | 0xFF2D9A |

4. restores er0–er3 and returns to 0x27C30.

The IDs are WS6's proposal on #84, which WS7 confirmed. MAIN never sends 0x73–0x7F in stock
(`dsp_link.md` §4).

**Mode class.** The CAT `MD` read 0x224F4 maps the low nibble of the mode byte 0xFF206A
through the table at 0x22524 to the `MD` codes; their meaning is from the CAT manual
1711-D. FM-N and AM-N are flags in 0xFF206E and keep the class of FM and AM.

| Nibble | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12–15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `MD` | 1 LSB | 2 USB | 3 CW | 7 CW-R | 5 AM | 4 FM | 6 RTTY-L | 9 RTTY-U | 8 DATA-L | C DATA-U | A DATA-FM | E C4FM | — |
| class | 1 voice | 1 | 2 CW | 2 | 1 | 1 | 3 data | 3 | 3 | 3 | 3 | 1 | 0 |

**Shadows.** 0xFF2D98–0xFF2D9B are bytes 22–25 of the menu dirty bitmap, which no code
touches with at most 169 menu items (`menu.md` §7.2). RAM is zeroed at start-up (0x98A), so
each non-zero value goes out at the first apply after power-on, exactly as the stock DNR
level does; a value of 0 needs no message because 0 is the DSP default. Changing a value
back to 0 later is sent like any change.

**Queue.** 0x5786 is a 100-entry ring (0xFF2C35/0xFF2C36) that drops the oldest entry when
full; four more entries per apply at most is within what the stock senders already queue.
[verified code; whether the ring ever fills is not analysed]

## Pin

`tests/golden/test_menu_dsp.py` builds `menu-ext.toml` + `menu-dsp.toml` and pins the image.
It runs every case of the three items for all 256 setting values, and the apply hook against
stock (with 0x5786 replaced by a recorder): the stock DNR message is unchanged, the new
messages go out only on change and never during TX, and the registers after the hook equal
stock's.

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/menu-ext/menu-ext.toml \
    patches/menu-dsp/menu-dsp.toml -o build-P
```

Bench: belongs in WS6's stage B procedure, which needs the stage B DSP image to hear any
effect. With a stock DSP the only check is that DNR, DNF and the menus behave as stock.
