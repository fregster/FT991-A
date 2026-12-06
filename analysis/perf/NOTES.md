# WS10 D10.0: second pass on the binaries (DSP, TFT, MAIN)

Date: 2026-12-02. Static analysis only: nothing was executed, flashed or sent to a radio.
Tags follow `CLAUDE.md` rule 6: **verified** (read from the bytes or the listing),
**inferred** (strong reasoning, or a figure from TI/Renesas documentation not re-derived
here), **unverified** (a hypothesis to check).

## 0. Inputs and method

- Firmware identified by SHA-256 against `src/ft991a/known_files.py` [verified]:
  DSP V01.12 `56e94400…`, MAIN V02.07 `17e24a1a…`, TFT V02.00 `7df2119c…`.
- DSP listing: the existing `analysis/dsp/out/text_stock.dis`. Its source image
  `out/stock/l2_flat_11800000.bin` was re-checked against every section of the pinned
  `.dat`: all 8 sections match byte for byte [verified]. All of `.text`
  (0x11802200–0x118172DF) is in the listing.
- TFT listing: the existing `analysis/tft/out/tft_sh2a.dis` (SH-2A, big-endian). Raw
  pointer searches ran on the pinned `.bin`.
- MAIN: the pinned `.SFL` was decoded again with `analysis/main/scripts/sfl_decode.py`.
  The result is identical to `analysis/main/out/stock.bin` (SHA-256 `65ac45c0…`) [verified].
  It was disassembled with GNU objdump (`h8300sx`) into a scratch file, not committed.
- Cycle counts use the D2.3 rules (`analysis/dsp/NOTES.md` §11.1): one cycle per execute
  packet, `nop n` = n, and a load in a protected packet costs 4 more cycles.
- Small scratch scripts (a section-match check and an address-range scanner over MVK low
  halves and raw 32-bit words) were run with `python -I` and are not committed.

## 1. Results against the brief's "first-pass findings"

| # | first-pass finding | result | tag |
|---|---|---|---|
| F1 | `lms()` costs about 28 cycles/tap, ~177.5k per block, and runs with DNR off | **confirmed**: 28 cycles/tap, about 34 per sample of overhead, so 48 × (34 + 28 × 128) ≈ 173.7k for `lms()` alone. It is called on every block (§2.4, §3.1) | verified |
| F1a | the 28 cycles come from "protected-load packets" | **refuted**: the tap loop has no protected packet. The 28 cycles are 11 issue packets plus 17 cycles of explicit NOPs in a fully serial, non-pipelined schedule. Only the per-sample clip packet (0x1180D9C0) is protected (§2.2) | verified |
| F2 | per-tap order `w = A·(w + g1·(mu·x)); y += w·x`, one sequential accumulator | **confirmed**, including `g1 = beta·e_prev`, y starting at +0.0, and y and e clipped to ±10 (§2.1, §2.3) | verified |
| F3 | an identical rewrite is bounded at ~4 cycles/tap (~28k per block, ~150k saved) | **confirmed as an estimate**: about 548 cycles per sample, so ≈ 26.5–27k per block, saving ≈ 147k cycles/block (≈ 10 % of 1,474,560) (§2.5) | inferred |
| F4 | the DSP main loop busy-waits for the block flag, with no `idle` | **confirmed, with a correction**: there is no IDLE opcode anywhere in the image. The wait is the main loop itself, a tight poll of `0x1180EB20; 0x11804A84`. 0x11804A84 does not spin: it returns at once while the flag is clear (§4) | verified |
| F5 | the command handler 0x1180EB20 takes ≤ 1 byte per call | **confirmed**: one call to the driver 0x1180F3F4 per call (§5.3) | verified |
| F6 | the main loop makes one pass per 4 ms block, so a 3-byte write takes 8–12 ms to acknowledge | **refuted**: between blocks the loop makes thousands of passes. Bytes are buffered by INT6 and wait at most for the time the chain runs, about 1–2 ms. D10.3 has almost nothing left to gain (§4.3, §5) | verified (structure); inferred (times) |
| F7 | on OFF→ON the LMS runs on the weights evolved while off, then the reset, then a fade from 0; the fade weights that block by ≤ 0.0047 | **confirmed** from the code, with the exact order and state list in §3 | verified |
| F8 | the waterfall scroll is 28 memmoves of 598 B in IRQ1 at each sweep start | **confirmed**: 16,744 B per sweep, all on the 32-bit shift-merge path (§6.1) | verified |
| F9 (D10.7 premise) | full-frame (153,600 B) DMA copies are frequent | **refuted**: the only full-frame routine, 0x0C003204, is never referenced. Every live caller copies a rectangle row by row (§6.3) | verified (references) |

## 2. DSP `lms()` 0x1180D900–0x1180DA0B

### 2.1 Arguments and registers [verified]

C6000 ABI argument order A4, B4, A6, B6, A8, B8, A10, B10, A12. The call at 0x1180DC90 from
`dnr_process` passes:

| arg | reg | value at the call | meaning |
|---|---|---|---|
| 1 | A4 | 0x1182FDD8 | x history (prefiltered input; 128 old + 48 new floats) |
| 2 | B4 | 0x1182F7D8 | weights w[128] |
| 3 | A6 | 0x118301D8 | d[48], the delay-line output |
| 4 | B6 | 0x1182FBD8 | e[48] out |
| 5 | A8 | 0x1182F9D8 | y[48] out |
| 6 | B8 | beta | B[level] or 0.2·B[level] (§3.1) |
| 7 | A10 | `*(0x1182F5BC)` | e_prev |
| 8 | B10 | 128 | taps |
| 9 | A12 | 48 | samples |

`mu` is loaded from DP+404 and `A` from DP+400 at the start of every sample. DP+404 is
written only by `.cinit` (record at 0x1181A8AC); no code stores to it [verified]. Sample n
uses x[n..n+127], so the highest index read is 174.

### 2.1a Registers `dnr_process` keeps across the call [verified]

Stock `lms()` (0x1180D900–0x1180DA0B) writes only A0, A1, A3–A9, B0–B9 and B16–B18; it
saves and restores B10 on the stack and returns through B3, which it keeps in A1. The TI
compiler used that: `dnr_process` (0x1180DA0C–0x1180DE77) sets A2, A16, A17, B19 and B20
before the `callp` at 0x1180DC90 (0x1180DBD8–0x1180DC88) and reads them after it, before
any write:

| Register | Set before the call | First read after it | Use |
|---|---|---|---|
| B20 | 0x1180DC58/74: 0x1182FDD8, the x history | 0x1180DCA8 `or b20,b21`; 0x1180DCC2 `mv b20,b4` | the 128-word history shift (SPLOOPD copy) |
| A2 | 0x1180DC78 `add -4,a6,a2` | 0x1180DCB4 `mv a2,b7` (then `stw a4,*b7`); 0x1180DD90 `add a2,b19,a2` | the `e_prev` store; the gain pointer |
| A16 | 0x1180DC60/70: 0x1182F7D8, the weights | 0x1180DCF6 `mv a16,b5` | the OFF→ON weight reset (STDW SPLOOPD) |
| A17 | 0x1180DC68/7C: 0x1182F9D8, y_out | 0x1180DD78 `sub a17,a13,a0`; 0x1180DD98, 0x1180DE10 | the crossfade's `y` pointer |
| B19 | 0x1180DBD8 `add 4,a11,b19`: 0x1182F5C8 | 0x1180DD36 `mv b19,b5`; 0x1180DD90 | the reset; the gain pointer |

`dnr_process` names no other register outside stock `lms()`'s set and the callee-saved
A10–A15, B10–B15, except B21, which it writes (0x1180DCA8) before reading. So any `lms()`
replacement must hand A2, A16, A17, B19 and B20 back unchanged, although the ABI calls
them scratch. `tests/golden/test_perf_lms.py`,
`test_dnr_process_keeps_these_registers_across_the_call` (firmware), derives the set from
the listing, and every `lms()` proof checks it (`CALLER_LIVE`).

History: perf-lms (D10.1/D10.4) and the NLMS path of `lms_entry` (D11.3) first wrote
these registers, and the round-C image DF lost its DNR audio on the radio (2026-12-05:
silence with bursts at NLMS level 1, saturation at level 4, persistent mute). Run block by
block in our C674x interpreter, the DF image faulted in `dnr_process` right after the call
(an unaligned load through B20 at 0x1180DCC8 on the NLMS path; an unaligned STDW through
A16 at 0x1180DD0C on the stage-A path's OFF→ON reset). perf-lms now uses A6, A8, B5 and B7
instead and perf-lms-dnroff B1 for the latch; `lms_entry` saves the five (and B3) in a
24-byte stack frame around the NLMS kernel.

### 2.2 Inner tap loop 0x1180D974–0x1180D9B7 [verified]

The fetch-packet header is the last word of each 8-word packet. Headers 0xE8000000
(0x1180D97C, 0x1180D99C) and 0xE0200000 (0x1180D9BC) have the PROT bit (20) clear. Only
0xE2100000 (0x1180D9DC, the per-sample clip packet) sets it.

Schedule per tap, with the cycle count in brackets:

```
d974 mpysp a7,a5,a5      ; t1 = mu*x               [1]
d978 ldw *b4,b1 / d97a add -1,a0   ; w, tap count  [2]
d980 nop 1 / d984 mpysp a8,a5,a5 ; t2 = g1*t1      [2]
d988 nop 4 / d98c addsp b1,a5,b16 ; t3 = w + t2    [5]
d990 nop 3 / d994 mpysp b2,b16,b1 ; w' = A*t3      [4]
d998 nop 3 / d99a stw b1,*b4++    ; store w'       [4]
d9a0 ldw *a4++,a5 / d9a2 nop 3 / d9a4 [a0] b d974 ; reload x   [5]
d9a8 mpysp b1,a5,b16 || ldw *a4,a5 ; p = w'*x, next x   [1]
d9b0 nop 3 / d9b4 addsp b16,b3,b3  ; y = p + y     [4]
```

That is 28 cycles, with 17 of them NOPs. x is loaded twice per tap.

### 2.3 Per-sample part [verified]

- `g1 = beta·e_prev` (`mpysp a9,b3,a8`, packet at 0x1180D94C). For the first sample of a
  block, e_prev is the A10 argument. After that it is the clipped e of the previous sample.
- `y` starts as `+0.0` (`or 0,b18,b3`, B18 = 0). The first add is therefore `0.0 + p0`,
  which matters for `p0 = −0.0`.
- Clip (0x1180D9C0–0x1180D9EC), with B8 = 0x41200000 (+10) and B9 = 0xC1200000 (−10):

  ```
  cmpgtsp b3,b8,b1 ; [b1] or 0,b8,b3      ; y > 10  -> 10
  cmpltsp b3,b9,b1 ; [b1] or 0,b9,b3      ; y < -10 -> -10
  stw b3,*b7++ ; ldw *b6++,b1 ; subsp b1,b3,b3   ; store y; e = d - y
  ```

  e is then clipped with the same two pairs and stored to `*b5++`. A NaN passes both
  compares unchanged. e is computed from the clipped y.
- Return value: A4 = the last clipped e. The caller stores it to 0x1182F5BC (in the packet
  at 0x1180DCC0).
- Per-sample overhead is about 34 cycles: 7 at the top, 3 for the `nop 3` after the taps,
  14 for the protected clip packet and 10 for the second clip and the loop branch. This
  matches D2.3's 35.

### 2.4 Memory written by `lms()` [verified]

Only w[0..127] (`stw b1,*b4++`), y[0..47] and e[0..47], plus its own stack slot for B10.
It reads x, d, DP+400 and DP+404.

### 2.5 Cycle floor for an identical rewrite [inferred]

The constraints are the single accumulator and the e→g1 dependency between samples. TI
lists ADDSP and MPYSP at 4 cycles (3 delay slots) on C674x; that comes from TI
documentation and was not re-derived here.

- Serial chain per sample: `g1` MPYSP (4) → `g1·t1` MPYSP (4) → ADDSP (4) → `A·t3`
  MPYSP (4) → `w'·x` MPYSP (4) → 128 dependent ADDSPs (512) → clip y (~6) → SUBSP (4) →
  clip e (~6). That is ≈ 548 cycles per sample.
- `t1 = mu·x` does not depend on e. Computing it ahead (or once per x value per block) gives
  the same bits, because the same MPYSP gets the same operands (mu is constant, §2.1).
- Resources per tap: 4 MPYSP (3 if `mu·x` is hoisted) on two .M units, 2 ADDSP, 2 loads
  and 1 store. All of these fit in the 4-cycle slot, so the loop is chain-bound.
- Result: 48 × ~548 + call overhead ≈ **26.5–27k cycles per block, against 173.7k: about
  147k saved**, ≈ 10 % of the budget.

Rules for D10.1 that follow from §2.2–§2.3:

- keep one accumulator starting at +0.0;
- keep the MPYSP/ADDSP/SUBSP/CMPGTSP/CMPLTSP instruction types and their src1/src2 placement
  (so NaN and denormal handling cannot differ);
- clip y before computing e;
- still write w, y and e and return the clipped e;
- use no reassociation and no partial sums.

### 2.6 D10.1 result: the SPLOOP rewrite (`patches/perf-lms/`)

- **Stock equals the reference model** [verified, `tests/golden/test_perf_lms.py`]. A
  C674x interpreter (`tests/c674x_emu.py`) executes the stock listing at
  0x1180D900–0x1180DA1F on symbolic inputs at the real buffer addresses. The resulting
  operation graphs for the return value and every written word of `w`, `y` and `e` are
  identical to the model in §2.2–§2.3. This holds for 128×48 and for eight edge trip
  counts, including zero and negative ones. Stock writes nothing else apart from its own
  stack slot for B10, and it restores B10. This turns §2.1–§2.4 from a reading of the
  listing into an executed check.
- **The rewrite equals the same model** [verified, same test], so it equals stock. On
  random float32 data the two runs are also bit-identical.
- **Cycles in the model** [verified for the model; the model omits L2 bank conflicts and
  stalls]: per 48-sample block, stock takes 179,870 cycles and the rewrite 26,795. That is
  6.7 times fewer, about 153k cycles saved. Per sample it is 3,761 cycles against 569. The
  §2.5 estimate (≈ 548 per sample, 173.7k per block) was close.
- **Float rounding mode** [verified]. c_int00 writes FADCR = FMCR = 0 at 0x11816DF8 and
  0x11816DFC, which is round to nearest on every .L and .M unit. These are the only writes
  to either register in `.text`. The rewrite runs its float operations on .L1 and .M1,
  where stock used .L2, .M1 and .M2, so this is what makes the change of side safe.
- **SPLOOP already in use here** [verified]. `.text` holds 194 SPLOOP/SPLOOPD
  instructions, six of them inside `dnr_process` itself (the first at 0x1180DB84). The
  interrupt handlers therefore already meet SPRUFE8B §7.13's loop-buffer rules.
- **Interrupt latency** [inferred from SPRUFE8B §7.13]. An interrupt during the tap loop is
  taken at the next stage boundary, after the epilog drains. That is up to about 29
  cycles, against at most the 5 branch delay slots in stock's loop. Interrupts are also
  held off for the last ⌈29/4⌉ + 3 = 11 iterations (44 cycles) plus the epilog, once per
  sample. That is about 70 cycles, well under a microsecond. Even at the 1-byte UART FIFO
  trigger (§5.1), one character time is far longer.

## 3. DSP `dnr_process` 0x1180DA0C: OFF→ON order and the D10.4 state list

### 3.1 Order of operations in one call [verified]

1. **Level latch.** Read the s16 `param_dnr_level` 0x11832096. If it differs from
   `latched` (0x1182F5C4), store it there. `level = latched`, clamped to 15.
2. **Prefilter.** 6 × biquad 0x11811AA8 on `buf` into a stack temporary. Its states are at
   0x1182F578 + 8k, k = 0..5.
3. **Delay line and history.** Each prefiltered sample is written into the 32-entry ring
   0x1182F5D8 (index u16 at 0x1182F5C0). The value read from the ring goes to
   d = 0x118301D8[48]. The prefiltered block is also copied to 0x1182FFD8, the new part of
   x (SPLOOP at 0x1180DB84).
4. **Step and kick.** If `level ≥ 8` and the counter 0x1182F5C8 < 24000, then
   `beta = B[level]` and counter += 48. Otherwise `beta = 0.2·B[level]` and counter = 24000.
   beta is stored at 0x1182F5B8.
5. **`A = A_tab[level]`** is stored to DP+400 *in the same execute packet* as the
   `callp 0x1180D900` at 0x1180DC90. That packet also loads e_prev into A10.
6. **`lms()`**, whatever the level. On return, A4 (the last e) is stored to 0x1182F5BC.
7. **History shift.** x[0..126] = x[48..174] (SPLOOPD, 127 words).
8. **Transition test.** `prev` is the u16 at 0x1182F5C6.
   - If `prev == latched`, skip to step 10.
   - If `prev ≠ 0`, go to step 9 (a level change while on, or ON→OFF).
   - Otherwise this is **OFF→ON. Reset:** weights[128] = 0; g (0x1182F5D0) = 0;
     e_prev (0x1182F5BC) = 0; the kick counter (0x1182F5C8) = 0; 0x1182F5CC = 0;
     u16 0x1182F5C2 = 0; 0x1182F5B8 = 1e-4 (0x38D1B717); the prefilter states
     0x1182F578… are zeroed.
9. `prev = latched`.
10. **Bypass.** If `latched == 0`, return with `buf` unchanged.
11. **Cross-fade** (two copies of the loop, chosen by an alias check): for each n,
    `out = g·y[n] + (1−g)·buf[n]` (`addsp b6,a3` with b6 = y·g and a3 = (1−g)·x), then
    `g = min(g + 1e-4, 1.0)`. g is written back to 0x1182F5D0.

So the brief's order is right. In the OFF→ON block, `lms()` (step 6) runs with the weights
and e_prev left over from the OFF period, and only then are they reset (step 8). The fade
starts at g = 0: sample k of that block mixes y at g ≈ k·1e-4, at most ≈ 0.0047 for k = 47.

### 3.2 Who else reads the LMS state [verified for direct addresses]

The address-range scan (MVK low halves with an 0x1182 high half, plus raw 32-bit words)
finds 0x1182F9D8 (y) and 0x1182FBD8 (e) formed only in `dnr_process` and in the
initialiser 0x1180D800. 0x1182F578–0x1182F5DF is formed only in `dnr_process` and
0x1180D760/0x1180D800. Hits outside those (0x11807F84, 0x1180D198, 0x11803DF8, …) are
integer constants with other high halves. Indexed access from other bases is not modelled
[inferred: none]. The e[48] array is written but never read.

### 3.3 What a skip-while-off variant (D10.4) must keep [verified, from §3.1–§3.2]

Make only the `callp 0x1180D900` at 0x1180DC90 conditional: retarget its displacement to a
wrapper and leave the rest of `dnr_process` stock. Then everything in steps 1–5 and 7–11
keeps running unchanged:

- the prefilter states 0x1182F578–0x1182F5A7;
- the delay ring 0x1182F5D8[32] and its index 0x1182F5C0;
- d 0x118301D8[48] and the x history 0x1182FDD8 (new block copied in, then shifted);
- the latch 0x1182F5C4 and `prev` 0x1182F5C6;
- the kick counter 0x1182F5C8, beta 0x1182F5B8 and DP+400.

Wrapper rules:

1. **Skip condition.** Skip exactly when `*(u16*)0x1182F5C4 == 0`, the same value the stock
   bypass tests (step 10, read at 0x1180DCE0).
2. **Return A4 = A10** when skipping. The caller stores A4 to e_prev; returning anything
   else changes e_prev.
3. The DP+400 store and the A10 load sit in the `callp` packet, so a displacement-only
   retarget keeps them.

What then differs from stock:

- While off, w, e_prev, y and e stop evolving. They are only consumed in the next OFF→ON
  block: the LMS runs there (level ≠ 0) on the frozen state instead of the evolved state.
- After that block the reset clears w and e_prev in both versions, so they agree again.
- The output difference is confined to the 48 samples of that block:
  `|Δout[k]| ≤ g_k·|Δy[k]| ≤ (k·1e-4)·20`, because y is clipped to ±10.
- No other state differs (§3.2). [verified state flow; the bound is arithmetic]

Saving: about 174k cycles per OFF block on stock code, about 27k after D10.1 [inferred].

### 3.4 D10.4 result: `patches/perf-lms/perf-lms-dnroff.toml`

- **Placement** [verified]. A wrapper on the `callp` at 0x1180DC90 would need code space. The
  gap is usable only by growing the 0x1181EAC4 record from 0x1181EB24, which `dnr-v2a` and
  `dsp-noop-hook` already do. Two sets that both grow it cannot be built together, and
  adding a new record is unverified (`analysis/dsp/NOTES.md` §7.3). The skip therefore sits
  inside the D10.1 routine: `ldhu *A11,A2` plus `[!A2] b ret` in place of the `nop 1`
  before `SPLOOP`, exactly 256 bytes. It replaces `perf-lms.toml` rather than adding to it.
- **A11 at the call** [verified]. `dnr_process` sets A11 = 0x1182F5C4 at 0x1180DA10/14.
  Nothing between there and 0x1180DC90 writes A11, and the only callee, the biquad
  0x11811AA8, never names A11 and calls nothing (test
  `test_a11_holds_the_latch_address_at_the_call`).
- **Branch around the loop** [verified: SPRUFE8B §7.14, example 7-16]. A taken branch while
  the buffer is active idles it, and execution continues at the target. The model executes
  the loop's first 4 cycles (one `ldw`, no store) before the branch lands.
- **Bound** [verified on the host model]. `lab/tests/test_lab_dnr_skip_while_off.py` checks,
  block by block, that only the OFF→ON block differs, by at most `(k·fade_step)·20`
  (×3.1622777 for stage A's output scaling). This holds for the stock, third-party,
  FTDX10-table and stage-A variants. The bound is reached: at level 0 the stock step
  B[0] = 0.5 drives |w| to about 15–60 while off, so stock's own evolved y is on a clip
  rail in that block.
- Cycles while off: under 40 per block, against 26,795 for perf-lms and about 180k for stock.

## 4. DSP main loop, block flag and IDLE

### 4.1 Structure [verified]

```
11815030 mvc csr,b0 / set b0,0,0,b0 / mvc b0,csr   ; GIE on
11815040 callp 0x1180eb20,b3    ; command handler (UART poll)
11815044 callp 0x11804a84,b3    ; receive task
11815048 nop 1 ×4 / 11815050 b 0x11815040
```

- **0x11804A84 does not wait.** It loads the u16 flag at 0x11825C9C and branches to its
  epilogue 0x11804CC0 if it is 0 (`[!a0] bnop 0x11804cc0,5` at 0x11804A98). Otherwise it
  stores bit 17 to GPIO 0x01E26018, clears the flag (0x11804AC0), and runs the mode reset
  and the chain 0x11808C20.
- **Who sets the flag.** INT5 keeps a u16 counter at 0x11825C98 (base 0x11825C88 + 16,
  formed at 0x11803D24). On the 12th interrupt it swaps the ping/pong pointers (DP+52…72),
  zeroes the counter and stores 1 to the flag at 0x11825C9C (0x118044F8/0x1180450C).
- **No IDLE.** The 32-bit IDLE opcode (0x0001E000, ignoring the p-bit) occurs nowhere in
  the loaded image, and the listing has no `idle` mnemonic [verified]. The 8 KB resident
  region 0x11800000–0x11801FFF is not in the `.dat` and was not checked; the main loop
  never calls into it.

### 4.2 Consequence for D10.2 [inferred]

The CPU never sleeps. Between blocks it runs `eb20; 4a84` back to back. When nothing is
waiting, a pass costs on the order of a hundred to a few hundred cycles (two save/restore
helper calls, the driver count test, the unsolicited-flag scan at 0x1180ECC4…; not counted
exactly). The ~60 % of the budget that D2.3 leaves free is spent polling.

The natural IDLE point is a wrapper on the `callp 0x11804A84` at 0x11815044 (or on the
loop's back edge): after the stock call, IDLE if the block flag is 0 **and the UART receive
count (0x1183336E) is 0**. Wake sources are INT5 (every 333 µs), INT6 (UART receive and
transmit), INT4, INT7 and INT8.

- **Lost wake-up.** If an interrupt lands between the test and the IDLE, the next INT5
  wakes the CPU at most 333 µs later. The chain has more than 2 ms of slack, and a UART
  byte would wait at most 333 µs, so this can be tolerated [inferred].
- **Resolved (D10.2).** IDLE "terminates upon servicing an interrupt" (SPRUFE8B, IDLE).
  With GIE = 0 no interrupt is serviced, so IDLE never ends and a strictly race-free form
  does not exist [verified: SPRUFE8B]. The lost-wake-up bound above therefore stands.

### 4.3 Passes per block [inferred]

The chain itself takes about 370k cycles of main-loop time (575k minus ~204k in INT5,
D2.3), roughly 1.0–1.2 ms of wall time with interrupts, and up to about 2 ms in CW worst
case. During that time no byte is taken. For the rest of the 4 ms the handler is polled
continuously.

### 4.4 D10.2 result: `patches/perf-idle/`

- **Hook point** [verified]. This is the receive task's flag-0 exit
  (`[!a0] bnop 0x11804cc0,5` at 0x11804A98), retargeted, not the main-loop call. Only
  that branch's displacement changes.
- **Code space** [verified: `tests/golden/test_perf_idle.py`]. The code sits in two 28-byte
  compiler-alignment pads after tail calls to the restore helper 0x11817240, at
  0x11804CC4 and 0x1180FC24. They are dead in stock: the helper returns through the
  reloaded B3, never A3, and the NOTES §7.4 reference scan finds nothing reaching them
  (positive controls included).
  - Every pad in `.text` is at most 7 words, and the check is 11 instructions, hence two pads.
  - No `.dat` record is added or grown.
- **Condition** [verified: model]. IDLE only when the UART receive count is 0, CSR.GIE = 1,
  IER bit 1 (NMIE) = 1 and IER bit 5 (INT5) = 1. Otherwise it takes the stock restore tail.
  The model checks all 96 combinations (4 counts × GIE × NMIE × INT5 × 3 block flags) from
  the built image.
  - **NMIE** (coordinator review of #119). With IER.NMIE = 0 no maskable interrupt is
    serviced (TI SPRUFE8B, interrupt chapter), so IDLE would never end, exactly as with
    GIE = 0. Stock never clears NMIE on this path as far as read, but the check costs one
    instruction and only adds a reason not to sleep, so it cannot make the set less safe.
  - It is done with predicated EXTUs: `and 1,b0,b1` (GIE), `[b1] extu b2,26,31,b1`
    (INT5), `[b1] extu b2,30,31,b1` (NMIE), then `[!b1] mvk 1,a1`. That is one word fewer
    per condition than two predicated MVKs, so PAD2 still fits in one fetch packet.
- **UART** [verified: §5.1–5.3]. The read routine 0x1180F3F4 reads only the RAM ring and
  count, and the FIFO trigger is 1 byte, so every byte raises INT6.
- **SPRUFE8B rules used** [verified]: IDLE ends when an interrupt is serviced; it returns to
  the next packet unless the interrupt hits IDLE's first cycle; BNOP's NOPs are inserted
  whatever its predicate; branch delay slots cannot be interrupted.
- **Lost wake-up** [inferred]: at most one INT5 period (about 333 µs) of extra latency,
  for the chain or for a command byte. No byte is lost.
- **Cost** [inferred]: about 13 cycles more per idle pass, against sleeping for the rest
  of the 4 ms block.

## 5. DSP UART link

### 5.1 Init 0x1180F1F4–0x1180F24C [verified writes; register names from TI documentation]

| register | write | meaning |
|---|---|---|
| PWREMU_MGMT 0x01C42030 | 0x6001 | |
| MDR 0x01C42034 | 0 | ×16 oversampling |
| DLL/DLH | 44/1 | divisor 300, 38,400 baud |
| LCR | 3 | 8N1 |
| FCR | 7 then 1 | **16-byte FIFOs enabled, RX trigger at 1 byte** |

### 5.2 INT6 0x1180F454 [verified]

- It saves all registers, reads IIR 0x01C42008, and loops while an interrupt is pending.
- For IDs 2 or 6 (receive data, receive timeout) it reads one byte from RBR 0x01C42000 into
  a **32-byte ring at 0x11833370**. The write index is u16 0x1183336C, masked `& 31`
  (`extu …,27,27`). It then does `count++` at 0x1183336E.
- **There is no full check:** a 33rd unread byte would overwrite the oldest. With at most
  ~8 bytes arriving while the chain runs (2 ms / 260 µs per byte), this does not happen in
  practice [inferred].
- Transmit goes through a second ring. `send` 0x1180F2E0 queues a byte and primes THR when
  the transmitter is idle; THR-empty interrupts drain the rest. **No busy-wait on TX**
  [verified: no backward branch in 0x1180F2E0].

### 5.3 Driver 0x1180F3F4 and the handler [verified]

- The driver returns −1 if count is 0. Otherwise it returns `ring[rd]`, sets
  `rd = (rd + 1) & 31` (u16 0x1183336A), and decrements count under `dint`. It then
  **sets** GIE rather than restoring it.
- 0x1180EB20 makes exactly one call to the driver (0x1180EB24; that is the only `callp` to
  0x1180F3F4 in `.text`). It processes at most one byte per call.

### 5.4 Acknowledge latency and D10.3 [inferred]

A 3-byte write takes 781 µs on the wire. The 0x06 acknowledgement is queued when the third
byte is processed:

- **at once** (within one poll pass, about a microsecond) if that byte arrives while the
  loop is polling;
- **after the chain**, at most about 1–2 ms later, if it arrives while the chain runs.

Bytes queued during the chain are then drained at one per pass, a few hundred cycles
apart. A "drain all" wrapper (D10.3) would therefore save microseconds, not the 8–12 ms the
first pass estimated. The real cap is the chain's run time, which only D10.1 shortens.

## 6. TFT (SH-2A)

### 6.1 Waterfall scroll and memmove 0x0C01DEFC [verified]

- **The loop** is 0x0C015F44–0x0C015F86. For i = 0..27 it calls
  `memmove(base + (28−i)·598, base + (27−i)·598, 598)` with base 0x0C3146B8, so 28 × 598 B
  = 16,744 B per sweep, inside IRQ1.
- **Listing artefact.** objdump decodes 0x0C01DEFA as a 4-byte `movi20` and hides the entry
  point. The real first instruction at 0x0C01DEFC is `e2 18` = `mov #24,r2`, then
  `cmp/hs r2,r6`. A copy of 24 bytes or more first copies single bytes until the source is
  4-aligned. It then takes 0x0C01E1EE if the destination is also aligned, otherwise the
  shift-merge path 0x0C01DFAE.
- **Path taken.** The base is 4-aligned and 598 ≡ 2 (mod 4), so source and destination
  always differ by 2 mod 4. **Every one of the 28 calls takes 0x0C01DFAE with a 16-bit
  offset**, i.e. the loop at 0x0C01E0B2–0x0C01E0EA: four `mov.l` loads, four `mov.l`
  stores and `shlr16`/`shll16`/`or` merging, 16 bytes per pass, 29 instructions. **It
  copies words, not bytes.**
- **Cost** [inferred]: 37 passes plus edges per call, about 1.0–1.5k cycles before memory
  stalls, so roughly 30–45k cycles per sweep. That is about 0.2–0.3 ms inside IRQ1 at
  144 MHz; the TFT clock is unverified.

### 6.2 Column painters [verified instruction counts; cycles inferred]

- 0x0C015A12 (59 rows) and 0x0C015C54 (29 rows) have the same shape. Each pixel takes
  about 38 instructions, because the code is unoptimised compiled C:
  - two `mulr` (row·59·2 for the bitmap, row·598 for the screen);
  - the level (0x0C31CE68) and x (0x0C31CE6C) **reloaded from RAM every pixel**;
  - three literal-pool loads;
  - the 0xF81F colour-key test, then one `mov.w` store of the colour or 0.
- On odd point indexes each painter runs a second, identical column loop (0x0C015BCE…).
- Per point: (59 + 29) pixels, doubled on odd points, plus 1–2 waterfall pixels. That is
  about 3.3k–6.7k instructions per point and about 0.9M per 201-point sweep, all inside
  IRQ1 [inferred].
- A pixel-identical rewrite is straightforward. Column r of level L is
  `bitmap[r][L]` with 0xF81F mapped to 0, so the column can be copied with the stride held
  in registers (3–4 instructions per pixel) or from a precomputed column. The painters'
  updates of x (0x0C31CE6C) and of the level variable must be kept, because other code may
  read them.
- The input space is small enough to enumerate: levels 0–58 and 0–28, the 7 colour tables,
  x in 0–298 and point parity.

### 6.3 DMA helper 0x0C00262E and full-frame copies [verified references]

Pointers to 0x0C00262E sit in four literal pools: 0x0C0023CC, 0x0C003238, 0x0C0032EC and
0x0C049D10.

| caller | what it copies |
|---|---|
| 0x0C0021D2 | channel 3, the ADC copy |
| 0x0C0031D6, in the rectangle copy 0x0C003132 | one DMA per row of a w×h rectangle at stride 320 px, waiting on 0x0C0027AA after each row |
| 0x0C00328A, in 0x0C003204 | the **only full-frame** (153,600 B) copy |
| 0x0C049B68 | a per-row image blit |

- **0x0C003204 is never called.** No literal-pool word, `bsr` or raw big-endian pointer to
  it exists anywhere in the image. Indirect calls through computed addresses are not
  modelled [inferred: dead].
- The rectangle copy is called from 0x0C049A24 and 0x0C049A5A, each followed by the flip
  request 0x0C003026.
- **So the stock firmware already copies only rectangles, row by row.** The premise of
  D10.7 (frequent full-frame copies) is refuted.
- A different idea is not on the selected list: one 2-D DMA per rectangle instead of one
  waited DMA per row. It is timing-only and was not analysed further.

### 6.4 D10.8 result: the column loops (`patches/perf-tft-paint/`) [verified]

Date: 2026-12-04. Instruction counts are the steps of our SH-2A interpreter
(`tests/sh2a_emu.py`) running the stock image and the built one [verified]. Cycles are not
modelled: the TFT clock (144 MHz) and its wait states are unverified, so times below are
[inferred] at one instruction per cycle, which is optimistic for taken branches and
memory.

- **What is replaced.** Only each painter's column loops: SPECTRUM 0x0C015B44–0x0C015C49
  and WATER FALL 0x0C015D88–0x0C015E8D, up to the shared epilogue (0x0C015C4A,
  0x0C015E8E), which stays stock [verified]. The first loop instruction (`mov #0,r2` at
  0x0C015B42 / 0x0C015D86) stays as a dead store. The entries, sprite selection, x reset
  and level clamp are stock bytes, so the loops are entered in the same state in both
  images. 108 bytes of our code per painter; the remaining 154 stock bytes of each old
  loop are left in place and are not reached.
- **Inputs of the loops** [verified, `test_perf_tft_paint.py`]: r1 = one of the painter's
  seven sprites (the prefix run for every level byte, every sprite selection and indexes
  −1, 0, 1, 2, 7 reaches exactly the 7 × N pairs), the level variable (0..N−1, already
  stored by the clamp), the x variable, and r13 = the point index (its bit 0 picks the
  second column).
- **x and the level are only written by the painters** [verified for literal-pool
  references: the words 0x0C31CE68/6C/70/74 appear only in the painters' pools, and no
  pool word lies near them; computed addresses not modelled, so inferred overall]. So
  holding them in registers inside the loop is safe, and both keep their stock final
  values: the level is not written again, x ends at x + 1, or x + 2 when the second
  column runs. No store of the loops can reach x, the level or a sprite for x in
  −65,536..298 (the stores go to buffer + 598 r + 2x; the WATER FALL buffer 0x0C318A76
  is 17,394 bytes below its variables, which needs x ≥ 329, and the prefix resets x ≥ 299
  to 0) [verified arithmetic]. x below 0 is never produced by the painters [inferred].
- **Our loop.** Column pointer and buffer pointer advance by the sprite stride (118 or 58
  bytes) and 598 bytes in registers; the key compare is against the sign-extended key
  0xFFFFF81F, since `mov.w` sign-extends, and the key is written as 0. On an odd point
  with x + 1 < 299 the two columns x and x + 1, which stock fills with the same pixels,
  are written in one pass (`mov.w r0,@r2` and `mov.w r0,@(2,r2)`). Per pixel: 8
  instructions on one column, 9 per pixel pair, plus one for a key pixel.
- **Proof** [verified]:
  - `tests/golden/test_perf_tft_paint.py` (pre-commit): only the two regions differ; every
    (sprite, level) pair on even and odd points at x = 0, 150, 297, 298; every x 0..298 and
    −1, −2, −300, 1000 on even, odd and negative points; whole calls (prefix and epilogue)
    for 5 sprite selections × 6 level bytes × 6 index/x pairs. Same bytes written, same
    r8–r15, MACH, MACL and FPSCR.
  - `analysis/perf/scripts/d108_exhaustive.py`: the full product, every (sprite, level)
    pair × every x from −2 to 298 × even and odd point, both painters: **370,832 cases, 0
    mismatches** (run 2026-12-04, 10 processes, about 7 minutes; 1,003M stock steps
    against 154M of ours).
- **Instructions per call** (level byte 128, sprite 1, x = 10; one column on an even
  point, two on an odd point) [verified]:

  | painter | stock, even | ours, even | stock, odd | ours, odd |
  |---|---|---|---|---|
  | SPECTRUM (59 rows) | 2,275 | 543 | 4,378 | 603 |
  | WATER FALL (29 rows) | 1,165 | 318 | 2,203 | 348 |

  Per 201-point sweep, both painters on every point, half the points odd: about 1.01M
  instructions before and 0.18M after, about 0.83M saved [inferred: point count and
  parity mix from §6.2]. At one instruction per cycle and 144 MHz that is about 5.8 ms
  of IRQ1 per sweep saved [inferred; clock unverified].
- **Composition with WS8** [verified]: no byte of `perf-tft-paint` overlaps `tft-waterfall`,
  `scope-layout`, `scope-layout-s2`, `ext-tx-label` or `new-layout`, and tft-final's sets
  build with it in either order (pinned in the test). But `scope-layout-s2` turns both
  stock painter entries into jumps to WS8's own painter (0x0C0B3000), so in tft-final the
  stock loops, ours included, are never reached: whole calls in tft-final are the same with
  or without this set. The set speeds up only images without S2, such as tft-bundle
  (release 1, `tft-waterfall` alone).
- **WS8's painter in tft-final** (measured the same way, for WS8; not changed here)
  [verified counts]: state 1 (stock layout) 630 / 1,151 (SPECTRUM, even / odd) and
  374 / 640 (WATER FALL), about 10 instructions a pixel with the second column run as a
  second pass. Its general column (S3a: split, row map, fill), used by the 104-row
  spectrum of states 3–5 and the mapped WATER FALL spectrum of state 2, costs about 34
  instructions a pixel: 3,625 / 7,127 per SPECTRUM call in state 3 (byte 2), close to
  stock's per-pixel cost. Two changes in WS8's code would carry D10.8's saving into
  tft-final: write both columns in one pass on odd points, and hoist the per-row block
  reads (row count, split, fill, map pointer, `movi20 #598`) of the general column out of
  its loop. Raised with the coordinator as a WS8 item.

### 6.5 D10.6: where the waterfall buffer is drawn, and why the ring buffer stops here [verified]

Date: 2026-12-04. Static reading of the stock listing and a literal census of the pinned
TFT V02-00 image (every aligned 32-bit word), plus one measurement in our SH-2A
interpreter. Tags per item; computed addresses are not modelled by the census.

**Who touches buffer A (0x0C3146B8, 29 rows × 598 bytes) in stock** [verified, census]:
the word 0x0C3146B8 occurs only at 0x0C016000 and 0x0C01622C (both in the pool of the
waterfall line painter 0x0C015E98) and at 0x0C2693C4, the buffer field of the .data
descriptor 0x0C2693B4, which `_INITSCT` copies to RAM 0x0C37D274 (.data ROM 0x0C260920 →
RAM 0x0C3747E0, `analysis/tft/NOTES.md`).

- **The line painter (writer).** At a sweep start (index ≤ 0) it sets the column variable
  0x0C37D2C4 and a row variable 0x0C37D2C8 to 0 (0x0C015F38–0x0C015F42), then scrolls
  with 28 calls of the copy routine 0x0C01DEFC through the pool word 0x0C016004
  (0x0C015F44–0x0C015F86, §6.1). On every point it writes one or two pixels at
  A + 598·row + 2·column (0x0C016036–0x0C0160A6). The row variable is only ever 0: it
  is referenced only by the pool words 0x0C015FFC and 0x0C016230, written only with 0,
  and its .data image (ROM 0x0C269408) is 0.
- **The consumer (reader): the scope routine 0x0C01584C, WATER FALL branch.** It calls the
  blitter 0x0C025A00 at 0x0C015972 (pool 0x0C015AB0) with r4 = the word at 0x0C31CEA0
  (the target), r5 = the cell 0x0C37D2A8 (pool 0x0C015AB8), x 10 (r6), y 168 (r7), and
  w 299, h 29 and 0 on the stack. The cell's .data image (ROM 0x0C2693E8) is 0x0C37D274,
  the descriptor {type 12, w 299, h 29, 16 bpp, size 0x89D2, buffer 0x0C3146B8}. The
  blitter reads the buffer from descriptor + 16 (0x0C025A9E) and hands the descriptor,
  the buffer and x, y, w, h to 0x0C052C30, which reads the descriptor's h at + 4
  (0x0C052D14). Before that it adds w·h to the counter 0x0C37FEF4 (0x0C025A1E–0x0C025A2A).
- Neither the cell 0x0C37D2A8 nor the descriptor 0x0C37D274 has another reference in the
  image [verified, census], so in stock **this one call is the only place A is drawn**.
  How often 0x0C01584C runs per sweep is not established [unverified]; WS8 traces it
  from the main-screen redraw (`analysis/tft/layout_state2.md` §11).

**Stock cost of the scroll** [verified, interpreter]: one 598-byte copy is 1,165
instructions (the 16-bit shift-merge path of §6.1), 28 copies 32,508; with the loop
around them (26 instructions a row) about 33.2k instructions per sweep. That is about
0.23 ms at 144 MHz and one instruction per cycle [inferred; clock unverified]. After D10.8
the painters cost about 0.18M per sweep on the same images, so the scroll is about 15 %
of what remains there, and about 3 % of what D10.8 removed.

**What a ring buffer would change on a stock-layout image** [inferred design, not built]:
- At the sweep start, row variable = (row − 1) mod 29 instead of 0, and no copies. The
  line painter's pixel write already uses the row variable, so it needs no change.
- The blit becomes two calls: rows row..28 at y 168 (h 29 − row, buffer A + 598·row), then
  rows 0..row − 1 at y 197 − row (h row, buffer A). The descriptor's h and buffer are
  rewritten around the calls and restored. The counter at 0x0C37FEF4 gets the same total.
- Proving "rendered frames equal stock" needs the row copy of 0x0C052C30 modelled (or
  emulated with its DMA helper stubbed). That routine has not been read [unverified].
- The extra blitter call costs something on every redraw of the scope, and the redraw
  rate against the sweep rate is unknown, so the net saving is at most about 33k
  instructions per sweep [inferred].

**Why D10.6 stops here: it cannot compose with tft-final** [verified from the patch sets].
- `scope-layout-s2` owns both ends:
  - the copy pool word 0x0C016004 points at WS8's scroll hook (0x0C0B3200). Per state it
    moves W − 1 rows (W = 29, 50, 52 or 74), one copy-routine call per row [inferred from
    `tools/display/layouts.py::scroll_asm`]. In state 4 the waterfall runs across A + B
    and a tail in C;
  - the pool word 0x0C015AB0 sends every blitter call of 0x0C01584C to WS8's blit hook,
    which rewrites the waterfall descriptor's h and buffer per state and adds a second blit
    for the tail (hook kind 3).
- In states 3–5 SPECTRUM mode, A + B rows 1–45 are the top of the 104-row spectrum, not a
  waterfall. `new-layout`'s sweep code also clears A. The word 0x0C3146B8 appears 9 times
  in `scope-layout-s2.toml` alone.
- A ring patch at the sweep start shares no byte with S2 (S2 changes only the pool word),
  so the build would accept the pair. But it would skip WS8's scroll hook in every state,
  and WS8's blit hook would draw the ring unrotated. Every waterfall state would be wrong
  in a clean build. Making it right means changing WS8's scroll hook and blit hook, which
  this brief may not do.
- **Options** (for the coordinator):
  - (A) A stock-layout-only set (`perf-tft-scroll`) for images without S2, built to refuse
    S2 by also claiming the pool word 0x0C016004, which the ring no longer uses. It
    needs 0x0C052C30 read and modelled for the frame proof. Saves at most about 33k
    instructions per sweep on tft-bundle-class images. Medium effort, small gain.
  - (B) Do it in WS8's engine. The scroll hook keeps a head per state instead of moving
    W − 1 rows, and the blit hook draws the parts with its existing extra blit; state 4
    needs up to three parts across A + B and C. Saves about 1.19k instructions a row:
    about 33k (W 29) to 87k (W 74) per sweep [inferred]. A WS8 item.
  - (C) Drop D10.6 until a bench measurement shows IRQ1 time matters (the D10.5
    procedures, or a pin on the TFT if one is found).
  - **Recommendation:** (C), with (B) offered to WS8 if the bench asks for it.

## 7. MAIN (H8SX), optional items

- **0x2A2B0, synthesiser write** [verified code]:
  - 4 framed transfers totalling 12 bytes through bit-bang primitives. 0x2B4A0 selects
    device 0xB on port 0xFFFF59[3:0], 0x2B514 sends 8 bits, 0x2B4E0 deselects.
  - Each bit drives data on 0xFFFF5B.3 and pulses the clock on 0xFFFF5B.2 around a call to
    the **delay loop 0x2B592** (5 × `dec.b`/`bne`).
  - It is reached through 0x2A25C (`jsr 0x2A2B0; rts`), which is called from 0x2C18C and
    0x2C23A in the scope-sweep code after 0x2BFD4 [verified call sites; once per sweep step
    inferred].
  - Cost: about 65 states per bit, about 7k states per call [inferred; CPU clock
    unverified].
- **0x2BFD4, sweep stage**: its first 0x1B0 bytes are flag tests and calls with no backward
  branch [verified for that range]. Any time it spends is in its callees, notably the
  synthesiser write above.
- **0x300A4 is not an ADC routine.** It is the second super-loop stage (task service and
  WDT, `code_placement.md` §4–5), a dispatcher of about 40 calls. It calls **0x30A2C
  unconditionally**, which **busy-waits on the A/D**:

  ```
  30b20 bset #5,@0xffffa0   ; start
  30b28 btst #7,@0xffffa0   ; end flag
  30b30 beq  .-10           ; spin
  ```

  - Each channel takes two conversions (0x30B08 does a dummy conversion and a 16-pass
    delay first).
  - Every pass converts 3 channels (AN0–AN2 into 0xFF24D0/0xFF24CF/0xFF24C1).
  - When bit 1 of 0xFF2007 is set, it also converts 4 groups of 4 channels through an
    external multiplexer (0xFFFF5C bits 4–5), averaging each with the previous value
    (0x30B3C). That is up to 38 busy-waited conversions per pass.
  - [verified code; conversion time, the register's name for the H8SX/1653 and how often
    bit 1 is set: unverified]

These support D10.5. The MAIN pass time very likely includes tens to hundreds of µs of A/D
busy-wait on every pass, plus a few hundred µs of bit-banging per sweep step. Both are
candidates (M2/M3 in the first-pass report) *only* if the D10.5 measurement shows the pass
time matters. Neither is selected.

## 8. Not covered in this pass

- The DNF canceller 0x11806F20 (accumulator count, first-pass D5) and the INT5 transmit
  path (D6): not selected, not read.
- The exact cost of an idle main-loop pass (§4.2): estimated, not counted.
- Whether IDLE with GIE = 0 returns on an enabled interrupt (§4.2): TI documentation to be
  checked by D10.2.
- How the waterfall buffer 0x0C3146B8 is drawn to the screen: located in §6.5 (2026-12-04).
  The row copy of 0x0C052C30 and the scope redraw rate are still unread [unverified].

## 9. Wiener stage B (`dsp/target/dnr_v2b`): where the cycles go (D10.9 input)

Static study, 2026-12-02. Our own GCC-built code, not firmware. Rebuilt from `integration`
cb5a187; the build reproduces the pinned SHA-256 [verified]. Method: one cycle per execute
packet, `nop n` counts as n cycles, branch delay slots counted, trip counts from the C, and the bit-reversal
and twiddle paths simulated. Every word is 32-bit, so there are no compact headers or PROT stalls
[verified, objdump]. Cache misses are not counted.

### 9.1 Frame block, NORMAL (512) [verified listing counts; totals inferred]

| part | cycles | per item |
|---|---:|---|
| 2 × `cfft` butterflies | 103.4k | 48 cycles (q ≤ 128) or 56 (q > 128) × 1024 per FFT |
| 2 × `cfft` bit reversal | 17.8k | about 35 per index |
| 2 × `cfft` overhead, `__c6xabi_divu` | 6.7k | the divu cost is estimated |
| rfft split and irfft merge | 8.8k | 34 × 127 each |
| irfft 1/N scaling | 5.2k | 10 × 512 |
| `update_noise` | 62.2k | 242 per bin (`expf` body 121, call and spills about 36) |
| `apply_gain` | 26.2k | 102 per bin |
| window, ring copy, synthesis and overlap-add | 17.4k | 29 / 7 / 32 per sample |
| I/O and glue | about 2k | |
| **total** | **about 250k** | FAST (256): about 120k |

This is 1.5× below the `patches/dnr-v2b` README's 371k (gcov attribution, pre-#95 kernel; cause
not established) and 3× above WS5's 84k model. WS5 charged about 20k for both FFTs, assumed
pipelining, and did not model bit reversal.

### 9.2 Why GCC is slow [verified]

- **GCC 16.2 c6x never software-pipelines a loop with float multiplies.** In
  `config/c6x/c6x.cc`, `split_delayed_nonbranch` says "We don't handle floating point
  multiplies yet". The `mach` dump marks every FFT loop as bad, and the Wiener and FFT
  objects contain no `sploop`. No flag helps: `-O3` and `-funroll-loops` leave the
  butterfly at 47–56 cycles.
- **The divides are already inlined.** The c6x port enables `-freciprocal-math` at every
  level, so `a/b` compiles to RCPSP plus two Newton steps, and there is no `__c6xabi_divf`.
  **The target build is therefore not bit-identical to the host build** that `test_wnr.c`
  checks; §9.4 bounds the target's output against the model (D10.9 (a)).
- **`expf` is called out of line.** Each call costs 8 stack stores and 8 loads per bin, plus a
  latency-bound 7-term Horner chain.

### 9.3 Options (cycles saved per worst block; output class)

| | option | saved | class | effort |
|---|---|---:|---|---|
| A | hand-scheduled SPLOOP radix-2 FFT, same twiddles and per-butterfly op order; BITR bit reversal | 120–128k | identical | high |
| B | hand-scheduled `update_noise`/`apply_gain`, as 2 SPLOOPs over about 32-bin chunks (about 46 MPYSP per bin exceeds ii 14) with a 128 B temporary | about 75k | identical | highest |
| C | C-level FFT restructure: load before store, split the twiddle branch, shifts for divides. Butterfly 26 cycles; 20,000 host rfft/irfft calls bit-identical; +288 B | about 50k | identical | low |
| D | spread one frame's work over 2–3 blocks. **Refuted as identical (§9.5):** the queue has no whole block of slack, so this adds 4–8 ms of latency; dropped by maintainer decision 2026-12-02 | worst block 250k → 90–125k | not identical (latency) | low–medium |
| E | SPLOOP the window, copy and overlap-add loops | about 15k | identical | medium |
| G | one Newton step and a shorter `exp`: about 1.5e-5 relative error in the gain, which the lab metrics could detect | 10–12k | near-identical | low |

C is superseded by A. Inlining `expf` and branch-free C were tried: dead ends.
Realistic target with A + B + E: **about 40k worst block (+20k / −10k)** [inferred].
Not settled by static analysis: L1P/L1D misses and L2 bank conflicts (perhaps 2–15k), the clock,
and the reason for the 371k figure. A D10.5 bench variant that logs TSCL around
`wnr_process` would settle them.

### 9.4 The accuracy rule, and D10.9 (a): the target's output against the model

**Accuracy rule for an optimised Wiener build** (set by the WS10 director under the
maintainer's delegation, 2026-12-02). Output need not be bit-identical, but:

1. against the lab model, on the D5.4 agreement set (the 8 signals of
   `wnr_report.agreement_signals`, levels 1, 8 and 15, every mode): max |target − model|
   ≤ 1e-4 of the model's peak and RMS(target − model) ≤ −90 dB;
2. the D5.3 quality metrics move by no more than measurement noise: |Δ SNR gain| ≤ 0.02 dB,
   |Δ segmental SNR| ≤ 0.02 dB, |Δ LSD| ≤ 0.04 dB, |Δ kurtosis ratio| ≤ 0.02, on the six
   D5.3 scenarios at −30 dBFS, the same levels, every mode. Justification: these are the
   smallest standard deviations of each metric over 8 noise realisations (voice + white
   5 dB, 10 s, frame 512, levels 1, 8, 15), rounded down: SNR gain 0.019–0.12 dB,
   segmental SNR 0.025–0.10 dB, LSD 0.041–0.056 dB, kurtosis ratio 0.023–0.11. They are
   tighter than the brief's examples (±0.2 dB, ±0.02);
3. every change that is not bit-identical is listed for a bench listening check (§9.6);
4. where a bit-identical version costs the same, it is used.

Code: `lab/ft991a_lab/wnr_target.py` (`QUALITY_TOLERANCE`; the agreement limits are D5.4's
`wnr_report.TOLERANCE_PEAK` and `TOLERANCE_RMS_DB`).

**RCPSP is not specified bit for bit** [verified, SPRUFE8B "RCPSP": "provides the correct
exponent, and the mantissa is accurate to the eighth binary position (therefore, mantissa
error is less than 2^-8)"; RCPDP, RSQRSP and RSQRDP are specified the same way]. The only
exact values in the text are its examples, RCPSP(4.0) = 0.25 (0x40800000 → 0x3E800000) and
RCPDP(4.0) = 0.25. MPYSP, ADDSP and SUBSP round to nearest under FADCR/FMCR RMODE 0, read
denormal sources as signed zero and flush underflow to zero [verified, SPRUFE8B; RMODE left
at its reset value 0 by the stock image: inferred]. So the target's output cannot be
reproduced exactly on the host, and (a) took the "bound it" branch.

**What the DSP build computes** [verified, `dnr_v2b` GCC listing and GCC 16.2
`config/c6x/c6x.md` "divsf3"; `-freciprocal-math` is forced in
`common/config/c6x/c6x-common.cc`]: each runtime `a / b` is
`x0 = RCPSP(b); x1 = x0·(2 − b·x0); x2 = x1·(2 − b·x1); a·x2` (each a rounded MPYSP or
SUBSP; `2 / frame` ends `x2 + x2`, which is the same). Five sites in `wnr.c` (noise
average, `snr`, presence, `gamma`, gain) and one in `wnr_fft.c` (`2 / frame`) compile this
way (5 + 2 RCPSP in the listing, `irfft` inlined twice). The two constant divisions by 49
in the fades become a multiply by RN(1/49) = 0x3CA72F05; constant expressions such as
`WNR_XI_H1 / (1 + WNR_XI_H1)` fold to the correctly rounded value (0x3F782719 on both
builds). `expf` is our `dsp/target/rt/expf.c`, not the host's.

**Host model.** `dsp/kernels/src/wnr_div.h` marks the divisions (`WNR_DIV`,
`WNR_DIV_CONST`); by default they are the plain division, and all four images that compile
the kernel (`dnr_v2b`, `dnr_v2b_canary`, `dnr_v2b_noborrow`, `placement`) rebuild to their
pinned SHA-256 unchanged. With `-DWNR_C674X_DIV`, `dsp/kernels/tests/c674x_div.c` runs the
sequence above with one of seven RCPSP seed models, each inside the specification: exact;
mantissa 2^-8 high; 2^-8 low; truncated to 8 bits; pseudo-random per divisor; and the
adversarial MAX and MIN, which per divisor pick, from 127 estimates spread over the allowed
window, the one whose refined reciprocal is largest or smallest. Powers of two stay exact
under every model (the RCPSP(4.0) example, and the estimate depending only on the mantissa
because the exponent is "correct": inferred). Across all mantissas, x2 lands within ±2 ulp
of RN(1/b) (MAX: +1 ulp in 82 %, MIN: −1 ulp in 82 %), and a·x2 differs from the correctly
rounded a/b in 28 % (exact seed) to 87 % (MAX) of divisions, within 3 ulp
(`test_wnr.c`). The lab builds this as `wnr_c.TargetKernel`, with the DSP's `expf`.
Denormal flushing is not modelled: every divisor is ≥ `TINY` = 1e-30 or ≥ 1 by
construction, and flushing a value below 1.2e-38 moves the output by far less than the
1e-4 limit [inferred].

**Result** (`lab/reports/d10.9a-wiener-target-results.md`, 10 s; gated by
`lab/tests/test_lab_wnr_target.py` at 3 s and 6 s in the pre-commit lab session):

| | worst max error / peak | worst RMS error | worst metric change |
|---|---:|---:|---:|
| all 7 in-spec seed models, 512 | 3.9e-6 | −101 dB | 7.1e-6 (kurtosis ratio) |
| all 7 in-spec seed models, 256 | 4.5e-5 | −95 dB | 7.0e-6 dB (SNR gain) |
| pseudo-random seed, x2 moved a further ±1, ±2 ulp | 4.5e-5 | −94 dB | 1.6e-5 dB |
| (not gated) ±4 ulp | 4.5e-5 | **−89 dB** (+4, 512, impulsive noise at full scale) | 2.8e-5 dB |

The rule holds for every RCPSP that meets TI's specification, with a margin of ±2 ulp on
the refined reciprocal beyond it; at ±4 ulp the RMS limit is reached [verified on the host
model; that the DSP's RCPSP is one of these: inferred]. The 256-mode peak figure, 4.5e-5,
is the same as the host build's (D5.4 §4: voice + impulsive noise after a click) and does
not depend on the division.

**Why powers of two matter.** Without the exact power-of-two assumption, the MIN model
fails the rule: −89 dB on full-scale impulsive noise (512), and 3e-2 of peak on voice +
impulsive noise (256). At a click `expf(−snr·ratio)` underflows to 0, so the presence
probability is `1 / 1`; a table biased low gives 1 − 2^-24, and `(1 − presence)·p` then
leaks 6e-8 of a power about 1e4 times the noise into the noise estimate. A per-site
diagnostic (only the presence division modelled) reproduces the whole failure. So the
conclusion rests on RCPSP(1.0) = 1.0, which the RCPSP(4.0) example implies only if the
estimate depends on the mantissa alone. Hardening, if the bench step below cannot be run
or fails: write the presence as `1 / (1 + t)` only when `t != 0` (return 1.0 otherwise), an
exact and branch-cheap change that removes the dependence; it is bit-identical on the host.

**D10.9 (a2): the assumption removed in the code** (2026-12-02, at the WS10 director's
request). No runtime division now has to produce an exact power of two:

- the presence probability is 1.0 when its denominator is exactly 1 (`expf` underflowed),
  and `1 / denominator` otherwise;
- the start-up average divides by n + 1 only when that is not a power of two, and multiplies
  by 1, 1/2, 1/4 or 1/8 when it is (x·2^-k equals x/2^k bit for bit);
- `wnr_irfft`'s `2 / frame` is a compile-time constant for each of the two frame sizes.

The host output is bit-identical (`test_wnr.c`, the `wnr_ref` test and the lab bit-identity
tests all pass unchanged). With the power-of-two exception dropped from the model
(`c674x_div_pow2_exact(0)`, now the lab's default), every in-spec seed model, including MIN,
and the ±1, ±2 ulp margins give exactly the figures in the table above (MIN: 3.9e-6 and
−101 dB at 512, 4.5e-5 and −95 dB at 256); before the change the same model failed
(−89 dB; 3e-2 of peak) [verified on the host model]. The rule now holds for **every RCPSP
inside TI's specification**, with no assumption about its table [inferred only in that the
DSP's RCPSP meets its own data sheet]. The DSP image changes: 64 B less code (11,204 →
11,140 B; one fewer RCPSP sequence, the `irfft` scale folded), new pins. The bench
self-check below is now optional: it would confirm the specification, not an assumption.

**Closing the gap on the bench** (a D10.5 step; procedure to be written with WS9). A
bench-only image runs, once at start-up, the target's own `divsf3` sequence for every
float mantissa (2^23 values, about 20 cycles each, about 0.4 s) and checks that
RCPSP(2^k) = 2^-k exactly and that x2 lies within ±2 ulp of the correctly rounded
reciprocal (the reference is computed on the DSP in double precision, RCPDP plus three
Newton steps, then rounded to float). A failure pulses GPIO 0x01E26018 bit 17 and mutes, as in the D10.1
shadow run. This settles the two assumptions above without a data path off the DSP.
D5.4's "next step 3" (dump the target's output for the same input files) would also do it
but needs a capture path the project does not have.

### 9.5 D10.9 (b): spreading a frame over 2–3 blocks is not possible at the same latency

The study's premise was that the 240-sample output queue leaves about 5 blocks of slack
before a frame's samples are needed. **Refuted** [verified, `wnr_process` and the lab's
`wiener.min_queue`]: 240 is the *least* pre-fill for which the queue never runs dry when
each frame is processed in the block that completes it. With a 256-sample hop and
48-sample blocks, the samples queued before a frame cover the block that completes it in
the worst case by 0 samples: at the first frame (samples 0–255, completed in block 5) the
queue holds 240 − 5·48 = 0 samples before the frame, and block 5 reads output samples
240–287, the first 48 of that frame's hop. The pattern repeats every 16 blocks (lcm of 256
and 48) with 0, 16 or 32 samples spare, never a whole block. A frame that finishes d blocks
later needs the queue to grow by 48·d samples, which is exactly `min_queue(hop, d)`:

| frame | d = 0 (today) | d = 1 (2 blocks) | d = 2 (3 blocks) |
|---|---|---|---|
| 512 (NORMAL) | 240 → 41.3 ms | 288 → 45.3 ms | 336 → 49.3 ms |
| 256 (FAST) | 112 → 20.0 ms | 160 → 24.0 ms | 208 → 28.0 ms |

Nor can a frame start before it is complete: every FFT output depends on the frame's last
sample, and the iFFT's first outputs are needed in the completing block. So (b) cannot be
output-identical at today's latency: the existing `wnr_ref` bit-identity test would fail on
the first frame. This is the trade-off issue #95 already settled when it dropped the
spread mode (432-sample queue, +16 ms) to save 768 B of RAM.

**Refuted as identical; dropped by maintainer decision 2026-12-02 (latency).** The
options were: (1) accept +4 ms (2 blocks: worst block about 125k) or +8 ms (3 blocks:
about 90k) of Wiener latency in both modes, plus about 192–384 B for the larger ring and
192–384 B to collect input while the work area is busy; or (2) skip (b) and cut the worst
block at today's latency with (c)–(f). The maintainer chose (2). (b) was not built.

### 9.6 Bench listening list (rule item 3)

Changes whose output is not bit-identical to the host build that `test_wnr.c` checks:

| change | where | status | bounded by |
|---|---|---|---|
| C674x division (RCPSP + 2 Newton steps; constant divisors as a multiply by RN(1/C)) | every `dnr-v2b` image since D6.2 | shipped to the bench as is | §9.4 (rule holds for every in-spec RCPSP) |
| (a2) exact presence at a click, power-of-two start-up averages, constant `irfft` scale | `dnr-v2b` images from D10.9 (a2) | identical on the host; on the DSP removes the dependence on RCPSP(2^k) | §9.4 (a2) |

Listen on the bench as part of `docs/bench/dnr-v2b.md` (voice in band noise, NORMAL and
FAST, levels 1, 8, 15, and a burst of impulsive noise in FAST); nothing new is needed
beyond that procedure. D10.9 (a2) is the first D10.9 change to alter the DSP image.
D10.9 (c) to (f), including (f)'s inlined `expf`, are bit-identical and add nothing to
this list.

### 9.7 Cycles measured in the interpreter; D10.9 (c) to (f): the FFT in C, then in SPLOOP; the sample loops; the per-bin loops

**Method [verified].** `tests/golden/test_wnr_cycles.py` disassembles the code section of the
committed `dnr-v2b-noborrow` set and runs it in `tests/c674x_emu.py` with concrete data:
`wnr_init`, then 64 blocks (NORMAL) or 40 blocks (FAST) of a tone in noise at level 15, and
single `wnr_rfft`/`wnr_irfft` calls. It pins the worst block, the blocks that complete no
frame, the transforms and a digest of the output. The interpreter models delay slots,
SPLOOP, PROT stalls and cross-path stalls, not cache or memory stalls; RCPSP is modelled as the
correctly rounded reciprocal (one table SPRUFE8B allows). For D10.9 it gained the integer,
doubleword, byte/halfword and conversion instructions GCC's kernel uses, register address
offsets, a CALLP that shares its execute packet, a branch that ends a multicycle NOP, and a
check that doubleword accesses are aligned. One fix changes earlier counts: the cross-path
stall check looked at the wrong register file for side-1 units (`.M1X`, `.L1X`, ...). That
added 1,005 phantom stall cycles to the baseline's worst block and made a D10.1 test pass for the
wrong reason. The test now mutates the loop so a value really crosses in its landing cycle.

**Cross-check [verified, scratch run].** Over 80 blocks of each mode, the a2 image run in the
interpreter gives exactly the output of the host target-semantics build
(`lab/ft991a_lab/wnr_c.py`, `TargetKernel`, exact seed). The interpreter and the host model of
the DSP's arithmetic therefore agree on the whole kernel, and the static study's total holds:
249.7k measured against its estimate of about 250k (§9.1).

| image | worst block, 512 | worst block, 256 | `wnr_rfft` 512 | `wnr_irfft` 512 | other blocks | code |
|---|---:|---:|---:|---:|---:|---:|
| (a2), baseline | 249,725 | 119,705 | 68,362 | 73,239 | 1,636 | 11,140 B |
| (c) | 213,028 | 103,646 | 49,949 | 54,955 | 1,636 | 11,268 B |
| (d) | 153,584 | 78,570 | 20,227 | 25,233 | 1,636 | 11,556 B |
| (e) | 137,638 | 70,048 | 20,227 | 25,233 | 303 | 11,564 B |
| (e2) | 110,072 | 56,488 | 8,413 | 9,481 | 303 | 11,388 B |
| (f) | 33,327 | 18,143 | 8,413 | 9,481 | 303 | 11,108 B |
| (f), WS10 DF fix (ii 47) | 33,591 | 18,279 | 8,413 | 9,481 | 303 | 11,108 B |

**(c) [verified: host bit identity, interpreter digest].** `cfft` is restructured with the same
float operations in the same order:

- bit reversal by shifts and masks (`reverse8(i) >> shift`), with no inner loop;
- each butterfly loads its four operands before it stores;
- the twiddle branch is split into a loop with direct twiddles and a loop past the quarter turn;
- table steps and the stride are computed without divisions, so `__c6xabi_divu` is gone.

`test_wnr.c` checks 20,000 transforms against a frozen copy of the old FFT
(`tests/wnr_fft_ref.c`). They are bit-identical, and the interpreter's output digest is
unchanged.

Saved: 36.7k cycles (−14.7 %) in the NORMAL worst block and 16.1k in FAST, for +128 B of code.
Option C estimated about 50k with a 26-cycle butterfly. GCC's loop is 31 cycles: the
MPYSP→SUBSP→ADDSP chain of one butterfly sets it, because GCC does not overlap butterflies.
Bit reversal fell from about 35 to 9 cycles per index. (d) removes the latency bound.

**(d) [verified: translation validation, host bit identity, interpreter digest].** Every
butterfly now runs in one hand-scheduled SPLOOP, `wnr_bfly` in `wnr_fft.c` (top-level
`__asm__`, compiled only for the C674x; the host build keeps a C loop with the same
definition). One iteration takes 24 cycles and a new one starts every 4 (ii = 4), so a run
of n butterflies costs 4n + 31 cycles with the call's set-up and return. The kernel takes
the twiddle's real and sine parts through two pointers (`wr_at`, `ws_at`), each read with
LDW, and flips the sign by XOR with a mask, so one kernel covers the direct twiddles, the
ones past the quarter turn (the two parts swapped, one negated) and the inverse transform's
conjugate. `stage()` drives it with one run per twiddle over every group while the twiddles
are few (len ≤ 2 · groups, the early stages), and one run per group of its direct twiddles
and one of its quarter-turn ones otherwise. The 256-point complex transform inside a
512-point real one is 1,024 butterflies in 45 runs (31 in the five early stages, 14 in the
three late ones). Butterflies of one stage touch disjoint values, so the order of runs is
free.

- **Proof.** `test_wnr_cycles.py` runs the image's `wnr_bfly` on symbolic data for six run
  shapes (one butterfly, a twiddle over every group, a group over its twiddles, the largest
  of each), direct and quarter-turn, forward and inverse. Its stores must be the very
  hash-consed operation graphs of the C definition (the D10.1 method), it must take
  4n + 31 cycles and it must leave A0–A15 and B0–B15 alone. The interpreter checks the
  schedule's resource rules on the way: one unit, T path and cross path per cycle modulo
  4, no fresh cross-path read in the loop buffer (SPRUFE8B 7.16), ILC written 4 cycles
  before SPLOOP. It also passes the four-reads-per-register rule of `ws10-emu-upstream`.
- **Identity.** `test_wnr.c` checks 20,000 transforms against the frozen old FFT; the output
  digests of both modes are unchanged.
- **Alignment.** LDDW/STDW need 8-byte addresses. The FFT's data is `work[]` in the state,
  at a multiple of 8 (`wnr.c` checks `offsetof` at compile time), and every image places
  the state at a multiple of 8 (`test_wnr_cycles.py` checks each layout). The twiddles are
  read with LDW, so the table needs no more than its natural alignment.
- **Code.** +288 B over (c) (one 160-B kernel; `runs()` is kept out of line, or GCC
  inlines it three times). Region A keeps 600 B spare, the canary image 56 B. A first
  version with two kernels (LDDW of the twiddle pair, one kernel per part order) was 192 B
  larger and did not fit the canary image.
- **Stack [inferred, `-fstack-usage`].** The deepest chain grows from 152 B to 272 B
  (`cfft` 56 B and `runs` 72 B, which save callee-saved registers around their calls). The
  stock stack's headroom below the DNR call site is unverified (`dsp/target/README.md`).

Saved: 59.4k cycles (−27.9 %) in the NORMAL worst block over (c), 25.1k (−24.2 %) in FAST;
from the (a2) baseline, 96.1k (−38.5 %) and 41.1k (−34.4 %). Each 512-point transform is
now about 20–25k cycles, of which the runs are about 5.5k (1,024 × 4 + 45 × 31) [inferred
from the kernel's measured cost]. The rest is the bit reversal (about 2.3k), the calls and
the real-transform post- and pre-processing loops of `wnr_rfft`/`wnr_irfft`, which GCC does
not pipeline; they are the next FFT-side target, with (e) and (f).

**(e) [verified: translation validation, host bit identity, interpreter digest].** The
loops that move samples, rather than spectra, now run in two hand-scheduled SPLOOPs in
`wnr.c` (top-level `__asm__` for the C674x; the host build keeps C loops with the same
definitions):

- `wnr_wmac(add, dst, astep, src, tab, tstep, count)`: dst[n] = src[n] · tab[n · tstep] +
  add[n · astep], one element every 2 cycles (ii = 2), 2n + 28 cycles a call. It does the
  analysis window (twice a frame), the overlap-add into the output ring, the synthesis
  window of the next overlap, and the output block. A falling window is the table read
  backwards (tstep < 0): wnr_window512[512 − i] for i = 256 + n · stride is
  wnr_window512[256 − n · stride], so `window()`'s per-sample branch is gone. A plain
  product adds −0.0 (astep 0), which leaves every value unchanged, bit for bit; the output
  block multiplies by 1.0 (tstep 0), as the old loop did once faded in. The ring is split
  where it wraps, so one frame's overlap-add is at most two calls.
- `wnr_copy(dst, src, pairs)`: two words every 2 cycles, 2n + 18 cycles for n pairs. It
  replaces the run-time `memcpy`, which copies a byte at a time, for the input samples,
  the history and the overlap. Every count is even (a hop is even, the ring and the queue
  lengths are even, and the input arrives in multiples of 16 samples).

Both return at once (7 cycles) when there is nothing to do, so the C has no branch around
a call that may be empty. The output fade-in after a mode change now multiplies the
finished block, out[n] = (q · 1.0) · g, which is q · g bit for bit, until the ramp ends; the
fade gain therefore no longer tests for the end of the ramp.

- **Proof.** `test_wnr_cycles.py` runs the image's `wnr_wmac` on symbolic data for seven
  shapes (none, one, rising and falling windows in place, the output block, overlap-adds
  in place, the largest of each) and `wnr_copy` for five lengths. The stores must be the
  operation graphs of the C definitions, in 2n + 28 and 2n + 18 cycles (7 when empty), and
  the callee-saved registers must be kept. The interpreter checks the schedules' resource
  rules on the way.
- **Identity.** `test_wnr.c` passes (bit-identical to the pre-#95 kernel across modes,
  levels and mode changes); the output digests of both modes are unchanged.
- **Code.** +40 B over (d): the two kernels are 120 B, and `wnr_process` is 88 B smaller.
  A first version, with a branch around each call that might be empty and a separate
  output path while fading in, added 512 B and did not fit the canary image. With the
  +40 B, WS11's NLMS image (`dnr_v2b_nlms`, #223, built on (d) with 24 B spare) overflowed
  region A by 16 B. (e) leaves the run-time `memcpy` with no caller [verified: the linked
  images have no call to it, and they link without it], so it is removed from
  `dsp/target/rt` (48 B; −32 B net after alignment): the code is 11,564 B, 8 B below (d).
  Region A keeps 592 B spare in the no-borrow and borrow images, 48 B in the canary image
  and 16 B in the NLMS image. The cycle counts are unchanged by the removal (the
  interpreter models no cache, and no executed instruction changes).
- **Stack [inferred, `-fstack-usage`].** `wnr_process` takes 120 B, so the deepest chain is
  304 B. (d) reported 272 B, counting `wnr_process` at 88 B; `-fstack-usage` gives 112 B for
  (d)'s `wnr_process`, so (d)'s chain was 296 B. The kernels use no stack.

Saved: 15.9k cycles (−10.4 %) in the NORMAL worst block over (d), 8.5k (−10.8 %) in FAST;
from the (a2) baseline, 112.1k (−44.9 %) and 49.7k (−41.5 %). Every block without a frame
falls from 1,636 to 301–303 cycles (303 when the ring's head wraps). What remains of the
worst NORMAL block [measured, per-function profile of the image]: `wnr_process` 57.8k (the
per-bin noise tracker and gain, (f)), `expf` 31.1k (257 calls of about 121 cycles, (f)), and
the transforms about 45k (`cfft` 18.5k outside the butterflies, the butterflies 11.0k and
their driver 2.5k, the real-transform loops 13.5k).

**(e2) [verified: translation validation, host bit identity, interpreter digest]: the
FFT's remaining loops.** Profile of (e)'s image before the change [measured: each packet's
cycles attributed to its function in the interpreter; one 512-point transform]:

| part | `wnr_rfft` | `wnr_irfft` |
|---|---:|---:|
| bit reversal (`cfft`, GCC loop, about 26 cycles an index plus 16 a swap) | about 8.9k | about 8.9k |
| rest of `cfft` (stage loop, calls) | about 0.35k | about 0.35k |
| butterflies (`wnr_bfly`) | 5,491 | 5,491 |
| their driver (`runs`) | 1,230 | 1,230 |
| real-transform loop (127 iterations of about 33 cycles) | about 4.2k | about 4.2k |
| `irfft`'s `buf[n] *= inv` (512 × 10) | | about 5.1k |
| **total** | **20,227** | **25,233** |

The bit reversal, not the real-transform loops, was the largest part: §9.7 (c)'s "9 cycles
per index" counted the shifts and masks but not the loop's branch and the swap. In the
worst NORMAL block `cfft` outside the butterflies was 18,506 and the two transforms'
own loops 13,462 (4,228 + 9,234).

Three hand-scheduled SPLOOPs in `wnr_fft.c` (top-level `__asm__`; the host keeps C loops
with the same definitions) and a call of (e)'s `wnr_wmac` replace them:

- `wnr_bitrev(z, points, sh)`: for each i, j = BITR(i) >> sh (sh = 32 − log2 points), and
  z[i] and z[j] swap if i < j, as two LDDW and two STDW under a predicate; ii = 2,
  2n + 19 cycles. The store and compare addresses come from counters each read in the
  cycle of its own increment, so no value lives longer than 2 cycles.
- `wnr_rpost` (the split step of `wnr_rfft`) and `wnr_ipre` (the merge step of
  `wnr_irfft`): one bin pair every 4 cycles (ii = 4; 8 MPYSP an iteration fill both .M
  units), 4n + 42 and 4n + 39 cycles. The pairs are read with LDDW (the twiddle too, so
  `wnr_tw512` must be 8-byte aligned; `test_wnr_cycles.py` checks it in every image), and
  each pair is loaded twice, the second time for the er/ei products, so that no value
  has to live more than 4 cycles. A negation is XOR with the sign bit, as GCC compiles it.
  The schedules were found by a small constraint search (z3, scratch tooling, not
  committed) over the interpreter's rules: each unit, T path and cross path once per cycle
  modulo ii, every value read within ii cycles of landing and never over a cross path in
  its landing cycle, ADDSP/MPYSP crossing only on src2. With no second load the search
  found no ii = 4 schedule, nor with one MV per value.
- the 1/N scale: `wnr_wmac(-0.0, buf, 0, buf, &scale, 0, frame)`, that is buf[n] · (2 /
  frame) + −0.0, which is buf[n] · (2 / frame) bit for bit (the argument of (e)); 2n + 28
  cycles.

**The scale is not folded into a neighbouring multiply [verified by a counterexample].**
2 / frame is a power of two, so scaling earlier (the merge step's 0.5 constants, or the
inputs) is exact for normal values, but the C674x flushes denormals: with b = 2^-110 and
a = 2^-120, (a + b) · 2^-8 = 2^-118 + 2^-128 (a normal number), whereas a · 2^-8 flushes to
0 and a · 2^-8 + b · 2^-8 = 2^-118. A fold would save about 1.05k cycles (NORMAL, 0.5k
FAST) a frame and would come under the accuracy rule (§9.4) and the listening list
(§9.6); the bit-identical call is used instead. A scale inside a last-stage butterfly
kernel would be identical (the same (zar + br) · inv), at about +160 B for the same 1k.

- **Proof.** `test_wnr_cycles.py` runs `wnr_rpost` and `wnr_ipre` on symbolic spectra for
  five shapes (1, 2, 3, 63 and 127 pairs, twiddle steps 1 and 2): the stores must be the
  hash-consed operation graphs of the C definitions, in the cycles above, with the
  callee-saved registers kept. `wnr_bitrev` runs on symbolic data for 2, 4, 8, 128 and 256
  points (both used sizes, so exhaustive for them): it must store exactly each swap.
  `tests/c674x_emu.py` gained BITR (one delay slot, SPRUFE8B) and XOR of a symbolic value
  with a constant, as one node (XOR is commutative, so operand order is immaterial).
- **Identity.** `test_wnr.c` passes, including the 20,000 transforms against the frozen
  old FFT (`tests/wnr_fft_ref.c`); the interpreter's output digests of both modes are
  unchanged.
- **Code.** 176 B smaller in every image (the three kernels are 488 B; GCC's loops,
  including a copy of `wnr_rfft`'s loop specialised for frame 512, were larger). Region A
  spare [verified, layouts]: no-borrow 768 B, canary 224 B, `dnr_v2b_nlms` 192 B.
- **Stack [inferred, `-fstack-usage`].** `wnr_rfft` now takes 40 B (`wnr_irfft` 24 B), so
  the deepest chain is 24 + 120 + 40 + 56 + 72 = 312 B, 8 B more than (e)'s 304 B. The
  kernels use none.

Saved: 27.6k cycles (−20.0 %) in the NORMAL worst block over (e), 13.6k (−19.4 %) in FAST;
from the (a2) baseline, 139.7k (−55.9 %) and 63.2k (−52.8 %). Each 512-point transform is
now 8.4k (forward) and 9.5k (inverse): butterflies 5.5k, `runs` 1.2k, `cfft` 0.56k, bit
reversal 0.53k, split step 0.55k, scale 1.05k (inverse). What remains of the worst NORMAL
block [measured]: `wnr_process` 58.2k and `expf` 31.1k, which are (f); the transforms
about 18k.

**(f) [verified: translation validation, interrupt-drain run, host bit identity, interpreter
digest]: the per-bin loops and `expf`.** Profile of (e2)'s image before the change
[measured, worst NORMAL block]:

| part | cycles | per bin |
|---|---:|---:|
| `update_noise` loop with its `expf` calls' set-up | 31,628 | about 123 |
| `expf` (257 calls) | about 31.1k | about 121 |
| `apply_gain` loop | 26,214 | 102 |
| rest of `wnr_process` | about 0.3k | |

One hand-scheduled software-pipelined loop, `wnr_bins` in `wnr.c` (top-level `__asm__` for
the C674x; the host keeps a C function with the same definition), now does both loops and
`expf`:

- `wnr_bins(work, noise, spp, prev, bins, oversub, gain_floor, startup, seen, inverse)`:
  per bin, the noise tracker (or the start-up average), the decision-directed SNR and the
  floored gain applied to the spectrum, with the same float operations in the same order
  as the C. Every division is the C674x sequence of `wnr_div.h`, `expf` is the runtime's
  (`dsp/target/rt/expf.c`: the same range reduction, polynomial and exponent scaling,
  inlined), and every branch is a select. So `expf` needed no approximation: (f) is
  bit-identical, and the accuracy rule (§9.4) and the listening list (§9.6) are not
  involved.
- ii = 46, 8 stages, 46 (bins + 7) + 46 cycles a call: 12,190 for 257 bins. It is a
  branch loop with predicated stores, not an SPLOOP (an iteration is far longer than the
  loop buffer allows). The schedule was found by a list scheduler and a modulo register
  allocator (scratch tooling, not committed).
- **WS10 DF fix [verified: interpreter].** That schedule broke SPRUFE8B 3.8.12 in 8 places
  (a single-cycle instruction on a unit 3 cycles after an ADDSP there: two register-file
  writes in one cycle, undefined). 6 were fixed by moving units or moving an instruction
  earlier; the last 2 needed ii = 47 (one cycle added after the old branch packet; no
  assignment of units works at ii = 46, and a local search of up to two time and unit
  moves found nothing). Now 47 (bins + 7) + 46 cycles a call: 12,455 for 257 bins
  (`patches/dnr-v2b/README.md`).
- `per_bin` makes one call in every frame (outside start-up `wnr_bins` ignores `seen` and
  `inverse`), so GCC keeps a single call path. Constants come from a 26-word table
  (`wnr_bin_k`) or are built with SET and MVK.
- **Speculative loads [verified in the interpreter, the test's shapes].** The pipeline
  loads a few words outside [0, bins) of each array; with the state's layout (history,
  `work`, `noise`, `spp`, `prev_g2_snr`, then the fields) every such read is inside
  `wnr_state`: `work` −56 to +44 B, `noise` −20 B, `prev_g2_snr` +4 B. The test makes
  only the state and the image readable.

**Interrupts: the kernel must be single-assignment code [verified].** The main loop runs
with GIE set (§4.1), and the per-bin loop is not an SPLOOP, so INT5 and the UART interrupt
can arrive inside it. An interrupt lets every issued instruction complete before the
handler runs, so a result lands earlier than the schedule assumed. A schedule may
therefore not read a register's old value after an instruction that writes it has issued
(multiple assignment). The first schedule (ii = 36: worst blocks 30,794 and 16,890) did
that. The interpreter gained a drain mode, which lands every pending write at each packet
boundary outside a branch's delay slots, as an interrupt would; that schedule stored 25 wrong
values under it. ADR 0007 rules out disabling interrupts. The shipped schedule reserves
each register from the cycle after its producer issues to its last read. The search
found no allocation below ii = 46: ii 36 to 44 failed in every configuration tried, and
the search at ii 44 and 45 with an exact allocator was stopped unfinished. Single
assignment costs 10 cycles a bin, 2.5k in the NORMAL worst block.

- **Proof.** `test_wnr_cycles.py` runs the image's `wnr_bins` on symbolic data for 25
  shapes (1, 2, 3, 129 and 257 bins; steady state, and start-up frames with `inverse`
  0 and not 0), each
  plain and with interrupts drained. The stores must be the hash-consed operation graphs of
  the C definition (the reference builds the division and `expf` as the DSP computes
  them), in 46 (bins + 7) + 46 cycles, with the callee-saved registers kept. A second
  test compares one concrete call with the C. `tests/c674x_emu.py` gained INTSPU and
  symbolic integer ADD, SHL, CMPLT and CMPGT, and RCPSP, INTSP, INTSPU and SPTRUNC of
  symbolic values, as nodes.
- **Identity.** `test_wnr.c` passes (modes 512 and 256, including the 20,000 transforms);
  the output digests of both modes are unchanged.
- **Code.** 280 B smaller in every image (`wnr_process` 916 B smaller, and `expf` (452 B)
  is no longer linked; the kernel and its table are added). Region A spare [verified,
  layouts]: no-borrow 1,048 B, canary 504 B, `dnr_v2b_nlms` 472 B.
- **Stack [inferred, `-fstack-usage`].** `wnr_process` takes 96 B (120 B before), so the
  deepest chain is 24 + 96 + 40 + 56 + 72 = 288 B, 24 B less than (e2). `wnr_bins` saves
  the callee-saved registers it uses in a 56 B frame: 176 B on its own path.

Saved: 76.7k cycles (−69.7 %) in the NORMAL worst block over (e2), 38.3k (−67.9 %) in
FAST; from the (a2) baseline, 216.4k (−86.7 %) and 101.6k (−84.8 %). What remains of the
worst NORMAL block [measured, per-function profile]: `wnr_bins` 12,190, the butterflies
11,018 and their driver 2,460, `wnr_wmac` 3,366, `cfft` 1,118, `wnr_bitrev` 1,062,
`wnr_copy` 655, the split and merge steps 1,097, the rest of `wnr_process` 274.

### 9.8 Interrupt audit of the hand-scheduled kernels [verified: interpreter, the proofs' shapes]

(f) found that the DSP main loop runs with GIE set (§4.1) and that hand-pipelined code
outside an SPLOOP must be single-assignment (§9.7). This pass runs every hand-scheduled
kernel we ship, and the code around each loop, through an interrupt model on the shapes of
its existing proof.

**How SPLOOP takes an interrupt [verified: SPRUFE8B §7.13, §7.9.2, §7.14].**

- §7.13.1: an interrupt is taken only on a stage boundary, outside a branch's delay slots,
  not while the loop is loading, draining or reloading, not in the first 3 cycles after
  SPLOOPD/SPLOOPW, and (SPLOOP, SPLOOPD) only while ILC ≥ ⌈dynlen / ii⌉. Interrupts are
  disabled automatically 2 cycles before an SPLOOP.
- §7.13.4 (pipe-down): the buffer stops starting iterations and drains the ones already
  started through the epilog, in their own schedule; then every pending register write
  completes and the handler runs. IRP holds the SPLOOP packet's address.
- §7.9.2: after the drain, ILC holds the iterations not yet started. §7.13.2 and §7.13.5
  (pipe-up): the return re-enters at the SPLOOP and pipes the loop up again with that
  count; instructions in parallel with the SPLOOP, and SPMASKed instructions from program
  memory, execute as NOPs; the handler must restore ILC (and RILC, ITSR).
- So an interrupted SPLOOP of N iterations is the same loop with k iterations, all writes
  landed, then the loop with N − k [inferred from the clauses above]. **Multiple assignment
  inside an SPLOOP body is safe** as long as each value stays within its own iteration: the
  epilog keeps every started iteration's timing. **It is not safe** when a value crosses
  from one iteration to a later one while a write to the register is in flight: after the
  pipe-down that write has landed, and the first iteration after the pipe-up reads the
  newer value. A positive control (below) shows the model catches exactly that case.

**The interpreter.** `tests/c674x_emu.py` gained `Machine.sploop_interrupt`. It interrupts
every SPLOOP at one stage boundary, as above: started iterations finish through the
epilog, every write lands, and the loop runs again with the rest. It offers every boundary
from the first (one iteration started) up to the last with ILC ≥ ⌈dynlen / ii⌉. That is a
superset of §7.13.1's set, because the model does not exclude the loading stages, so it
covers either reading of "loading". `c674x_emu.interrupt(machine, case)` turns it on
together with (f)'s `drain` (every result lands at each packet boundary outside a branch's
delay slots), which covers the call set-up, the code between the loops, and the code after
each epilog.

- **(f)'s drain mode under-approximated SPLOOPs [verified, code].** It drained only
  between packets issued from program memory. The SPLOOP path never drained, so it treated
  every loop as uninterruptible. It never flagged a loop that was safe on the hardware.
- **Draining at every cycle inside the buffer would over-approximate [verified, scratch
  run].** Landing everything at every cycle inside the loop buffer (the non-SPLOOP rule
  applied naively) breaks all six FFT and sample kernels (`wnr_bfly`, `wnr_wmac`,
  `wnr_copy`, `wnr_rpost`, `wnr_ipre`, `wnr_bitrev`). Each one relies on SPLOOP's
  stage-boundary pipe-down for its intra-iteration multiple assignment, which §7.13.4
  makes safe. The model above is the one the hardware has.
- **Positive control [verified,
  `test_model_breaks_a_value_carried_across_iterations_in_flight`].** An ii = 2 SPLOOP
  stores a6 one cycle after its own MPYSP issues, so it stores the square from two
  iterations back. Interrupted at the first boundary, the iteration after the pipe-up
  stores the previous iteration's square instead, and the test sees it.

**Results.** Each kernel's translation validation (stores equal the hash-consed graphs of
the C or the specification, callee-saved registers kept) runs plain and with interrupts at
the first, second and last boundary ("first", "second", "last") in every SPLOOP, with
`drain` on. Cycle pins are checked only plain, because an interrupt adds the drain and the
pipe-up. Where a shape has at least 24 trips, the tests also check that the interrupt was
taken. In a scratch run (not committed: about 3 minutes per kernel family) every boundary
of every SPLOOP was tried for every proof shape of the FFT and sample kernels, and every
boundary up to taps + 50 (plus the last five) for perf-lms and the NLMS kernel. All passed.

| Kernel | In dsp-final | Interrupt model | Tag |
|---|---|---|---|
| D10.1 `lms()` rewrite (`patches/perf-lms/`), SPLOOP | yes | pass: 9 shapes × 4 cases; scratch sweep of every boundary, 6 shapes (≈ 9.4k interrupts) | verified |
| `perf-lms-dnroff` (alternative, not in the final) | no | pass: while-on shapes, plain and "last" | verified |
| D10.2 perf-idle pads | yes | pass: 32 cases with `drain`. The only overlap is the LDHU into a1, issued in `b pad2`'s delay slots and still in flight at PAD2's first packet; nothing reads a1 before the `[!b1] mvk` that may overwrite it three packets later, so landing it early changes nothing. No SPLOOP | verified |
| D10.9 (d) `wnr_bfly`, SPLOOP ii 4 | yes (in `dnr-v2b-nlms`) | pass: 24 shapes × 4 cases; every boundary at count 16 (committed) and every boundary of every shape (scratch) | verified |
| D10.9 (e) `wnr_wmac`, SPLOOP ii 2 | yes | pass: 7 shapes × 4; every boundary at 24 | verified |
| D10.9 (e) `wnr_copy`, SPLOOP ii 2 | yes | pass: 5 shapes × 4; every boundary at 24 | verified |
| D10.9 (e2) `wnr_bitrev`, SPLOOP ii 2 | yes | pass: 5 shapes × 4; every boundary at 32 | verified |
| D10.9 (e2) `wnr_rpost`, `wnr_ipre`, SPLOOP ii 4 | yes | pass: 5 shapes × 2 × 4; every boundary at 24 | verified |
| D10.9 (f) `wnr_bins`, branch loop | yes | pass: (f)'s own `drain` test (25 shapes); no SPLOOP | verified |
| WS11 `feat_nlms` NLMS kernel (owner WS11), 5 SPLOOPs | yes (`dnr-v2b-nlms`) | pass: 9 shapes × 4, built and as placed (3 shapes × 4); scratch sweep, 5 shapes (≈ 10.7k interrupts) | verified |
| WS11 `lms_entry` dispatcher (owner WS11) | yes | pass: both paths, every level, with `drain`; no SPLOOP | verified |

Also run, not committed [verified, scratch]:

- The whole `wnr_process` stream of each mode (GCC's code with every kernel, concrete
  data) with `drain` and SPLOOP interrupts at boundaries 0, 3 and −1 keeps its output
  digests (1,372 and 1,141 SPLOOP interrupts taken).
- The `dnr_v2b_nlms` chain tests with interrupts all pass; only the cycle pin of
  `test_an_nlms_block_costs_less_than_a_wiener_frame` moves, as interrupts add cycles.

**Interpreter limits checked against these kernels [verified: sources, SPRUFE8B].** None of
the following reaches a proof here:

- No kernel uses SPLOOPD or SPLOOPW (the interpreter runs only unconditional SPLOOP).
- No SPLOOP body holds a protected-load packet, and no kernel starts post-loop code inside
  its epilog. The interpreter refuses both, and every run above completed.
- The interpreter adds a stall for a cross-path read of a register written in the previous
  cycle even when a load wrote it. SPRUFE8B §7.15.2 says no stall is inserted in that
  case. This is conservative: it can only over-count cycles outside the buffer or refuse
  code, never accept a wrong result.

**Not covered.**

- Two interrupts in one loop, and different boundaries in different loops of one run, are
  not enumerated. Each pipe-up is a fresh loop of the remaining count, so they compose,
  but that is inferred.
- Stock `lms()` (not ours, and already run with interrupts on every radio) passed under
  the model in a scratch run at boundaries 0 and −1; the committed stock tests stay plain.
- The interrupt handlers themselves were not checked against §7.13's rules here: they must
  save and restore ILC, RILC and ITSR. §2.6 found 194 SPLOOPs in stock `.text`, so stock
  handlers already meet these rules [inferred].
- Stalls and memory effects of the handler are outside the model.

## 10. D10.10: stock CW APF FIR loops (stage 0x1180692C): already at the identical floor

Date: 2026-12-04. Brief: a light pass, rewriting the APF FIR loops as SPLOOPs if that
gives a cheap saving. Result: **stopped before writing code.** The stock FIR inner loops
are already SPLOOPs at the bit-identical floor, so a loop rewrite has no tap cost to win.
No patch set was built. The input is `analysis/features/apf_stock.md` (WS11 D11.5a).

### 10.1 The run routine 0x11814970 [verified, listing]

All seven FIRs (A_t and B_t at 291/189/101 taps, C at 91) run through the one routine
0x11814970, called three times per sample from 0x118062D4 (`callp` at 0x11806470/
0x11806498, 0x118064F8 and 0x11806514). Per call it:

1. stores x at `line[idx]`, then sets `idx = (idx + 1) mod N` through the signed remainder
   0x118168E0 (a SUBC loop run in the delay slots of stacked branches);
2. runs `Σ line[(idx + k) mod N] · table[k]` as **two `sploopd 4` loops** (0x118149C2 and
   0x118149F6), split at the wrap of the circular line, with the second skipped when it
   is empty. Each body is `ldw ‖ ldw; (nop 4); mpysp; nop 3; addsp a3,a5,a5`. The
   accumulator a5 starts at +0.0 and the second loop continues it, so the sum is one
   chain in tap order.

The first loop sits in a fetch packet with the PROT bit set (header 0xE1700004 at
0x118149DC), so its load pair costs 4 NOP cycles, the same as the second loop's explicit
`nop 4`.

**ii = 4 is the floor for this sum [verified, SPRUFE8B].** ADDSP has 3 delay slots, so an
`addsp` that reads the previous one's result can issue at most every 4 cycles. Keeping
stock's operations in stock's order (one accumulator, tap order, +0.0 start), as WS10's
identical class requires, leaves nothing to gain inside the loop. The D11.5a estimate of
"4 cycles per tap" was right; it was not a sign of a slow loop.

### 10.2 Measured cost [measured in the interpreter; remainder stub inferred]

`analysis/perf/scripts/apf_fir_cost.py` runs stock 0x11814880–0x11814A1F in
`tests/c674x_emu.py` on concrete random data (seed 1) and checks each result bit for bit
against a plain float sum in the same order. All runs matched. The script adds four
model extensions locally (§10.4). The remainder 0x118168E0 is a stub that charges 16
cycles, counted by hand from the listing [inferred]; the CALLP's own 6 cycles are
modelled.

| FIR | taps N | cycles per call | of which overhead |
|---|---|---|---|
| A_1, B_1 | 291 | 1,243 | 79 |
| A_2, B_2 | 189 | 835 | 79 |
| A_3, B_3 | 101 | 483 | 79 |
| C | 91 | 443 | 79 |

That is 4N + 79 per call (4N + 68 when idx = N − 1 and the second loop is skipped,
1 call in N). The 79 cycles of overhead are about 22 for the remainder and its CALLP,
about 12 for the two loop drains, and the rest for setup and return.

Per 48-sample block in CW with APF on, FIRs only (three calls per sample):

| type | menu 111 | taps per sample | FIR cycles per block | of which taps (4 per tap) | of which overhead |
|---|---|---|---|---|---|
| 1 | NARROW | 673 | 140,592 | 129,216 | 11,376 |
| 2 | MEDIUM | 469 | 101,424 | 90,048 | 11,376 |
| 3 | WIDE | 293 | 67,632 | 56,256 | 11,376 |

These are 9.5 %, 6.9 % and 4.6 % of the 1,474,560-cycle block. The rest of the stage
(three `sinf` calls, phase updates, mixers, gain) is not measured: about 6–10k cycles
per block, inferred in `apf_stock.md` §5. The interpreter does not model cache or memory
stalls; their share on the radio is unverified.

### 10.3 What an identical rewrite could still save [inferred]

1. **Overhead trim, in place (light).** Replace the remainder call with a compare and
   conditional subtract, and run one SPLOOP with an in-loop wrap of the line pointer
   (`ldw *p++`, `cmpeq p,end`, `[c] mv start,p`: a 3-cycle recurrence, which fits
   ii = 4). Estimated 4N + ~25 per call: about **7.8k cycles per block** saved for every
   type (0.5 % of the block; 5.5 % of the NARROW FIR cost, 11.5 % of WIDE). Doing just
   the remainder saves about 2.9k. Proving stock by translation validation first needs
   §10.4's four extensions in `tests/c674x_emu.py` and a model of SUBC/NORM, or a
   proof that treats the remainder as an uninterpreted function.
2. **Several independent chains (not light).** The only way under 4 cycles per tap,
   with every sum kept in stock's order, is to run independent sums side by side.
   Within one sample, A → B → C are dependent. Across samples they are not: A(n + 1)
   needs only x(n + 1) and φ1, so one kernel can run A(n + 1), B(n) and C(n − 1) as
   three accumulators. C (91 taps) fits inside N ≥ 101. Each line keeps its own pointer
   and wrap, which costs 9 of the 16 .L/.S slots and 6 of the 8 load slots per 4-cycle
   iteration. That gives about 4N + ~150–250 per sample instead of 2 × 4N + 364 + 237:
   about **−75k (NARROW), −55k (MEDIUM), −39k (WIDE)** cycles per block (±2.4k). It needs a
   rewrite of the per-sample routine 0x118062D4 and the stage loop 0x11806AC0 (pipeline
   fill and drain inside each block). It also moves φ1's `sinf` one sample ahead of φ2
   and φ3's, which is identical only if 0x11813B20 is a pure function [unverified: it
   calls 0x11816E60 and 0x118172A0]. The proof would cover the whole per-sample routine,
   with `sinf` as an uninterpreted function. Several days' work, not a light pass.
   Interleaving several outputs of one FIR (four chains, about 1 cycle per tap) would
   need a linear copy of each line, N + 47 floats; there is no verified free RAM for
   that.

### 10.4 Interpreter gaps found [verified against SPRUFE8B; not fixed in `tests/`]

Running stock needed four things that `tests/c674x_emu.py` refuses. Each is modelled only
inside the lab script:

- **SPLOOPD** (SPRUFE8B 7.5.1.2, 7.9.3, table 7-4): ILC is written in parallel with the
  SPLOOPD, and for ii ≥ 4 the loop runs ILC + 1 times. The interpreter handles only
  SPLOOP.
- **A protected load inside an SPLOOP body**: the interpreter refuses it as outside the
  model. Table 3-14 says PROT adds 4 NOP cycles after every load in the fetch packet; the
  script treats it as a load plus `nop 4`. SPRUFE8B 7.7.3.3 mentions "the NOP cycles
  associated with … protected LD instructions" in an SPLOOP context, so the form is
  allowed. How a protected load is held in the loop buffer is not described
  [inferred].
- **Post-loop code inside the epilog** (`spkernel 0,3` with dynlen 10, ii 4, followed by
  `bnop …,5`): the script allows it only when the post-loop code is a lone BNOP whose
  NOP cycles cover the rest of the epilog.
- **Cross-path reads of load results.** SPRUFE8B 7.15.2: "No stall is required or
  inserted when the register being read has data placed by a load instruction." 7.16's
  assembler rule ("cannot be written in the previous cycle") is about that stall, so
  a loop-buffer instruction may read a just-loaded register over the cross path, as
  stock's `mpysp .M1X a0,b0,a3` does in the cycle b0 lands. The interpreter refuses this
  in the loop buffer, and outside it charges a 1-cycle stall that does not exist. That
  is conservative for the proofs: it rejects some valid code and over-counts some
  cycles; it never accepts invalid code. For whoever audits the interpreter.

With `drain=True` (§9.7) the stock routine still gives the same results. The interpreter
models interrupts only at packet boundaries outside the loop buffer, so this does not
test interrupts inside the SPLOOPs.
