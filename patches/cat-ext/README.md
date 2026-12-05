# Vendor CAT command table (`patches/cat-ext/`, WS7 D7.3)

New vendor CAT commands (ADR 0006, `docs/cat/vendor-commands.md`) need dispatch slots. The
three agreed stub slots are BG (now `YI`), FK (now `YX`) and KC. This set adds a vendor table
instead, so YN, YL and later commands need no stub slots and no relocation of the stock
tables.

**Alone it changes no answer.** Every stock code is still found by the stock scan first,
with the same handler, registers and stack. Every other code still answers `?;`, because
the table is empty.

## How it works [verified]

Evidence: `analysis/main/cat_dispatch.md` §6.1.

- **Hooks.** Each dispatcher's scan loop ends with `dec.b r0h; bne <loop>; bra <?;>`. The
  ends are at 0x203D4 (port 1) and 0x25494 (port 2), 6 bytes each. The patch replaces them
  with `jmp` to cat-ext and a `nop`. The cat-ext code repeats `dec.b r0h` and jumps back
  into the stock loop while codes remain. So the stock scan runs as before, with one extra
  `jmp` per step.
- **Lookup.** When the stock scan has failed, cat-ext searches the vendor table for the
  received code (r3).
  - **No match**, or a slot whose handler is 0: it jumps to the stock `?;` routine
    (0x203FA or 0x254CA).
  - **Match**: it does what the stock dispatcher does for a stock code, then calls the
    handler with `jsr @er1`:
    - port 1: set busy (bit 6 of 0xFF202E), load r3l = parameter length from 0xFF9030,
      clear bit 0 of 0xFF202E;
    - port 2: set busy and the port bit (bit 1 of 0xFF202D), load r3l from 0xFF3063.

    After the handler returns, it clears the same bits and returns to the main loop.
- **Handlers** follow the stock contract (`cat_dispatch.md` §3): the command is in the work
  buffer 0xFF8FF4, and the handler ends by jumping to 0x203FA (`?;`) or 0x2040C (answer).
- **Code** is at 0x40700–0x40797 (region 0x40700–0x407BF), in free flash
  (`analysis/main/code_placement.md` §1).

## Vendor slot registry

The table is at 0x407C0–0x407FF: 8 slots of 8 bytes, each laid out as:
- the two code letters;
- `00 00`;
- the handler address, 32-bit big-endian.

An erased slot (`FF…`) never matches, because the dispatchers reject a received 0xFFFF
before they scan. A command's own patch set fills its slot as a `[[section]]`, with a
region named `cat-ext-slot-<n>`. It builds together with this set.

| Slot | Address | Code | Patch set |
|---|---|---|---|
| 0 | 0x407C0 | `YN` | `patches/cat-dnr/` |
| 1 | 0x407C8 | `YL` | `patches/cat-dnr/` |
| 2 | 0x407D0 | `YS` | `patches/swr-protect/` |
| 3–7 | 0x407D8–0x407FF | free | |

`YI` and `YX` stay in their stub slots (BG and FK). KC stays a stub.

## Pin and tests

`tests/golden/test_cat_ext.py` pins the image built on stock MAIN V02.07 (SHA-256 in the
test). It runs both real dispatchers in the H8SX interpreter, on stock and on the patched
image:
- the 113 stock codes on both ports reach the same handler with the same state as stock;
- every other letter-or-digit code still answers `?;`;
- a test slot is filled in each of the 8 positions in turn. Its handler is called with the
  stock state on both ports, and both bits are cleared after it returns;
- a slot with a zero handler, and codes that are not in the table, answer `?;`.

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/cat-ext/cat-ext.toml -o build-cat-ext
```

No bench procedure of its own. It is checked by the YN and YL bench runs, which include
the stock regression set.
