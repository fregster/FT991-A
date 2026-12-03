# DNR kernel speed-up (`patches/perf-lms/`, WS10 D10.1)

`perf-lms.toml` replaces the DSP's leaky-LMS kernel `lms()` (0x1180D900–0x1180D9FF) with
our own hand-scheduled C674x code. The new code does the same float operations as stock,
on the same values, in the same order and with the same operand order. DNR output is
therefore bit-identical; only the cycle count changes.

- **Effect (cycle model, not yet measured on hardware):** one 48-sample DNR block goes from
  179,870 cycles to 26,795 cycles, 6.7 times fewer. That frees about 153k cycles in every
  block, with DNR on or off: stock `dnr_process` calls `lms()` whatever the level
  (`analysis/perf/NOTES.md` §3.1, step 6). D10.4 (`perf-lms-dnroff.toml`) also skips the
  remaining ~27k while DNR is off.
- **Status:** proved equal to stock by translation validation (below). The proof runs both
  routines in our own C674x model (`tests/c674x_emu.py`), which follows TI SPRUFE8B: it is
  a proof against that model, not a hardware measurement. It needs GNU binutils (and the
  pinned firmware for the stock side), so CI skips it; it was run locally. It has not been
  on a radio yet. The bench check is WS10 D10.5 (`docs/workstreams/WS10-performance.md`).
- **Guard:** the entry uses `expected_sha256`, the SHA-256 of the 256 stock bytes it
  replaces (`1e8a3b07…5dd4f5`), so the stock routine is not in this repository
  (CLAUDE.md rule 1).
- Composes with `dnr-v2a` and `dsp-noop-hook`; the tests build each pair.

## Design

Stock `lms()` runs its tap loop serially, at 28 cycles per tap. The rewrite runs the same
loop body from the SPLOOP buffer with an iteration interval of 4 cycles. A new tap starts
every 4 cycles while earlier taps finish. Four cycles is the floor for one accumulator,
because each tap's `addsp` into `y` needs the previous tap's result (ADDSP has 3 delay
slots).

Rules kept from stock (`analysis/perf/NOTES.md` §2):

- `y` starts at +0.0 and is one accumulator, summed in tap order with `addsp p, y`;
- per tap: `t = w + g1·(mu·x)`, `w' = leak·t`, store `w'`, `y += w'·x`, with stock's
  operand order on every instruction (SUBSP and ADDSP signed-zero results depend on it,
  SPRUFE8B);
- per sample: `g1 = beta·e` from the previous clipped `e` (or `e_prev` for the first
  sample); clip `y` to ±10, store `y`, then `e = d − y`, clip `e` to ±10, store `e`;
- `mu` (DP+404) and `leak` (DP+400) are loaded once per sample, as stock does;
- the return value is the last clipped `e`, or `e_prev` when there are no samples;
- it uses scratch registers only (A0–A9, A16–A31, B0–B9, B16–B31), reads A10, A12 and
  B10 without writing them, and never touches the stack.

The whole loop runs on the A side. A loop-buffer instruction may not read a register
over the cross path one cycle after that register was written (SPRUFE8B §7.16). The
first schedule broke that rule; the model refuses it (see the tests).

Hardware facts relied on, all **verified**:

| Fact | Source |
|---|---|
| MPYSP, ADDSP and SUBSP have 3 delay slots; CMPGTSP, CMPLTSP and SET have 0; LDW has 4 (0 for the address update) | SPRUFE8B, instruction pages |
| Hardware: ILC is written at least 4 cycles before an unconditional SPLOOP (its write latency); an ILC write in the 3 cycles before one is an exception. ILC = 0 runs no iterations. | SPRUFE8B §7.5.1.1, §7.9.1, §7.9.7 |
| Assembler only: an MVC to ILC in parallel with, or in the 3 execute packets before, an SPLOOP is an assembler error or warning, not a hardware rule. Here the MVC is 4 execute packets and 4 cycles before the SPLOOP. | SPRUFE8B §7.9.7 |
| A side reads at most one register from the other side's file per cycle (the 1X or 2X cross path); several units on that side may read that same register. The first schedule read a6 and a8 over 2X in one packet; the fix moves `mv .d2x a8,b20` one packet later. | SPRUFE8B §2.4, §3.8.3 |
| `SPKERNEL fstg,fcyc`: post-loop code starts `fstg·ii + fcyc` cycles into the epilog. `6,1` = 25 = dynlen 29 − ii 4, so it starts after the epilog. | SPRUFE8B §7.6, §7.9.4 |
| MVC and register branches cannot be in a loop body | SPRUFE8B §7.18 |
| FADCR = FMCR = 0 (round to nearest on .L1, .L2, .M1 and .M2). c_int00 sets both, and nothing else writes them. Moving operations from .L2/.M2 to .L1/.M1 keeps the rounding mode. | `analysis/perf/NOTES.md` §2.6 |
| `dnr_process` itself, `lms()`'s only caller, runs six SPLOOP(D) loops (the first at 0x1180DB84), and the image has 194. So the interrupt handlers already have to tolerate interrupts taken from the loop buffer. This rewrite adds no new interrupt context; the latency effect is in NOTES §2.6. | `analysis/perf/NOTES.md` §2.6 |

## Machine code [verified: tools/toolchain/assemble.py, GNU binutils 2.43.1 objdump]

Assembled by `tools/toolchain/assemble.py` (GNU binutils 2.43.1) and disassembled with
`tic6x-elf-objdump -D -EL`. This is our code, not Yaesu's. The 256 bytes have SHA-256
`8a4cf2f2b60b4b96ebfe51e21a83bab242822eb4c300f2df28188be13fe67097`.

```
1180d900: 00b00ad9   cmplt .L1 0,a12,a1          ; a1 = samples > 0
1180d904: 01280adb   || cmplt .L2 0,b10,b2       ; b2 = taps > 0
1180d908: 019006a1   || or .S1 0,a4,a3           ; a3 = &x[n]
1180d90c: 091006a3   || or .S2 0,b4,b18          ; b18 = &w[0]
1180d910: 003008f1   || or .D1 0,a12,a0          ; a0 = samples left
1180d914: 0b2808f2   || or .D2 0,b10,b22         ; b22 = trip count
1180d918: 90001e91   [!a1] b .S1 0x1180d9f4      ; no samples: return e_prev
1180d91c: 0a9806a3   || or .S2 0,b6,b21          ; b21 = &e_out
1180d920: 03a80fd9   || or .L1 0,a10,a7          ; a7 = e = e_prev
1180d924: 09981fdb   || or .L2X 0,a6,b19         ; b19 = &d
1180d928: 04a018f0   || or .D1X 0,b8,a9          ; a9 = beta
1180d92c: 7b00002b   [!b2] mvk .S2 0,b22         ; taps <= 0: ILC = 0 runs no taps
1180d930: 0f000029   || mvk .S1 0,a30
1180d934: 0a2018f2   || or .D2X 0,a8,b20         ; b20 = &y_out (2X: one source per packet)
1180d938: 0f209068   mvkh .S1 1092616192,a30     ; a30 = +10.0f
1180d93c: 0ffbff88   set .S1 a30,31,31,a31       ; a31 = -10.0f
1180d940: 0900656d   ldw .D2T1 *+b14(404),a18    ; sample: mu
1180d944: 080c06a1   || or .S1 0,a3,a16          ; x pointer for mu*x
1180d948: 088c1fdb   || or .L2X 0,a3,b17         ; x pointer for w'*x
1180d94c: 0ec818f1   || or .D1X 0,b18,a29        ; w store pointer
1180d950: 06d803a3   || mvc .S2 b22,ilc          ; 4 cycles before SPLOOP
1180d954: 0a1d2e01   || mpysp .M1 a9,a7,a20      ; g1 = beta*e
1180d958: 0e00a358   || mvk .L1 0,a28            ; y = +0.0
1180d95c: 0c00646d   ldw .D2T1 *+b14(400),a24    ; leak
1180d960: 08480fdb   || or .L2 0,b18,b16         ; w load pointer
1180d964: 018c8058   || add .L1 4,a3,a3          ; next sample's &x[n]
1180d968: 02cc36e4   ldw .D2T1 *b19++(4),a5      ; d[n]
1180d96c: 00000000   nop 1
1180d970: 01838000   sploop 4                    ; one tap every 4 cycles
1180d974: 08c03664   ldw .D1T1 *a16++(4),a17     ;  c0  x
1180d978: 00006000   nop 4
1180d97c: 09c64e00   mpysp .M1 a18,a17,a19       ;  c5  mu*x
1180d980: 00004000   nop 3
1180d984: 0b4036e4   ldw .D2T1 *b16++(4),a22     ;  c9  w
1180d988: 0ace8e00   mpysp .M1 a20,a19,a21       ; c10  g1*(mu*x)
1180d98c: 00004000   nop 3
1180d990: 0bd6c218   addsp .L1 a22,a21,a23       ; c14  w + g1*mu*x
1180d994: 00004000   nop 3
1180d998: 0d4436e4   ldw .D2T1 *b17++(4),a26     ; c18  x again
1180d99c: 0cdf0e00   mpysp .M1 a24,a23,a25       ; c19  w' = leak*(...)
1180d9a0: 00004000   nop 3
1180d9a4: 0cf43674   stw .D1T1 a25,*a29++(4)     ; c23  store w'
1180d9a8: 0deb2e00   mpysp .M1 a25,a26,a27       ; c24  w'*x
1180d9ac: 00004000   nop 3
1180d9b0: 06434001   spkernel 6,1                ; c28  continue after the epilog
1180d9b4: 0e736218   || addsp .L1 a27,a28,a28    ; c28  y = w'*x + y
1180d9b8: 000029c0   sub .D1 a0,1,a0             ; samples left
1180d9bc: 00002000   nop 2                       ; last addsp lands
1180d9c0: 00fb8e60   cmpgtsp .S1 a28,a30,a1      ; clip y
1180d9c4: 8e780fd8   [a1] or .L1 0,a30,a28
1180d9c8: 00ff8ea0   cmpltsp .S1 a28,a31,a1
1180d9cc: 8e7c0fd8   [a1] or .L1 0,a31,a28
1180d9d0: 03f0a239   subsp .L1 a5,a28,a7         ; e = d - y
1180d9d4: 0e5036f4   || stw .D2T1 a28,*b20++(4)  ; store y
1180d9d8: 00002000   nop 2
1180d9dc: cffff010   [a0] b .S1 0x1180d940       ; next sample (5 delay slots below)
1180d9e0: 00f8ee60   cmpgtsp .S1 a7,a30,a1       ; clip e
1180d9e4: 83f80fd8   [a1] or .L1 0,a30,a7
1180d9e8: 00fceea0   cmpltsp .S1 a7,a31,a1
1180d9ec: 83fc0fd8   [a1] or .L1 0,a31,a7
1180d9f0: 03d436f4   stw .D2T1 a7,*b21++(4)      ; store e
1180d9f4: 008ca363   bnop .S2 b3,5               ; return
1180d9f8: 021c0fd8   || or .L1 0,a7,a4           ; A4 = last e
1180d9fc: 00000000   nop 1                       ; padding, never executed
```

The fetch packet at 0x1180DA00 is left as it is. It holds stock `lms()`'s old exit path,
which is now unreachable, and the first instructions of `dnr_process`. The tail of each
sample loads `d` for one sample beyond the last. That read stays inside L2 RAM and its
value is unused; the model checks that no output depends on it.

## Verification (`tests/golden/test_perf_lms.py`)

The C674x interpreter `tests/c674x_emu.py` runs objdump listings cycle by cycle, with
delay slots, compact fetch-packet headers (including PROT stalls) and the SPLOOP buffer.
It refuses unit, data-path and cross-path conflicts, and any write still in flight at
return. Inputs are symbolic and live at the real buffer addresses from the call at
0x1180DC90 (`x`, `w`, `d`, `mu`, `leak`, `beta`, `e_prev`). Results are hash-consed
operation graphs, so identical graphs mean bit-identical outputs.

| Check | Needs | Trip counts |
|---|---|---|
| Rewrite = reference model: return value, every word of `w`, `y` and `e`, nothing else written, callee-saved registers kept | binutils | 128×48 (the real call), 1×1, 2×3, 5×2, 4×1, 0×3, −3×2, 3×0, 2×−1 |
| Stock = the same reference model | binutils, firmware | the same |
| Stock and rewrite agree bit for bit on random float32 data; stock > 6× the rewrite's cycles | binutils, firmware | 128×48 |
| Rewrite = plain float32 arithmetic; under 28,000 cycles | binutils | 128×48 |
| The model refuses a loop-buffer cross-path read of a register written one cycle earlier | binutils | 4×1 |
| Builds on stock V01.12 to the pinned image; only `lms()` changes; composes with `dnr-v2a` and `dsp-noop-hook` | firmware | — |

The model counts instruction cycles only. L2 bank conflicts and cache effects are not in
it, and they apply to stock as well. D10.5 measures the real figure on the bench.

## Build (local only, never commit the output)

```
uv run ft991a build path/to/AH067_V0112.dat patches/perf-lms/perf-lms.toml -o build
```

Pinned output: SHA-256
`bab8d0043287eced982863071c1b8e122b5ee311c53946ea601aefd34643ea88`, 123,972 bytes. The
size is the same as stock; only the bytes of `lms()` change.

## Release gate

1. The tests above pass, including the firmware-gated ones.
2. Bench procedure D10.5, run by the maintainer: DNR on and off at each level, audio by
   ear and recorded, with the result compared to stock. Because the output is
   bit-identical, any audible difference is a fault.

## D10.4 variant: `perf-lms-dnroff.toml` (near-identical)

`perf-lms-dnroff.toml` is this routine plus a skip while DNR is off (WS10 D10.4). It
replaces the same 256 bytes, so build it **instead of** `perf-lms.toml`, never with it.
Leave both out to get stock. It is the only near-identical set in WS10: its output differs
from stock in a bounded way, set out below, and must never be merged into an identical-class
set.

**Why in place, not a wrapper on the call.** The brief asked for the `callp` at
0x1180DC90 to be retargeted to a wrapper. A wrapper needs new code space. The only
verified-free space reachable without adding a `.dat` record is the gap at 0x1181EB24, and
patch sets can only use it by growing the record at 0x1181EAC4 contiguously from
0x1181EB24. `dnr-v2a` and `dsp-noop-hook` already do that, and two sets that both grow it
cannot be built together (overlapping sections). A new record is
unverified (`analysis/dsp/NOTES.md` §7.3). Putting the two extra instructions into the
rewritten routine needs no new space, and the set composes with `dnr-v2a` and
`dsp-noop-hook`. The cost is that D10.4 comes only together with D10.1.

### Facts it relies on [verified]

| Fact | Evidence |
|---|---|
| The skip condition is `*(u16*)0x1182F5C4 == 0`, the value stock's bypass tests | `analysis/perf/NOTES.md` §3.1 step 10, §3.3 rule 1 |
| Skipping must return A4 = A10; the caller stores A4 as e_prev | NOTES §3.3 rule 2 |
| A11 = 0x1182F5C4 at the call. `dnr_process` sets it at 0x1180DA10/14 and nothing writes A11 before 0x1180DC90. The only callee before the call is the biquad 0x11811AA8, which never names A11 and calls nothing. There are no branches out of the function and back. | `test_a11_holds_the_latch_address_at_the_call` (firmware) |
| A branch taken while the SPLOOP buffer is active idles the buffer, and execution continues at the target (branching around a loop) | SPRUFE8B §7.14, example 7-16 |
| No other code reads w, y, e or e_prev | NOTES §3.2 |

## D10.4 variant: machine code [verified: tools/toolchain/assemble.py, GNU binutils 2.43.1 objdump]

The variant is the listing above with two instructions added and the `nop 1` before
`SPLOOP` and the final padding word removed. The 256 bytes have SHA-256
`4fb230bb64ac9bcd9add9db8c3bde5ec7db6ffa3475b151c55cfbfa1497df80a`. The changed packets:

```
1180d92c: 7b00002b   [!b2] mvk .S2 0,b22
1180d930: 0f000029   || mvk .S1 0,a30            ; mvkl 0x41200000
1180d934: 0a2018f3   || or .D2X 0,a8,b20         ; b20 = &y_out (moved here as in perf-lms)
1180d938: 012c0204   || ldhu .D1T1 *+a11(0),a2   ; a2 = latched DNR level (lands 5 cycles later)
...
1180d96c: 02cc36e4   ldw .D2T1 *b19++(4),a5
1180d970: b0001310   [!a2] b .S1 0x1180d9f8      ; off: branch around the loop to ret
1180d974: 01838000   sploop 4
...
1180d9f8: 008ca363   bnop .S2 b3,5               ; ret
1180d9fc: 021c0fd8   || or .L1 0,a7,a4           ; a4 = a7 = A10 (e_prev) on the skip path
```

- **On** (`latched ≠ 0`): the branch is not taken, and the code is perf-lms
  instruction for instruction. It takes the same number of cycles, because the branch replaces a `nop 1`.
  A2 is not used anywhere else, so for the later samples the branch is never taken.
  An untaken branch blocks interrupts for its 5 delay slots (§7.14), once per sample.
- **Off** (`latched == 0`): the branch is issued in the cycle before `SPLOOP` and lands
  4 cycles into the loop. That time covers only the first `ldw` of iteration 0, so
  only loads and pointer updates run and nothing is stored. The routine then returns
  A4 = a7, which is still A10. The model counts under 40 cycles.

## D10.4 variant: what changes on air [verified: model and host model]

NOTES §3.3 derives what changes on air. While DNR is off, w and e_prev stop evolving. The next OFF→ON block runs the LMS on the
frozen state instead of the evolved one, and the reset after that block makes both
versions equal again. The output differs only in the 48 samples of that block:
`|Δout[k]| ≤ (k·fade_step)·20`, with k = 0..47 (fade_step 1e-4 on stock tables, ≤ 0.0094; stage
A's 5e-5 and ×3.1622777 output scaling give ≤ 0.0149). `lab/tests/test_lab_dnr_skip_while_off.py` checks
this block by block on the host model for the stock, third-party, FTDX10-table and stage-A
variants, over three on/off patterns.

The bound is reached. The stock level-0 step (B[0] = 0.5) drives the weights to
|w| ≈ 15–60 while DNR is off, so stock's evolved `y` sits on a ±10 clip rail. That
first block therefore already mixes a meaningless, faded `y` into the output in stock.
D10.4 only changes which stale state is faded in.

## D10.4 variant: verification and build

| Check (`tests/golden/test_perf_lms.py`) | Needs |
|---|---|
| The listing is perf-lms plus `ldhu *+a11(0),a2` and `[!a2] b ret`, and nothing else | binutils |
| On (three latch words): equals the reference model for all nine trip-count pairs; callee-saved kept | binutils |
| Off (prev 0 and 7): returns `e_prev` itself, writes nothing, < 40 cycles, for all nine pairs | binutils |
| On, random data: perf-lms and the variant agree bit for bit and cycle for cycle | binutils |
| Reads only the latch halfword (a load from the next word is refused) | binutils |
| A11 holds 0x1182F5C4 at the call | binutils, firmware |
| Builds to the pinned image; composes with `dnr-v2a` and `dsp-noop-hook`; refuses to build with `perf-lms` | firmware |

```
uv run ft991a build path/to/AH067_V0112.dat patches/perf-lms/perf-lms-dnroff.toml -o build
```

Pinned output: SHA-256
`96b1638d07842c2728e26c75de6a6b7018cd58e5122da3de783ec298525cecf6`, 123,972 bytes.

Release gate: the tests above, and the D10.5 bench steps for D10.4. Switch DNR off and
on repeatedly at several levels and listen at the switch-on instant, compared with stock.
The expected difference is at most one 4 ms block at ≤ −40 dB of the LMS output.
