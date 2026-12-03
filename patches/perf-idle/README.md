# perf-idle: IDLE while the DSP waits (WS10 D10.2)

**Class:** identical output. The DSP does the same work in the same order; it only sleeps,
instead of spinning, while nothing is waiting. **Status:** built and model-checked, not yet
run on a radio. The release gate is the D10.5 bench procedure `docs/bench/perf-dsp.md`
(images I, IL, ID).

## What it does

The DSP main loop (0x11815040) calls the command handler 0x1180EB20 and the receive task
0x11804A84 back to back, forever (`analysis/perf/NOTES.md` §4.1). When the block flag
(u16 0x11825C9C, set by INT5 every 12th interrupt) is 0, the receive task takes its early
exit at 0x11804A98 straight into its register-restore tail 0x11804CC0. The CPU therefore
polls continuously between audio blocks and never executes IDLE.

This set retargets only that early exit. The new path is:

```
if (uart_rx_count == 0 && CSR.GIE == 1 && IER.NMIE == 1 && IER.INT5 == 1)
    IDLE;                      // sleep until an interrupt has been serviced
callp 0x11817240               // the stock restore tail, back to the main loop
```

- The block flag was read by stock code a few cycles earlier.
- `uart_rx_count` (u16 0x1183336E) is what the INT6 receive ISR increments, and what
  the handler's read routine 0x1180F3F4 tests.
- **No sleep when work could be missed:**
  - a received byte is waiting;
  - interrupts are globally off: CSR.GIE = 0 or IER.NMIE = 0 (IDLE would never end; the
    NMIE check was added at the coordinator's review of #119);
  - INT5, the audio block tick, is not enabled.

  In each of those cases the code takes the stock path.
- The block path (flag ≠ 0) is untouched. So is every other caller and callee.

## Placement [verified: tests/golden/test_perf_idle.py]

The check needs eleven instructions. No `.dat` record is added or grown:

- a new record is unverified (`analysis/dsp/NOTES.md` §7.3);
- the gap is only usable by growing the 0x1181EAC4 record, which `dnr-v2a` and
  `dsp-noop-hook` already do.

The code lives instead in two compiler-alignment pads inside `.text`. Each is 28 zero bytes
after a tail call. Every such pad in `.text` is at most 7 words, so two are used:

| Pad | Fetch packet | Word 0 (kept) | Code |
|---|---|---|---|
| PAD1 | 0x11804CC0 | `callp .S1 0x11817240,a3`, the receive task's own restore tail | read count, CSR, IER; `b` PAD2 |
| PAD2 | 0x1180FC20 | `callp .S1 0x11817240,a3`, another function's restore tail | decide; IDLE; restore tail |

A BNOP's 12-bit displacement cannot reach PAD2 (45 KB away), so PAD1 uses a 21-bit `b`.
For the same reason PAD2 ends with its own `callp 0x11817240,a3`, the same tail call the
receive task makes, rather than branching back to 0x11804CC0. The restore helper returns
through the B3 it reloads, never through A3.

### Dead pads [verified: tests/golden/test_perf_idle.py]

`test_pads_are_dead_in_stock` ports the method of `analysis/dsp/scripts/gap_scan.py`
(NOTES §7.4) to the two pads (0x11804CC4–0x11804CDF, 0x1180FC24–0x1180FC3F). On stock
V01.12 it checks:

- Each pad is 28 zero bytes in a non-compact fetch packet. The packet's first word is
  `callp .S1 0x11817240,a3`.
- The helper 0x11817240 restores B3 with `lddw *++b15(8),b3:b2`, returns with
  `bnop .S2 b3,0`, and never names A3. The words after each tail call are therefore
  never fetched.
- No direct branch or call target in the vector table or `.text` falls in a pad (`b`, `bnop`, `callp`, `bdec`,
  `bpos`, `addkpc`).
- No MVK(L)/MVKH pair forms a pad address, and there is no MVKH of 0x1180/0x0080 without a visible low half.
- No 32-bit value at any byte offset of any data record equals a pad address, global or
  0x008xxxxx alias. That covers pointers, switch tables and `.cinit` payloads.
- Positive controls: the scan does find the stock exit to 0x11804CC0, the next function
  at 0x1180FC40, and the formed addresses 0x11825C9C and 0x1183336E.

An address computed by arithmetic from an unrelated base is not modelled [inferred: none],
as for the gap.

## Machine code [verified: tools/toolchain/assemble.py, GNU binutils 2.43.1 objdump]

The pads are assembled as whole fetch packets from their base, because GNU as aligns `.text` to
32 bytes. Word 0 is the stock tail call, re-emitted bit-identically; the tests check this. The retarget
is a single word inside a compact packet. It is given as hex, and the firmware test
disassembles the patched packet.

```
11804a98: d122a120   [!a0] bnop .S1 0x11804cc4,5   ; was ...0x11804cc0,5 (flag == 0 exit)

11804cc0: 1024b010   callp .S1 0x11817240,a3       ; stock tail (unchanged, never falls through)
11804cc4: 0299b729   mvk .S1 13166,a5              ; c1: mvkl 0x1183336E
11804cc8: 0015ec92   || b .S2 0x1180fc24           ;     to PAD2, lands at c7
11804ccc: 0288c1e9   mvkh .S1 0x11830000,a5        ; c2: a5 = &uart_rx_count
11804cd0: 000403e2   || mvc .S2 csr,b0             ;     b0 = CSR
11804cd4: 00940205   ldhu .D1T1 *+a5(0),a1         ; c3: a1 = count (readable at c8)
11804cd8: 011003e2   || mvc .S2 ier,b2             ;     b2 = IER
11804cdc: 00004000   nop 3                         ; c4-c6: rest of the delay slots

1180fc20: 100ec410   callp .S1 0x11817240,a3       ; stock tail (unchanged, never falls through)
1180fc24: 00802f5a   and .L2 1,b0,b1               ; c7: b1 = GIE
1180fc28: 408b5f0a   [b1] extu .S2 b2,26,31,b1     ; c8: b1 = GIE ? IER bit 5 (INT5) : 0
1180fc2c: 408bdf0a   [b1] extu .S2 b2,30,31,b1     ; c9: b1 = b1 ? IER bit 1 (NMIE) : 0
1180fc30: 5084a358   [!b1] mvk .L1 1,a1            ; c10: GIE, NMIE or INT5 off -> busy
1180fc34: 8007a120   [a1] bnop .S1 0x1180fc3c,5    ; c11: busy -> skip the IDLE
1180fc38: 0001e000   idle                          ; sleep until an interrupt is serviced
1180fc3c: 100ec410   callp .S1 0x11817240,a3       ; stock restore tail -> main loop
```

Registers: the code writes only A1, A5, B0, B1 and B2.

- All are scratch. B2 is reloaded by the restore helper.
- The way back to the main loop names none of them: the restore helper and the
  main-loop packet (`test_the_way_back_to_the_main_loop_ignores_the_clobbered_registers`).
- The handler 0x1180EB20, called next, writes them before reading them on the paths read
  by hand (its entry and the read routine 0x1180F3F4). Whether no path in the handler
  reads them first is not proven exhaustively [inferred: C6000 ABI; they are not argument registers].
  Their stock values at that point are leftovers of the previous pass anyway.

## IDLE and interrupt rules used [verified: TI SPRUFE8B, July 2010]

- **IDLE** (instruction set, "IDLE"): "Performs an infinite multicycle NOP that terminates
  upon servicing an interrupt, or a branch occurs due to an IDLE instruction being in the
  delay slots of a branch." The opcode has no condition field, and IDLE cannot share an execute packet with a
  multicycle NOP (§3.8.11.4). Here it is alone, and not in any branch's delay slots.
- **Return point** (§5.5.2): "an interrupt causes annulment of any but the first cycle of a
  multicycle NOP. In that case, the address of the next execute packet in the pipeline is
  saved in NRP or IRP. This prevents returning to an IDLE instruction". So after the ISR,
  execution continues at 0x1180FC3C.

  An interrupt that hits IDLE's first cycle returns to the IDLE itself, which then waits
  for the next interrupt [inferred from the same sentence].
- **BNOP** (instruction set, "BNOP"): "The predication condition controls whether or not the
  branch is taken, but does not affect the insertion of NOPs". "The execute packets in the
  delay slots of a branch cannot be interrupted. This is true regardless of whether the
  branch is taken." The untaken `[a1] bnop` therefore finishes its 5 NOP cycles before
  IDLE starts.
- **MVC** reads CSR and IER on .S2 only, with 0 delay slots. CSR bit 0 is GIE, and IER bit n
  enables INTn.

## Lost wake-up [inferred]

The flag and the count are tested about 10 cycles before IDLE (the flag a few cycles
earlier still, by stock code). If an interrupt in that window sets the flag or queues a
byte, the CPU still enters IDLE, and the next interrupt wakes it. The same happens if an
interrupt hits IDLE's first cycle.

- INT5 fires 12 times per 4 ms block (NOTES §4.1), so the next interrupt comes at most
  about 333 µs later.
- The chain has more than 2 ms of slack per block (NOTES §4.3).
- A received byte stays in the 16-byte FIFO and the 32-byte ring. It is never lost, only
  answered up to 333 µs later.
- A strictly race-free form does not exist: IDLE with GIE = 0 never ends.

UART receive [verified: NOTES §5.1–5.3]:

- The FIFO trigger is 1 byte, so every received byte raises INT6, and that ends IDLE when INT6 is enabled.
- The handler's read routine 0x1180F3F4 reads only the count, index and ring in RAM; it never polls the UART.
- If INT6 were disabled, the next INT5 would still wake the loop within 333 µs.

## Verification (`tests/golden/test_perf_idle.py`)

| Check | Needs |
|---|---|
| Pads: word 0 is the stock tail call; the stock pad bytes are zero | — |
| From PAD1, for count ∈ {0, 1, 17, 0xFFFF} × GIE × NMIE × INT5, other CSR/IER bits set: IDLE exactly when count = 0, GIE = 1, NMIE = 1 and INT5 = 1. No stores; callee-saved, B3, SP and argument registers untouched; under 30 cycles | binutils |
| The pads read only the receive count (any other load is refused) | binutils |
| The built image from 0x11804A88 (after the save helper): flag ∈ {0, 1, 0x00010000} × the 32 cases above. Flag ≠ 0 reaches 0x11804AA0 with A4 = &flag, A0 = flag and A13 = B3, as in stock, and never IDLEs | binutils, firmware |
| The pads are dead in stock (above), with positive controls | binutils, firmware |
| The way back to the main loop ignores the clobbered registers | binutils, firmware |
| Pinned builds; no record added or grown; composes with `dnr-v2a` and `dsp-noop-hook` | firmware |

## Build (local only, never commit the output)

```
uv run ft991a build path/to/AH067_V0112.dat patches/perf-idle/perf-idle.toml -o build
```

Pinned outputs, each 123,972 bytes (the stock size). These are the images
`docs/bench/perf-dsp.md` calls I, IL and ID:

| Image | Sets | SHA-256 |
|---|---|---|
| I | `perf-idle` | `43fc4efb3f7a6d00d64343e189c21fa0d14315d8b2514d2490ac08644a34329c` |
| IL | `perf-idle` + `perf-lms` | `edb978d280c6f66d80b9f8f96386612d49d728595201dbb4059824ee89f364a9` |
| ID | `perf-idle` + `perf-lms-dnroff` | `3e8ab4ef6cb229a01c39118d39dc2cb140f6060a4e88c274a9c4edebcdc1b5e8` |

## Release gate

1. The tests above pass, including the firmware-gated ones.
2. D10.5 bench (`docs/bench/perf-dsp.md`), run by the maintainer:
   - audio identical to stock by ear and recording, over modes, TX/RX and band changes;
   - block timing unchanged on the bit-17 GPIO;
   - no lost or late UART traffic: no repeated MAIN↔DSP messages, and reply latency
     within one INT5 period;
   - supply current logged before and after, in the same mode and band, with DNR on and off.

D10.1 alone only frees cycles. This set is what turns freed cycles into idle time.
