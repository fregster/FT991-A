# Menu extension (`patches/menu-ext/`, WS7)

The one shared MAIN patch set that lets other sets add menu items 154 and up. It copies no
Yaesu table and, **on its own, changes nothing the operator can see**: with no slot filled
the menu has 153 items and every hooked site behaves as stock. Design, contracts and the
item registry: `analysis/main/menu.md` §7.

## What it changes

- The seven 153-way menu switches (increment, decrement, is-default, set-default, value
  text, CAT `EX` set, CAT `EX` read) call a wrapper instead of the stock switch helper
  0x2C38E. Indices 0–152 go straight on to the stock helper with the stack untouched;
  153 and up go to the descriptor of the matching slot.
- The menu screen's name lookup (0x2E300) and the CAT `EX` digit count (0x1C94A) take
  items 154+ from their descriptor.
- The seven places that knew the count 153 (cursor wrap up and down, three screen-builder
  wraps, the menu-change report loop, the CAT `EX` range check) use a count computed at
  run time from the slot table.

| Address | Stock | Patched |
|---|---|---|
| 0x16A06, 0x175F8, 0x1817E, 0x18C32, 0x19640, 0x1C968, 0x1E0A6 | `jsr 0x2C38E` | `jsr mx_sw_*` |
| 0x2E300 | `add.l #0x1A540,er1` | `jsr mx_name; nop` |
| 0x16976, 0x2E2E2, 0x2E330 | `inc r0l; cmp.b #0x99,r0l; bcs; mov.b #0,r0l` | `jsr mx_next; nop; nop` |
| 0x1699E | `andc #0xfe,ccr; subx #1,r0l; bcc; mov.b #0x98,r0l` | `jsr mx_prev; nop; nop` |
| 0x2E2C2 | `sub.b r0h,r0l; bcc; add.b #0x99,r0l` | `jsr mx_sub; nop` |
| 0x20256 | `inc r0l; cmp.b #0x99,r0l` | `jsr mx_inc_cmp` |
| 0x21896 | `cmp.w #0x9A,r0` | `jsr mx_ex_range` |
| 0x1C94A | `mov.b @(0x1CBD2:32,er0),r1l` | `jsr mx_digits; nop; nop` |
| 0x3F000–0x3F22F | erased | core: count, slot lookup, wrappers, placeholder item |

0x3F800–0x3F83F (the slot table, items 154–169) stays erased in this set.

## Adding a menu item (for dependent sets)

1. Claim an item number, an EEPROM byte and a code range in `analysis/main/menu.md` §7.3.
2. Write a descriptor (layout in §7.2) and its seven cases in your own code range.
3. Fill your slot with a 4-byte `[[section]]` at `0x3F800 + 4 × (item − 154)` holding the
   descriptor address as an `asm` value, `.long <label>` with the label as a symbol
   (`assemble.py snippet --arch h8300-sx --address <slot> --symbol d154=0x… ".long d154"`).
   CI re-assembles it; a section holding plain data is refused
   (`tools/toolchain/README.md#rebuilding-the-committed-code-in-ci`). Different items write
   different slots, so any combination of sets builds.
4. Build together with this set (`ft991a build … menu-ext.toml your-set.toml`) and pin the
   combined image in your golden test. Without `menu-ext` the slot is never read and the
   item is simply absent.

Items fill from 154 upwards. If a set is built without a lower item, the gap shows
`--- (NOT INSTALLED)` (value `----`, `EX` set refused, `EX` read `?;`), so the numbers of
the other items never shift.

## Pin

| file | output SHA-256 | size |
|---|---|---|
| `menu-ext.toml` | `22aa43976d117dd6b0fb2787845f1d3bb19ece97e990336d06bec1f69f7c1540` | 718 134 |

`tests/golden/test_menu_ext.py` checks the pin, the evidence links, reproducibility and
the declared bytes, then runs the stock and the patched code of every hooked site through
an H8SX interpreter (`tests/h8sx_emu.py`) for every input value: same results, same
carry where a branch reads it, same registers. It also fills slots in a scratch copy of
the image to show routing, the run-time count and the placeholder.

## Bench

There is nothing to see on the radio with this set alone, which is the point: a bench
check is "flash, then confirm the menu still ends at 153, wraps 153 → 001 and 001 → 153,
and `EX153;` answers while `EX154;` gets `?;`". It is folded into the procedure of the
first set that adds an item (`docs/bench/ext-tx.md`, D7.5 part 2).
