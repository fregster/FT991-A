# FT-991A MAIN code placement, calling convention, interrupts and watchdog (WS3 D3.6)

Static analysis of MAIN V02-07 (H8SX/1653, big-endian, flat image with ROM at 0). Nothing
was executed. Every claim is tagged **verified**, **inferred** or **unverified**.

## TL;DR

- **Free flash.** Real data ends at **0x3D807**; 0x3D808–0x5FFFF is 0xFF. [verified]
  - Nothing in MAIN reads 0x3D815–0x7FFFF, and no boot code or self-test checksums the
    flash. The only image checksum is the PC updater's header sum. [verified]
  - **One caveat:** 0x3D80F–0x3D814 is read (an empty second version field), so the free
    floor is **0x3D815**.
  - **Recommended base for new code: 0x3E000.**
- **Calling convention** (Renesas HEW) [verified]:
  - arguments in er0, er1, er2; result in er0;
  - er4–er6 are callee-saved, er0–er3 are scratch;
  - boolean results are returned in the **CCR carry**.
- **Watchdog.** The on-chip WDT runs in **interval mode**: an overflow raises an interrupt
  (vector 81), whose handler restarts MAIN. [verified code; vector identity inferred]
  - It is fed once per main-loop pass by 0x32436.
  - **A new routine must return to the main loop quickly or kick the WDT itself.**
- **Hook.** The main loop (0x278E8) is a flat list of `jsr` calls. The last one (0x2793C,
  `jsr @0x511C`) can be redirected to a routine at 0x3E000 with a 4-byte patch. That
  routine must call 0x511C itself and return. [verified structure; patch inferred]

## 1. Free flash [verified unless tagged]

- **End of data.**
  - The decoded image is 0xFF from 0x3D808 to 0x7FFFF.
  - 0x3D802–0x3D807 is the ASCII version `V02-07`.
  - Code at 0x2FA1C (`mov.l #0x3D80F,er1` and a copy of 6 bytes) and at 0x21C98/0x24ACA
    reads **0x3D80F–0x3D814**, an empty (0xFF) second version or date field.
  - Keep that range 0xFF.
- **No other references.**
  - A scan of every immediate and absolute operand in the full disassembly finds no address
    in 0x3D815–0x7FFFF.
  - Nothing refers to 0x5FFFF, 0x60000 or 0x7FFFF.
  - The one large immediate, `mov.l #0x62E08` at 0x34A00, is a dividend, not an address.
  - Pointer tables were not ruled out exhaustively. An even-aligned search for longwords
    with values in 0x3D808–0x7FFFF finds 230 candidates. Apart from the 0x3D80F–0x3D814
    reads below, the sampled ones are instruction fragments or small-integer data (for
    example 0x00040404 in the table at 0x29C4C), not pointers [inferred].
- **No self-test.**
  - The reset path 0x6CC → 0x278E8 has no flash-summing loop and no compare against a stored
    checksum.
  - The flash-programming registers are never touched at run time. Reprogramming happens
    only through the boot-mode updater.
  - The header `CHECK SUM` covers 0x00000–0x5FFFF and is **recomputed by our encoder**
    (`analysis/main/NOTES.md` §4). So new code in the gap is acceptable as long as the image
    is re-encoded with the new sum.
- **Boot details:**
  - SP = 0xFFC000; VBR = 0; SBR = 0xFFFFFF00.
  - Interrupts are masked (`ldc #0x80,ccr`, `ldc #7,exr`) until 0x734 (`ldc #0,exr`), so
    interrupt control mode 2 with EXR priorities is used [inferred].
  - 0x98A zeroes RAM 0xFF2002–0xFFBFE0.
  - 0xBAC applies a sparse {address, byte} initialisation table at 0xC7E and sets up the
    clocks, the bus and the WDT. There is no large ROM-to-RAM .data copy.
  - Unused vectors point at 0x400 = `bra 0x6CC`, so **a stray interrupt restarts the
    firmware**.

## 2. Calling convention [verified]

| item | rule |
|---|---|
| arguments | er0, er1, er2 (narrow values in r0l/r0/r1l…), then the stack. Example: copy 0x2C41A takes `er1` = source, `er2` = destination, r0h = count |
| result | er0 (or r0/r0l). **Status in CCR carry:** `orc #1,ccr; rts` = true/OK and `andc #0xFE,ccr; rts` = false; there are more than 300 such sites (e.g. 0x1146A/0x1146E, 0x20ABC) |
| callee-saved | er4, er5, er6, saved as `mov.l erN,@-er7` and restored as `mov.l @er7+,erN` (e.g. 0x251F0). No `stm`/`ldm` anywhere |
| scratch | er0–er3 |
| stack | er7, full-descending; `jsr`/`rts` with 24-bit absolute calls (`5E aa aa aa`) |
| switch | `jsr 0x2C38E` with an inline table: word max index, then longword targets. The helper pops the return address as the table pointer, so a table can be relocated by replacing that `jsr` with a `jmp` to a copy (`menu.md`) |

## 3. Interrupt context [verified unless tagged]

- ISRs save only what they use (`mov.l erN,@-er7` … `rte`). There are 72 `rte`.
- **Tick ISR 0x3232A** (vector 101):
  - It saves r0, increments the tick bytes 0xFF23F8 and 0xFF23FF and clears the source
    flag (bit 0 of 0xFFFFF5).
  - Its period is unknown. The CAT inter-character timeout table (10/100/1000/3000) matches
    the CAT TOT menu in ms, which suggests a 1 ms tick [inferred].
  - 0xFF23FA, the "elapsed ticks" byte that many main-loop tasks subtract, is updated by the
    task-level service 0x3236A.
- **Serial ISRs:**

  | channel | vectors | role |
  |---|---|---|
  | SCI0 | 144–146 | CAT port 2 |
  | SCI2 | 152–154 | DSP link |
  | SCI4 | 160–162 | CAT port 1 |
  | SCI5 | 220–222 | TFT |

  All are short buffer movers. Heavy work runs at task level.
- New code should run **at task level** (from the main loop), not from an ISR.

## 4. Watchdog [verified code; timing inferred]

- **Set-up** at 0xC54–0xC76:
  - TCSR ← 0x06 (stop), then RSTCSR clear (0xA500) and RSTCSR ← 0x40 (0x5A40);
  - then **TCSR ← 0x26**, i.e. TME = 1, WT/IT = 0 (**interval-timer mode**), CKS = 6.
  - In interval mode an overflow raises the WOVI interrupt rather than a hardware reset
    [inferred from the H8SX WDT definition].
  - Vector 81 points to **0x6C2**, which writes TCSR ← 0x00 (`mov.w #0xA500,@0xFFFFA4`) and
    falls into the reset code at 0x6CC: a software restart. That vector 81 is WOVI on the
    H8SX/1650 is [inferred]. The DSP-link error path also jumps to 0x6C2
    (`dsp_link.md` §2).
- **Kick:** 0x32436 writes `0x5A00` to 0xFFFFA4 (TCNT ← 0).
  - It is called from the task-level service 0x3236A, reached from the second main-loop
    stage (0x300A4).
  - It is also called many times during initialisation (e.g. 0x494, 0x56C, 0x9D2).
- **Timeout:**
  - If CKS = 6 is Pφ/32768 as in the H8S-family WDT, 256 counts at Pφ = 22.1184 MHz is
    **about 0.38 s** [unverified: clock divider table not checked against the H8SX/1653
    manual].
  - Rule for WS7: **keep any new main-loop stage well under 100 ms**, or call
    `jsr @0x32436` (`5E 03 24 36`) inside long loops.
- No external watchdog pin toggling was found [inferred].

## 5. Main loop and a test-routine hook [verified structure]

- 0x278E8 is a cooperative super-loop of 22 `jsr @abs:24` stages ending in
  `bra 0x278E8` at 0x27940:
  - the first stages are 0xFFC and 0x300A4 (task service and WDT);
  - 0x55D2 is the DSP-link service;
  - 0x2BFD4 is the scope sweep;
  - 0x253D8 and 0x2596E are the CAT ports;
  - 0x511C is the last stage.
- No register value is live between stages, since each stage reloads its state from RAM
  [inferred from the stage entries].
- **Hook for a test routine** [inferred, for WS7 to bench-test]:
  1. Patch 0x2793C `5E 00 51 1C` (`jsr @0x511C`) → `5E 03 E0 00` (`jsr @0x3E000`).
  2. At 0x3E000, do the work and then `jmp @0x511C` (`5A 00 51 1C`), so 0x511C's `rts`
     returns to the loop. Alternatively, `jsr @0x511C` then `rts`.
  3. The routine may use er0–er6 and must preserve er7. It must stay short (§4) and must
     not enable or disable interrupts.
  4. A first bench test should be observable and harmless, for example a routine that
     answers a new vendor CAT read command, or one that changes a display element. It needs
     a WS9 bench procedure.

## 6. RAM

- On-chip RAM is 0xFF2000–0xFFBFFF; the stack grows down from 0xFFC000. [verified]
- Absolute references are dense in 0xFF2000–0xFF37FF, 0xFF8FF4–0xFF9xxx and
  0xFFB1xx–0xFFB4xx. [verified]
- **Candidate free RAM** [inferred, not safe to rely on yet]:
  - 0xFF3800–0xFF63B5 and 0xFF63F3–0xFF8FF3 have no absolute or immediate reference except
    the CAT port-1 transmit buffer at **0xFF63B7** (60 bytes).
  - Buffers reached through computed pointers would not show up in this scan, so check by
    tracing every `mov.l #0xFFxxxx` base before use.
  - Avoid 0xFFB800–0xFFBFFF: it is next to the stack, whose depth is unknown.
- For new **settings** (persistent), use the menu block instead (`menu.md` §5).

## 7. Open questions

- The exact WDT clock divider (H8SX/1653 manual) and the tick period.
- Maximum stack depth.
- A full indirect-access audit of the candidate free RAM.
