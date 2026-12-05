# Main-loop stage table (`patches/main-loop-ext/`, WS7)

The one shared MAIN patch set that lets other sets add a **main-loop stage**: code that
runs once per pass of the stock main loop. It implements the convention WS3 designed in
`analysis/main/f0_facts.md` §4 (F0.4). Two sets cannot both patch the loop's last call
(the build refuses overlapping entries), so every feature that adds a stage depends on
this set and fills its own slot; none patches 0x2793C itself.

**Alone it changes nothing**: with every slot empty, the stock stage runs exactly as
before and the dispatcher returns to the loop with the stock registers (except er0 and
the flags, which are dead there, see below).

## Hook site [verified]

- The main loop 0x278E8–0x27940 is 22 `jsr @aa:24` stage calls and `bra 0x278E8`. The
  last call is `jsr @0x511C:24` (`5e 00 51 1c`) at **0x2793C**, followed by the `bra` at
  0x27940 (read from the disassembly of stock V02.07).
- No branch or call in the image targets 0x2793C–0x2793F (scan of every branch and
  `jsr`/`jmp @aa:24` target in the disassembly).
- The loop's first stage, 0xFFC, starts with `btst #0,@0xFF2007` and reads no register
  before writing it, so nothing carries a register value from 0x2793C round the `bra`
  [verified: first instructions of 0xFFC; the reset path also enters the loop at
  0x278E8]. That is why the dispatcher may leave er0 and the flags changed.

## Dispatcher [verified]

`mlx_run` at 0x41800 (36 bytes; region 0x41800–0x418BF):

```
mlx_run:
    jsr     @0x511C:24          ; the stock last stage, first and unchanged
    mov.l   er4,@-er7
    mov.l   #slots,er4          ; 0x418C0
1:  mov.l   @er4+,er0           ; N set if the slot is erased (0xFFFFFFFF)
    bmi     2f
    jsr     @er0                ; the stage
2:  cmp.l   #slots+64,er4
    bne     1b
    mov.l   @er7+,er4
    rts
```

- The stock stage 0x511C is entered with the same registers as in stock, one return
  address deeper on the stack.
- The table is in flash that no stock S-record covers; the decoded image is 0xFF there
  (`analysis/main/code_placement.md` §1), so an unfilled slot reads 0xFFFFFFFF and is
  skipped. Flash addresses are below 0x80000, so a filled slot never has bit 31 set.
- Cost with every slot empty: one extra call level, 16 loads and compares per pass.

## Slot registry [verified]

The slot table is 16 longwords at **0x418C0–0x418FF**. Slot *n* is called *n*-th, after
0x511C. A dependent set fills its slot with a 4-byte `[[section]]` holding its stage
address (`.long <label>`), with a region named `main-loop-ext-slot-<n>`.

| Slot | Address | Stage | Patch set |
|---|---|---|---|
| 0 | 0x418C0 | SWR PROTECT stage | `patches/swr-protect/` |
| 1 | 0x418C4 | reserved: SWR sweep (plan W3) | — |
| 2 | 0x418C8 | reserved: CW decoder poller (plan C4) | — |
| 3–15 | 0x418CC–0x418FF | free | |

SWR PROTECT runs first so that a later stage (the sweep) sees a cap computed in the same
pass (F0.4).

## Stage contract

A stage is a subroutine with no arguments:

- it may clobber er0–er3 and must preserve er4–er6 and er7 (the stock calling convention,
  `analysis/main/code_placement.md` §2);
- it returns with `rts`; it never waits and never loops on hardware; target ≤ 0.5 ms per
  call (the WDT budget, `code_placement.md` §4);
- it times itself from the stock tick flags or by accumulating 0xFF23FA (written once per
  pass by 0x3236A); it never reads 0xFF23F8;
- it does not change the interrupt mask;
- with its feature OFF it writes no RAM except its own and calls no stock routine.

Stages run only in the main loop. Some stock waiting loops call a subset of the stages
directly and do not return to 0x278E8 while they wait (F0.4 §4.1); a stage does not run
there, while a hook inside a stock routine does.

## Pin and tests

`tests/golden/test_main_loop_ext.py` builds this set on stock MAIN V02.07 and pins the
image. In the H8SX interpreter it runs 0x2793C on stock and patched images with 0x511C
replaced by a recorder: 0x511C is entered once with the same registers, and the return to
0x27940 has the same er1–er7 and stack. With a test stage in each slot, the stages run in
slot order, after 0x511C, and er4–er6 survive.

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/main-loop-ext/main-loop-ext.toml -o build-mlx
```

No bench procedure of its own; the bench of the first feature that fills a slot covers it
(`docs/bench/swr-protect.md`).
