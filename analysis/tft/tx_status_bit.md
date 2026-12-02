# TX flag in the status frames: MAIN side (WS8 scope layouts, S3 prerequisite)

Static analysis of the decoded stock MAIN V02-07 (`AH067_V0207.SFL`, SHA-256 `17e24a1a…ef4622cd`)
and of the stock TFT V02-00 (`TFT_AH067M_V02-00.bin`, SHA-256 `7df2119c…4582fd4`), with GNU
objdump 2.43.1 (`-m h8300sx`, `-m sh2a` big-endian). Nothing was executed. Claims are tagged
**verified**, **inferred** or **unverified**. This file is the evidence for
`patches/tx-status-bit/`. Why the TFT needs the flag is in `scope_layouts.md` §4: frame 0x21
stops in TX, so a patched TFT cannot see TX in the frames it already uses.

## 1. Frame 0x20 and the common block [verified]

- **MAIN builds one 81-byte common block** at the front of many TFT frames. The builder is
  0x2CBAA (entry `jsr @0x2D58C`, `jsr @0x970E`); er2 points at frame byte 1 on entry and is
  advanced with `inc.l #1,er2` after each byte. 0x2CBAA has 25 call sites (`jsr @0x2CBAA:24`);
  frame 0x20 reaches it by falling through from 0x2CB9C, which clears 0xFF25EA (0x52 bytes,
  0x2CB64), writes 0x20 and enters 0x2CBAA.
- **Frame byte 2** (block byte 1) is written from 0x2CBE4 to 0x2CC70 with `bset #n,@er2`
  only: bits 7, 6 and 5 from combinations of 0xFF2050 bit 7, 0xFFB33C bit 7, 0xFF2066 bit 4 and
  the tests 0x3B608 / 0x3B626; bit 4 from 0xFF2065 bit 3; bit 3 from 0xFF206B bit 4; bit 2 from
  0xFF206B bit 3. **No instruction in the builder sets bit 0 or bit 1**, and the byte is not
  written anywhere else in the builder. `inc.l #1,er2` at 0x2CC74 then moves to byte 3.
- **Sending.** The main-screen dispatcher (0x2C540–0x2C5C0) calls the frame-0x21 sender
  0x2C6E6 and then, unless 0xFF2029 bit 6 is set, 0x2C676. 0x2C676 builds frame 0x20 and
  compares its 0x52 bytes with the shadow 0xFF28FB (`jsr @0x2968E`); it sends only when they
  differ. So a change in any common-block bit makes MAIN resend frame 0x20.
- **TFT side.** Each received frame that carries the block is copied into the RAM record
  0x0C31CF78 (81 bytes; the copies at 0x0C01A00A–0x0C01A4F0). For frame 0x20 the record is
  copied to 0x0C31D661 (0x0C019E32, 81 bytes), and 0x0C019D02(0x20) returns that copy. The
  main-screen draw code fetches the block only that way. 0x0C31CF78 and 0x0C31D661 are
  otherwise referenced only by the clear at 0x0C019C74 and one byte-0 store at 0x0C01A6F8;
  0x0C31CF79 and 0x0C31D662 (byte 1 by absolute address) are never referenced.

## 2. Nothing in the TFT reads bit 1 of frame byte 2 [verified]

Method: find every function that calls 0x0C019D02 with r4 = 0x20 (26 functions), then follow
the returned pointer through register copies, stack slots and call arguments r4–r7 into the
callees (22 functions receive it). Every byte, word or long read through the pointer was
listed, and every call that passes it to a routine outside that set was inspected.

| reader | instruction after the read of block byte 1 | bits used |
|---|---|---|
| 0x0C009646 (in 0x0C009562) | `shld #-5` then compare with 1, 2, … | 7–5 |
| 0x0C0096DA, 0x0C009B2E (in 0x0C009562) | `bld #4` | 4 |
| 0x0C00A25E, 0x0C00A2AE, 0x0C00A2FE (in 0x0C00A082) | `bld #3` | 3 |
| 0x0C00A26A, 0x0C00A2BA, 0x0C00A30A (in 0x0C00A082) | `bld #2` | 2 |
| 0x0C014EDA (meter, 0x0C014EBE) | `bld #0` | 0 |

- No word or long read covers byte 1. The only pointer hand-offs outside the set are
  0x0C0184A8 (called from 0x0C00A708 and 0x0C00AA28), which reads block bytes 55–68 only;
  the others (0x0C0024F0, 0x0C037354, 0x0C055A54, a `mov.l @(44,…)` at 0x0C01438C) are
  false hits of the flow-insensitive tracker (the register holds another value there, or the
  address is data).
- Cross-check over the whole image: every `mov.b @(1,Rn),r0` followed within 9 instructions
  by `bld #1`. The four hits in code (0x0C00DD3E, 0x0C011602, 0x0C011F1A, 0x0C0125F6) read
  records returned by 0x0C019D02(0x34), (0x33) and (0x36), not the common block; the rest are
  in image data.
- So bit 1 is free on the TFT side, and so is bit 0 on the MAIN side only (the TFT meter
  reads bit 0).

Limit, stated plainly: the tracker is static and flow-insensitive. A reader that reached the
record through a pointer stored in RAM would be missed; none of the 19 references to the
record's address does that. The bench procedure checks that nothing visible changes.

## 3. The TX flag 0xFF200B bit 7 [verified]

- The only bit writes to 0xFF200B bit 7 are `bset` at 0x3546E, in the transmit-start
  sequence (with 0xFF2008 bit 7 and 0xFF2011 bit 6, later 0xFF200B bit 6, 0xFF200C bit 7 and
  0xFF2027 bit 7), and `bclr` at 0x358C8, in the transmit-end sequence (with 0xFF2011 bit 6).
  No `mov` stores to 0xFF200B by absolute address.
- 44 instructions test it (`btst #7,@0xFF200B`), among them the frame-0x21 gate 0x2C0D2
  (0x2C0DC; frame 0x21 is not sent while it is set) and the meter D/A selection
  (0x30B78–0x30BC6).
- [inferred] Byte-wide clears of the RAM block at reset also clear it; the patch does not
  depend on that, because it copies the bit every time.

## 4. Hook site, MAIN V02-07 [verified]

| address | bytes | stock instruction |
|---|---|---|
| 0x2CC6E | `47 04` | `beq .+4` (to 0x2CC74; the only branch to 0x2CC74 or 0x2CC76) |
| 0x2CC70 | `7d 20 70 20` | `bset #2,@er2` |
| 0x2CC74 | `0b 72` | `inc.l #1,er2` |
| 0x2CC76 | `f8 02` | `mov.b #2,r0l` (start of byte 3) |
| 0x2CC78 | `6a 30 00 ff 20 4e 73 50` | `btst #5,@0xFF204E:32` |

- **Patch.** 0x2CC74–0x2CC77 becomes `5e 03 e2 20` (`jsr @0x3E220:24`). The routine at
  0x3E220 (18 bytes) is `bld #7,@0xFF200B:32; bst #1,@er2; inc.l #1,er2; mov.b #2,r0l; rts`.
  It writes bit 1 both ways, so a frame buffer that is not cleared first (some of the 25
  callers reuse buffers) never keeps a stale TX bit.
- **State.** It changes only C (and the byte); the next stock instruction is `btst`, which
  sets the flags it needs. er2 and r0l leave exactly as the two replaced instructions left
  them. The `jsr` costs 4 bytes of stack inside 0x2CBAA, which already makes calls.
- **Every frame.** The hook is inside the shared builder, so all 25 frames that carry the
  block get the bit; the TFT copies them all into the same record (§1).
- **Placement.** 0x3E220 is in WS8's block 0x3E200–0x3E2FF of the free flash
  (`../main/code_placement.md` §1). `patches/scope-frame/` (PR #69) uses 0x3E200–0x3E21F; the
  two sets do not overlap and build together.

## 5. Frame 0x20 during TX [inferred]

- The dispatcher in §1 has no test of 0xFF200B; only the frame-0x21 sender is gated by it.
  The stock TFT changes the meter between receive and transmit, and the meter selector is in
  the common block (frame byte 3), which points the same way. [inferred]
- So when TX starts, bit 1 changes, the compare fails and frame 0x20 is resent at once; it
  goes on being resent when anything else in the block changes. [inferred]
- **Not verified:** that frame 0x20 keeps flowing for the whole of a transmission. Bench
  procedure `docs/bench/tx-status-bit.md` checks it, with transmissions into a dummy load
  only.
