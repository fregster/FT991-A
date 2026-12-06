# FT-991A DSP V01.12: reclaimable space survey, first and second pass

Follow-up to WS2 D2.2 (`NOTES.md` §7). The question is **bytes, not cycles**. With the NLMS
image, region A (0x1181EC00–0x11821FFF) had 24 B left when this survey started (472 B
after WS10 D10.9 (f), `dsp/target/README.md`), region B (0x11835FC0–0x11837FFF) has about
780 B, and the dead stock-DNF code has 1,472 B left after the NLMS kernel
(0x118071E0–0x1180779F).

**Second pass (§9):** the dead stock `.text` of §2.1 is now **verified (static)** for every
span of 40 B or more: 41 spans, **9,696 B in whole fetch packets** (9,440 B in the NLMS
image). Every indirect branch is classified, no code address is computed, and no data word,
formed address or live fall-through reaches any span.

This was static analysis only. Nothing from the firmware was executed. Tags follow `NOTES.md`:
**[verified]** means checked in the bytes or the listing, **[inferred]** means strong
reasoning that was not fully traced, and **[unverified]** means not checked.

There are two kinds of space, and they are not interchangeable:

- **Loaded space** holds code and constants, and must lie inside a record of the `.dat`.
  Growing a record or adding one is [unverified] with the boot loader (§7.3). Overwriting
  bytes inside an existing record is how every patch set works today.
- **Run-time RAM** holds state (NOLOAD). Our own init code sets it up after `c_int00`.

## 1. Tool: `scripts/reach.py`

```
python3 -I scripts/reach.py AH067_V0112.dat <tic6x objdump> [--patched stageb|nlms]
        [--min N] [--detail] [--cinit] [--top N]
```

The tool reads the `.dat` as data and walks the objdump listing (`-z`, so zero runs are
not collapsed).

**Roots.** The walk starts from:

- the container entry `c_int00` (0x11816DE0) and all 16 vectors;
- code pointers found in data. Every aligned word in the data records that lands on an
  instruction start in `.text`, as a global address or its 0x008xxxxx alias, is a
  candidate pointer. Words in `.const` are grouped into tables, split at the addresses that
  code forms. A table is live only while code that forms its base is reached. A word with no
  forming site (all `.cinit` words) is an unconditional root.

**Edges.**

- Direct `b`/`bnop`/`callp`/`bdec`/`bpos`. A conditional branch also falls through. An
  unconditional branch ends the flow after its 5 delay slots, counted in execute packets.
  The branch's own `nop n` counts, and a lone `nop n` costs n cycles.
- `callp` returns to the next packet. The exception is `callp 0x11817240`, the register
  restore tail, whose `b3` returns to the caller's caller.
- `addkpc` targets.
- MVKL/MVKH pairs that form an instruction start. These are reached when the forming
  instruction is.

**Output.**

- Unreached spans, each with its size, kind and evidence: references from unreached code,
  formed data addresses into `.text`, and the calls and constants inside the span.
- The whole 32-byte fetch packets inside unreached spans. These are the bytes new code can
  actually use, because a packet shared with live code keeps its header.
- With `--cinit`: for each `.cinit` destination, whether reached code forms an address
  inside it (MVKL/MVKH, B14 offsets, `adda*`, or pointer words in `.cinit`/`.const`).
- With `--patched`: the stock calls that a patch set retargets are removed, and the stock
  entry points our code calls are added (stage B: `dnr_process`, `stock_params_init`;
  NLMS: also `lms()`).

**Checks on the tool [verified].**

- With `--patched stageb`, the newly dead block is exactly **0x11806AEC–0x1180779F**:
  20 B of pad plus the DNF family 0x11806B00–0x1180779F, whose end §7.4 found by hand.
  Nothing else in the image becomes dead.
- It finds the uncalled functions that earlier notes had found by hand: the DNF clear
  helper 0x11806B00 (§7.4), the APF designer copy 0x11806788 (§13.3), the gate-setting copy
  0x1180EEB4 (§12.3), the buffer sender 0x1180F3C0 (§12.2), and the band-pass init copy
  0x11805F04 (`analysis/features/apf_stock.md` §4.1).

**Indirect branches.** The tool lists 77 register branches. A scratch classifier assigned
76 of them; one was not assigned and was not followed up. The 76 are:

| class | count | note |
|---|---|---|
| target formed by MVKL/MVKH | 23 | the 16 vectors, `c_int00`, and the RTS start-up code |
| return through a copy of `b3` | 38 | |
| `b irp` | 6 | interrupt returns |
| target loaded from memory | 9 | see below |

Of the nine loaded from memory:

- Four are switch dispatches: 0x1180384A, 0x118072F4, 0x1180AD2C and 0x1180ADE8. All four
  tables were found, at 0x1181EAC4, 0x1181EAEC, 0x1181EB00 and 0x1181EB14.
- Five are RTS start-up calls through pointers, at 0x11816464–0x11816538. The only code
  pointers in data are the two `.cinit` words that point at the `_nop` stub 0x11817220,
  which is the shape of TI's `_lock`/`_unlock` [inferred].

So every indirect transfer has a known target set [inferred]. The MAIN parameter link
(§12) has no function table: it is a state machine plus field stores.

**Not modelled.** Code addresses computed by arithmetic, such as a base plus an offset,
are not followed. None was seen. This is why every reachability result below is tagged
**[inferred]**, not [verified].

*Second pass (§9.2):* `reach.py` prints 77 because one branch is listed twice (it is
walked in two delay states); there are **76 distinct** register branches. All 76 are now
classified, including the one left open here, and computed code addresses are ruled out.

## 2. Candidates, ranked by size

| # | range | bytes | kind | evidence | tag | risk |
|---|---|---|---|---|---|---|
| 1 | 0x80000000–0x8001FFFF (shared RAM) | 131,072 | run-time RAM (loaded records here are [unverified] with the boot loader) | Yaesu states C6746, which has it. The firmware never forms, stores or loads an address there (§3). | exists: vendor doc; no refs: verified (static); powered/usable: **unverified** | medium: power state, MAR/cache and the resident loader are unknown |
| 2 | 0x11822000–0x11825C77 (stock DNF RAM) | 15,480 | run-time RAM | §7.4, `dnf_ram_scan.py`. Dead under every dnr-v2b set; only `dnr-v2b.toml` (borrow variant) uses it. **The NLMS image does not use it.** | verified (static) | low; the canary bench image already exists (`dnr-v2b-canary`) |
| 3 | 0x118172E0–0x1181A8EB (`.cinit`, after boot) | 13,836 | run-time RAM after `_auto_init` | `gap_scan.py 118172E0 1181A8EC`: no data value, no branch target, no `.cinit` destination; the only formed address is the base at 0x11816E14 in `c_int00`, passed to `_auto_init` 0x118163C0. No direct branch to `c_int00` exists in the image; reset goes to the loader at 0x11800020 (§7.1). | no refs: verified (static); "nothing re-runs `c_int00` without reloading": inferred | low–medium: contents must stay intact in the `.dat`; state there must be initialised by our code after boot |
| 4 | 0x1181A8F0–0x1181CF6F (blob 1, its own record) | 9,856 | **loaded space**, in an existing record | `gap_scan.py 1181A8F0 1181CF70`: nothing reaches it (exit 0). Byte entropy 7.99 bits/byte. Byte-identical in the FTDX10 at a different address (0x1182C358). | no refs: verified (static); purpose: unknown | medium: the boot loader or something outside the image may read it |
| 5 | dead stock `.text` (stock image), 41 spans ≥ 40 B (list below) | 11,960 span, **9,760 in whole packets** | loaded space | `reach.py` (stock): no direct reference, no data word, no code constant, or reached only from other dead code; second pass `dead_verify.py` (§9) | **verified (static) for the 41 spans ≥ 40 B (9,696 B whole packets)**; the 64 B of whole packets in spans under 40 B stay inferred | low per span; scattered (largest run 1,600 B) |
| 6 | 0x11806AEC–0x1180779F (DNF family; dead under stage B) | 3,252 span (2,976 whole packets more than stock) | loaded space | `reach.py --patched stageb` and `--patched nlms`; §7.4 | verified (static, §7.4) | low. The NLMS image already uses 1,760 B of it; 1,472 B are left (0x118071E0–0x1180779F) |
| 7 | 0x1181EB14–0x1181EB23 (DNF switch table) and DP+328..343 | 16 + 16 | `.const` and near `.bss` | formed only inside the DNF family (0x118072E0) | verified (static) | low, tiny |
| 8 | `.cinit` destinations not addressed by reached code | 620 | run-time RAM (initialised) | `reach.py --cinit`: 0x11831C30 (396 B), 0x11833030–0x118330CF (160 B), 0x118327A8 (24 B) and 12 near-DP variables (40 B). A base below each one is formed, so indexed use is not excluded. | inferred, weak | medium; low value |
| 9 | 0x11838000–0x1183FFFF (top of L2) | 32,768 | run-time RAM if L2 cache is off | already in §7.1/§7.3 | unverified | not new; listed for completeness |

**Excluded.**

- Blob 2 (0x11833528) is overwritten by the stack (§7.2).
- The `.const` area 0x1181CF70–0x1181EB23 is claimed throughout: every sub-table has a base
  formed by code.
- The perf-idle pads PAD1 0x11804CC4 and PAD2 0x1180FC24 are already used.

### 2.1 Dead stock `.text` (row 5), grouped (first pass [inferred]; second pass: unreachability [verified (static)], §9)

The spans below have no reference of any kind. The second pass (§9) verified that for every
span of 40 B or more; the **roles** in the last column stay [inferred]. Almost all start right after a return or a
restore-tail `callp`, which means they are **whole functions that are never called**: dead
functions the linker kept, not unreachable blocks inside live functions. Roles come from
register offsets and constants, never from vendor tools.

| group | spans (start, bytes) | total | identification |
|---|---|---|---|
| EDMA3 driver API, unused entry points | 0x11804CC4 132, 0x11804DA4 192, 0x11804F54 424, 0x118051D8 132, 0x118052A4 832, 0x11805610 1,616 | 3,328 | channel checks `< 32`; offsets 0x2228 (shadow region 1 EECR) and 0x228C (QEESR). That is the shape of a StarterWare-style `edma3` driver; the live neighbours 0x11804D48, 0x11804E64, 0x11805100 and 0x11805260 are the entries the firmware uses [inferred] |
| application copies and variants with no caller | 0x11805DE0 964 (+0x0DE band-pass init copy, apf_stock §4.1), 0x11806788 420 (APF designer copy, §13.3), 0x1180DE78 532 (**0x1180DF48 "transmit processing" (+0x0EC, exp10): no static caller**, a correction to §10.3), 0x1180C84C 480 (+0x082 manual-notch designer variant: `cosf`, `tanf`), 0x11804634 456 (EDMA ping/pong buffer clear, no prologue), 0x118078AC 412 (AGC parameter/designer variant: 0x11832084, 0x118330D0, `exp10f`), 0x11808220 232 + 0x118088F0 324 (use 0x11830F28 and the 0x1181EA0C tables), 0x118122A8 312 (`sqrtf`, double constants), 0x1180A6D8 300 (NOR-flash sector table 0x1181E938), 0x11802200 284 (IF set-up variant, +0x08E), 0x11806E44 216 (inside the DNF family, already dead in stock), 0x1180EEB4 208 (gate-setting copy, §12.3), 0x1180B1C0 204 (notch variant calling 0x1180AFC0), 0x1180C048 184 (+0x0C0), 0x1180D758 164 (DNR state-reset variant), 0x11806AEC 136 (DNF clear helper 0x11806B00 plus pad) | 5,828 | constants and parameter fields as listed; roles inferred |
| McASP driver API, unused entry points | 0x11809648 52, 0x118097B8 108, 0x11809984 56, 0x11809BC8 568 | 784 | offset 0xA4 (McASP XMASK). The live McASP functions 0x118095C8 and 0x1180990C are called with base 0x01D00000 [inferred] |
| RTS (run-time support) pieces | 0x11815058 52, 0x118150BC 40, 0x118151DC 100 (beside `exp10f` 0x1181508C and `expf` 0x11815240; constants ln 2, 16, log2 e), 0x11817014 76 (saves the caller-saved registers and calls through B31, the shape of TI's call stub), 0x11814420 72 (π/2) | 340 | shape only [inferred] |
| UART0 API | 0x1180F194 72 (UART0 0x01C42000), 0x1180F3C0 52 (buffer sender, §12.2) | 124 | |
| other small spans of 40–104 B | 0x118037B4, 0x1181118C, 0x118117DC, 0x11811FF0, 0x11815B7C, 0x11815DAC, 0x11815ECC | 388 | |
| spans under 40 B (pads and slivers) | 73 spans, 860 B of them zero words | 1,168 | |
| **total** | | **11,960** | 9,760 B in whole fetch packets |

Largest runs of whole packets (stock image): 0x11805620–0x11805C5F (1,600 B),
0x11805DE0–0x1180619F (960), 0x118052C0–0x118055DF (800), 0x11809BE0–0x11809DFF (544),
0x1180DE80–0x1180E07F (512), 0x1180C860–0x1180CA1F (448), 0x11804640–0x118047DF (416).
With stage B, the DNF family 0x11806B00–0x1180779F (3,232 B) becomes the largest run.

**Not counted: live code for features MAIN might never select** [unverified, risky]. One
example is the NOR-flash recorder path 0x1180A804–0x1180AE6C (about 1.6 KB, +0x09A). It is
live code reached from the chain. Whether the radio ever uses it is a MAIN question (WS3).
Reclaiming it would need proof that MAIN never sets its parameter. It is not proposed.

## 3. Which chip

**Vendor documentation:** Yaesu's FT-991A product page states that the DSP is a TI
**TMS320C6746**, rated 3000 MIPS / 2250 MFLOPS (yaesu.com, FT-991A product page, as reported
by the maintainer, 2026-12). This is documentation, not a firmware fact.

**Firmware evidence.**

| check | result | tag |
|---|---|---|
| L2 size | the image uses L2 up to 0x11835FBF, which needs a 256 KB L2. That rules out the C6742 (64 KB) but not C6745/6746/6747/6748 | verified |
| Shared RAM 0x80000000–0x8001FFFF | never used as an address. 0x80000000 is formed 25 times, and every use found is arithmetic (`or`, `cmpeq`, `cmpltu`: sign bit or unsigned limits, mostly in the soft-double routines 0x1180D1xx–0x1180D6xx). There are no data words 0x80xxxxxx in `.const` or `.cinit`. No MPU1 (0x01E14000) set-up. | verified (all MVKL/MVKH pairs and data words); each use read from its first one or two instructions |
| DDR2/mDDR | no DDR2 controller (0xB0000000) and no 0xC0xxxxxx address; 0xC048F5C3, 0xC0A00000 etc. are floats | verified |
| EMIFA | CS2 NOR flash at 0x60000000 (0x555/0xAAA commands); EMIFA control 0x68000004 is written once (0x11814F78) | verified |
| Cache and memory protection | no 0x0184xxxx (L1PCFG/L1DCFG/L2CFG/MAR) and no L2MPPA (0x0184A000) | verified |
| PSC modules the application enables (StarterWare-shaped `PSCModuleControl` 0x11815900: MDCTL at base + 0xA00 + 4n, next state 3) | PSC0 0 (EDMA3 CC0), 1 (TC0), 9 (UART0); PSC1 3 (GPIO), 7 (McASP0), 10 (SPI1), 17 (eHRPWM). **Not** PSC0 3 (EMIFA), although EMIFA is used, so boot code left it enabled. **Not** PSC1 6 (DDR2) and **not** PSC1 31 (shared RAM) | call sites verified; module numbering from TI's OMAP-L138/C6748 PSC tables |
| PLLs | only PLLC0 (0x01C11100, 0x01C1417C CFGCHIP0). PLLC1 (0x01E1A000, which exists on C6746/8) is never referenced | verified |
| Peripherals used | INTC 0x018000xx, EDMA3 CC0 shadow region 1, UART0, McASP0 and its AFIFO, GPIO, SPI1, eHRPWM1, Timer64P2 (0x01F0C000), a block at 0x01F0E000 (not identified), EMIFA. The identified ones are present on C6745/6746/6747/6748 | verified (addresses) |

**Verdict.** The firmware cannot tell C6745/C6747 from C6746/C6748: the peripheral set is
common to all four. Yaesu's documentation names the **C6746**, which has 128 KB of shared
RAM at 0x80000000 (TI data sheet). The application never uses shared RAM and never powers
it. Confidence:

- that the RAM exists: high (vendor doc, consistent with all evidence);
- that it is free of application use: high, verified (static);
- that it is powered and usable at run time: **unverified**. PSC1 LPSC 31's state after
  boot depends on its reset default and on the resident loader at 0x11800000, which is not
  in the `.dat`. A patch can enable it itself, by calling the stock `PSCModuleControl`
  0x11815900 with (0x01E27000, 31, 0, 3) from our start-up hook.

What else might touch it:

- the resident loader [unverified; not in the image]. It runs before `c_int00` and possibly
  during firmware updates, when the application is not running.
- No other master. The C6746 has no ARM. The application enables no uHPI (PSC1 4) and
  programs EDMA only between McASP0 and L2 (§7.4 item 7).

**Speed of shared RAM** [inferred from TI's C674x documentation; not measured]:

- It sits behind the system interconnect, outside the megamodule. An uncached access costs
  tens of CPU cycles, against a few for an L1D miss to L2.
- With MAR128 set cacheable, L1D (32 KB) would cache it. The application never writes MARs,
  so cacheability is whatever reset and the loader left.

Use it for bulk state touched a few times per block, or copy in with EDMA/IDMA. Do not use it
for inner-loop tables until the bench numbers below exist.

**Clock: 375 MHz vs 368.64 MHz.** 3000 MIPS = 8 × 375 MHz and 2250 MFLOPS = 6 × 375 MHz,
which are TI's figures for the 375 MHz speed grade. The firmware's PLL set-up (0x11813FB8,
called with PLLM = 39) gives CPU = OSCIN × 40 / 2 = OSCIN × 20 [verified]. The registers
alone cannot fix OSCIN. The firmware assumes OSCIN = 18.432 MHz, for three reasons:

- It hard-codes SYSCLK2 = 184,320,000 (0x0AFC8000, formed at 0x11814C14).
- It programs UART0 with divisor 300, which gives exactly 38,400 Bd only at
  SYSCLK2 = 184.32 MHz. At 375 MHz it would give 39,062 Bd, +1.7 %.
- 18.432 MHz is a standard UART crystal.

So the CPU runs at **368.64 MHz** [inferred, strong]. The 375 MHz figure is the part's
rated speed grade quoted by Yaesu, not the board clock [inferred].

Bench discriminator: eHRPWM1 runs at 72.28 kHz with an 18.432 MHz OSCIN, or 73.53 kHz with
18.75 MHz (§9.3). Alternatively, read the oscillator's marking.

**What the maintainer can check on the board** (procedure; no power needed for steps 1–2):

1. Read the DSP's top marking. TI orderable names are like `TMS320C6746EZWT3`, where
   C6746 is the device, ZWT/ZCE the package and the final digit the speed grade
   (3 = 375 MHz, 4 = 456 MHz). Photograph it for the record.
2. Read the marking of the crystal or oscillator next to the DSP (expected 18.432 MHz).
3. Optional, with power: put a scope on the eHRPWM1 output if it is reachable, to measure
   the frequency (72.28 vs 73.53 kHz).

## 4. Superseded stock code and data under our patch sets

| stock item | bytes | made dead by | in use by our images |
|---|---|---|---|
| DNF family code 0x11806B00–0x1180779F (clear helper, reset, on/off latch, canceller, init, DNF) | 3,232 (2,900 live in stock: the clear helper 0x11806B00–0x11806B73 and 0x11806E44–0x11806F1B were already dead) | all dnr-v2b sets (`dnr-v2b`, `-noborrow`, `-canary`, `-nlms`): the three DNF calls redirected | NLMS: 0x11806B00–0x118071DF (`lms_entry`, `nlms_ktable`, kernel). **Free: 0x118071E0–0x1180779F, 1,472 B** |
| DNF switch table 0x1181EB14–0x1181EB23 | 16 | same | none |
| DNF RAM 0x11822000–0x11825C77 | 15,480 | same | only `dnr-v2b.toml` (borrow). **NLMS, no-borrow and canary images leave it free** (the canary image fills it as a canary) |
| DNF DP variables DP+328..343 | 16 | same | none |
| stock DNR `dnr_process` 0x1180DA0C, `lms()` 0x1180D900 | — | **not superseded**: stage A, LMS and the NLMS fallback still call them (`reach.py --patched nlms`) | — |
| stock parameter initialiser 0x1180EF84 | — | not superseded (`params_v2b` calls it) | — |

`reach.py --patched stageb` and `--patched nlms` agree on these. Neither set makes anything
else in the stock image dead [inferred, tool].

## 5. Totals by confidence (new space beyond §7.3's free regions)

| confidence | items | bytes |
|---|---|---|
| verified (static) | blob 1 (loaded, 9,856), DNF RAM under every dnr-v2b set (15,480, already §7.3), `.cinit` after boot (13,836) | **39,172** (of which 9,856 loaded) |
| verified (static), second pass (§9) | dead stock `.text`, whole packets in the 41 spans ≥ 40 B | **9,696** loaded (9,440 in the NLMS image, whose kernel overlays 256 B of it) |
| inferred (reachability tool) | dead stock `.text` in spans under 40 B (64 B of whole packets); `.cinit` destinations not addressed (620) | **684** (64 loaded) |
| verified (static) under stage B / NLMS only | DNF family code: 2,976 whole packets beyond row 5. The NLMS image already uses 0x11806B00–0x118071DF (1,760 B, including 256 B of row 5) | **1,472** still free in the NLMS image (0x118071E0–0x1180779F) |
| unverified | shared RAM 131,072; top of L2 32,768 (already §7.3) | 163,840 |

## 6. Immediate win for the NLMS image (no new verification)

Region A's NOLOAD `.far.wnrbuf` (`wnr_buf`, 1,152 B at 0x11821B68) sits in the only
loadable free region. The NLMS image redirects all three DNF calls, so the stock DNF RAM is
free for it under §7.4's verified result. That is exactly what `dnr-v2b.toml` already relies
on.

Move `wnr_buf` (and, if wanted, `wnr` 6,224 B and `dnf` 1,232 B from region B) into
0x11822000–0x11825C77. Region A then gains **1,152 B** for code (24 → 1,176 B), and
region B gains up to 7,476 B.

This is a linker-script change in `dsp/target/dnr_v2b_nlms/` plus the [[reserve]] entries.
It needs no bench step beyond the existing `dnr-v2b-canary` session.

## 7. Second pass (candidates of about 1 KB or more)

Worth a full verification: **shared RAM** (128 KB), **`.cinit` after boot** (13.8 KB),
**blob 1** (9.9 KB, loaded), and the dead `.text` groups **EDMA3 API** (3.3 KB; runs of
1,600/800 B) and **application copies** (5.8 KB; runs of 960/512/448 B). The DNF RAM and DNF
code are already verified (static); their bench step is the canary session.

**Done for the dead `.text` (2026-12-06, §9):** steps 1 and 2 below, done statically for
all 41 spans of 40 B or more (the switch dispatchers and the RTS pointer calls were checked
from the bytes rather than run in the emulator). Steps 3 and 4 were not done. Shared RAM,
`.cinit` and blob 1 are still open.

### 7.1 Static and emulator steps

1. **Indexed reach.** For each candidate, list every formed base within 16 KB below it and
   read its indexed uses. `gap_scan.py` step 6 does this for one range. This closes the
   "base plus offset" gap for the RAM candidates and for blob 1.
2. **Indirect targets per mode.** `tests/c674x_emu.py` models leaf routines, not the whole
   system (no peripherals or interrupts), so a whole-image trace across modes is not
   possible today. What it can do:
   - run the four switch dispatchers 0x1180384A (IF set-up, +0x06E), 0x118072F4 (DNF),
     0x1180AD2C and 0x1180ADE8 (flash) for every value of their selector, and confirm that
     the targets are exactly the table entries and that none lies in a dead span;
   - run the five RTS start-up pointer calls with the `.cinit` contents, to confirm they
     reach only 0x11817220.
3. **Cross-image check.** Run `reach.py` logic on the FTDX10 IFDSP, which shares the code
   base. A function dead in both radios is less likely to be a computed-call target.
4. **Second disassembler pass.** Recompute the unreached set with `--patched` for every set
   in `patches/`, and pin the result. A drift test like `dnr_hook_check.py` keeps the list
   honest when patch sets change.

### 7.2 Bench procedure for the maintainer (trap fill and canaries)

The maintainer performs these on the bench; no agent flashes or sends CAT.

**Build.** The coordinator builds **test images only**, never for release. Each image is
the current bench image (e.g. `dnr-v2b-nlms`) plus one of the following:

- **Code regions (dead `.text`, blob 1 as code).** Fill every whole fetch packet of the
  candidate spans with a trap pattern: alternating `b .S2 trap` / `nop 5` words, so any
  entry at any word reaches `trap` within two instructions. `trap` (one packet inside the
  filled area) sets the timing pin with a store of bit 17 to 0x01E26018 (GPIO SET_DATA01,
  the pin 0x11804A84 already toggles), disables interrupts and spins. Audio stops and the
  pin stays high, which is unambiguous on a scope or by ear. Partial packets at span edges
  are left untouched.
- **RAM regions (`.cinit` after boot, DNF RAM, shared RAM, blob 1 as RAM).** The start-up
  hook (after `c_int00` and `_auto_init`, from 0x11814FE8) fills the region with an
  address-derived pattern (word = address XOR 0xA5A5A5A5). The DNR hook checks 64 words per
  block in rotation: all 13.8 KB of `.cinit` every 54 blocks (216 ms), all 128 KB of shared
  RAM every 512 blocks (about 2 s). On the first mismatch it latches the timing pin high
  and mutes the output block.
- **Shared RAM, first.** Write and read one word at 0x80000000 with PSC untouched. If the
  read differs or the DSP stalls (audio stops), repeat with the start-up hook calling
  `PSCModuleControl(0x01E27000, 31, 0, 3)` first. Then a timing test: the hook raises the
  pin while it reads 4 KB from L2, lowers it, raises it while it reads 4 KB from 0x80000000,
  and lowers it. A scope gives the two pulse widths (the latency ratio).

**Exercise** (each image, about 30 min in total, pin on a scope or logic analyser):

1. Power-cycle three times; confirm normal start-up (no MAIN "DSP" error, audio present).
2. Receive in every mode: LSB, USB, CW, CW-R, AM, FM, C4FM, DATA-L/U, RTTY-L/U, DATA-FM. On
   each, switch DNR off/levels, DNF on/off, notch on and moved, contour, APF and the
   band-pass, IF width/shift, AGC fast/mid/slow/auto/off, NB.
3. Change band across HF, 50, 144 and 430 MHz, and use the quick memory/VFO recall.
4. Transmit into a dummy load in SSB, CW (with keyer), AM, FM (with a CTCSS tone), DATA and
   RTTY. Use the monitor, the TX equaliser/processor and the SSB TX BPF choices.
5. FM: tone squelch (CTCSS decode) on and off. CW: auto zero-in.
6. Use the voice memory/recorder in record and play, if the radio offers it. This
   exercises the NOR-flash path.
7. Exercise whatever sets parameter id 0x70 bits 12–15. The meaning is unknown; that is the
   INT5 DNF re-init path of §7.4. Cover TX/RX transitions in every mode.

**Pass** means the pin never latches and audio never mutes. Any latch identifies the
region (one region per test image) and makes that candidate **not free**.

### 7.3 Shared RAM (0x80000000, 128 KB): placement, cache and cost

**1. Placement rule.**

- **Hot data stays in L2.** That is anything touched per sample or per tap: LMS/NLMS
  weights and history, delay lines, active filter state and coefficients (the band-pass FIRs
  and TX BPF cascades below), and all inner-loop code.
- **Cold data is a candidate for shared RAM:**
  - tables read only when a setting changes;
  - set-up and parameter code;
  - large future buffers (Wiener FFT frames, an AF-FFT). Where those need speed, use EDMA
    ping-pong into an L2 working buffer, not direct loads.

**2. Cache configuration as the image leaves it.**

| finding | tag |
|---|---|
| The image never forms an address in 0x01840000–0x0184FFFF. That covers L2CFG 0x01840000, L1PCFG 0x01840020, L1DCFG 0x01840040, MAR0–MAR255 at 0x01848000 + 4n (MAR128 = 0x01848200 covers 0x80000000–0x80FFFFFF), and L2MPPA 0x0184A000. No `.const` or `.cinit` word holds such an address. No high half 0x0184 is formed at all, so no base for an indexed MAR write exists. | verified (all MVKL/MVKH pairs, every aligned data word) |
| So the application leaves L1D, L2 and MAR128 as reset and the resident loader left them. The loader (0x11800000–0x11801FFF) is not in the `.dat` and has not been seen. | verified (application); loader unverified |
| The MAR reset value is 0 (not cacheable), per TI's C674x megamodule documentation. So, unless the loader changed it, **0x80000000 is not cacheable as configured**, and every access goes over the system interconnect. | inferred (documentation); loader unverified |
| No firmware reference to 0x8000xxxx as an address: 0x80000000 is formed 25 times, only as an arithmetic constant (§3). | verified (static) |

A patch that wants cached shared RAM sets MAR128 bit 0 (PC) itself, then writes back and
invalidates L1D around any EDMA use. That is a design note, not a verified recipe.

**3. Bench timing procedure** (for the maintainer; written, not executed).

Build a test image (coordinator; not for release) whose start-up hook does the following,
once after `c_int00` and before GIE:

1. Enable PSC1 LPSC 31 with the stock `PSCModuleControl` 0x11815900:
   (0x01E27000, 31, 0, 3).
2. Fill 128 taps of coefficients and 128 samples in L2 (region B), and the same in shared
   RAM at 0x80000000.
3. Repeat 1,000 times:
   - set GPIO bit 17 (store to 0x01E26018);
   - run a fixed 128-tap single-precision MAC loop (the same code each time) on the L2 copy;
   - clear the bit (store to 0x01E2601C);
   - wait about 20 µs;
   - set the bit, run the same loop on the shared-RAM copy, clear the bit;
   - wait about 50 µs.
4. Then continue the normal boot.

Second variant: the same image with MAR128 bit 0 set before the loop (cached shared RAM).

Maintainer's steps:

1. Probe GPIO bank 1 bit 17 (the per-block timing pin of §10.1) with a scope.
2. Power on and capture the burst at start-up, before audio starts.
3. Record both pulse widths. Expect a few µs for L2 (128 taps at 368.64 MHz). The ratio
   is the cost of shared RAM.
4. Repeat with the cached variant.
5. If the radio does not start, or the second pulse never ends, shared RAM is not usable as
   configured. Report which variant failed.

**4. Estimate: cold stock tables that could leave L2.**

Code sites are MVKL/MVKH pairs that form an address in the table. Pointer words are
`.const` or `.cinit` words that hold one. All roles below are [inferred].

| table | bytes | where it lives | use | code sites | pointer words | cold? |
|---|---|---|---|---|---|---|
| FFT twiddles N=1024 0x1181CF70 | 4,096 | loaded `.const` | CTCSS decode FFT (FM only) | 1 (0x1180FCB8) | 0 | cold-ish: per butterfly while the FFT runs, the FFT itself is occasional |
| FFT twiddles N=512 0x1181DF70 | 2,048 | loaded `.const` | CW zero-in FFT, once per 128 ms (§11.3) | 1 (0x1180E778) | 0 | cold-ish |
| CTCSS tone table and bin range 0x1181E770 | 312 | loaded `.const` | read at tone set-up | 2 | 0 | cold |
| dB table 0x118327D0 | 328 | `.cinit` RAM | contour design and 0x11810F60 (on change) | 5 | 1 | cold |
| IF ladders 0x1182CFE0 | 832 | `.cinit` RAM | IF filter design (on width/shift change) | 10 | 10 | cold |
| IF IIR coefficient sets 0x1182D320 | 2,160 | `.cinit` RAM | IF filter design (copied or selected on change) | 24 | 42 | cold (whether it is read per sample is unverified) |
| band-pass FIR tables 0x1182B110 | 5,012 | `.cinit` RAM | +0x0DE FIRs, per tap | 14 | 7 | **hot: keep** |
| TX BPF cascades 0x11831600 | 1,120 | `.cinit` RAM | TX biquads, per sample | 6 | 30 | **hot: keep** |

- **Cheap moves** (at most 2 code sites each, no pointer words): the twiddles and the
  CTCSS table, **6,456 B of loaded `.const`**, 4 patch sites.
  - They are loaded data, so freeing their L2 bytes needs one of two routes. The first is a
    loader record at 0x80000000 [unverified]. The second is regenerating them at boot: the
    twiddles are cos/sin values, and the stock `cosf` 0x118136C0 exists.
  - A boot-time copy from L2 would not free anything, because the source stays in L2.
  - The freed bytes are **loaded space**, which is the scarcest kind.
- **Expensive moves:** the IF tables are 2,992 B of run-time RAM, but need 34 code sites
  and 52 pointer words, plus the dB table (328 B, 6 sites). Not recommended for a first
  move.
- **Total cold:** about **9.8 KB** (6.5 KB loaded plus 3.3 KB RAM). The **6.5 KB** loaded
  part is worth pursuing.

Large future buffers matter more than stock tables. The NLMS image's `wnr` (6,224 B) and
`wnr_buf` (1,152 B) are touched once per frame and are natural shared-RAM or EDMA ping-pong
candidates once the timing above is known. Until then, §6's move into the stock DNF RAM is
the zero-risk option.

## 8. Reproduce

From `analysis/dsp/`, with the official `AH067_V0112.dat` (found by SHA-256 through
`src/ft991a/known_files.py`) and the tic6x objdump:

```
python3 -I scripts/reach.py AH067_V0112.dat <objdump> --min 40 --detail --cinit
python3 -I scripts/reach.py AH067_V0112.dat <objdump> --patched stageb --min 40
python3 -I scripts/reach.py AH067_V0112.dat <objdump> --patched nlms --min 40
python3 -I scripts/gap_scan.py AH067_V0112.dat <objdump> 118172E0 1181A8EC   # .cinit
python3 -I scripts/gap_scan.py AH067_V0112.dat <objdump> 1181A8F0 1181CF70   # blob 1
python3 -I scripts/dead_verify.py AH067_V0112.dat <objdump>   # second pass, §9
```

Results of this pass:

- Stock image: 67,920 B reached; 9,760 B in whole packets unreached (11,960 B span).
- Stage B and NLMS: 12,736 B in whole packets unreached.
- `.cinit` scan: one reference, in `c_int00`.
- Blob 1: nothing reaches it.

## 9. Second pass: verified loaded space in dead stock `.text` (2026-12-06)

This pass checks what §1 says `reach.py` does not model, for every span of §2.1 of 40 B or
more. The tool is `scripts/dead_verify.py`. It imports `reach.py`, reads the `.dat` as data
and runs the GNU tic6x objdump (binutils 2.43.1). Nothing from the firmware was executed.
The `.dat` is the official V01.12 image, identified by SHA-256 (`known_files.py`). The
first pass reproduces exactly: 67,920 B reached, 9,760 B unreached in whole packets.

### 9.1 Checks and results

| check | what it does | result | tag |
|---|---|---|---|
| A. code-range values formed by code | Every MVKH/MVKLH whose high half is a code page (0x1180, 0x1181 or the alias 0x0080, 0x0081), paired with its low half at any distance. Then every use of the register until it is overwritten | **22 pairs, no MVKH without a low half.** The uses: 16 vector branches; 4 RTS start-up branches (0x11816E08, 0x11816E24, 0x11816E34, 0x11816FF6); two loads from the RTS constant tables 0x118171A0 and 0x118171D8 inside `.text`; and one ISTP write (0x11815C70, ISTP = 0x11802000). **No formed code address is offset, stored or copied.** | verified |
| A. `addkpc` | every `addkpc` in the listing | 29, all write `b3` | verified |
| A. data words | aligned words in every non-code record whose value lies in `.text` | only `reach.py`'s 20 roots (4 switch tables, 2 `.cinit` words); **0 others** | verified |
| B. returns through `b3` | For each `b b3` in reached code, the nearest earlier writer of `b3` inside its function | 202 returns. 134 have no writer since the function entry (`b3` comes from the caller). 31 load it from the stack (`b15`). 35 copy it back from a register that holds a `b3` copy. 2 are at 0x11816620/0x11816638, inside a function entered by a tail branch from 0x11814A80, so `b3` comes from that caller. **None takes an arithmetic result.** | verified (listing; the 2 by reading) |
| B. control registers | `mvc` reads of IRP/NRP/PCE1, and writes of IRP/NRP/ISTP | one: the ISTP write above. IRP is never written, so all 6 `b irp` return to interrupted code | verified |
| C. register branches | §9.2 | 76 distinct, all classified | verified |
| D(i). data → span | every 32-bit value at **every byte offset** of every non-code record (`.const`, `.cinit`, switch tables, EDMA templates, both blobs), as the global and the alias address | **0** for all 41 spans | verified |
| D(ii). formed → span | every MVKL/MVKH pair, at any distance | **0** for all 41 spans | verified |
| D(iii). branch → span | every direct `b`/`bnop`/`callp`/`bdec`/`bpos`/`addkpc` target inside a span, from outside it | **0** for all 41 spans (the only references come from inside the span) | verified |
| D(iv). fall-in | Separate from `reach.py`'s walk. Going back from each span, find an unconditional transfer whose 5 delay slots end before the span. A lone `nop n` counts n cycles, `bnop t,n` n, and a `callp` to the restore tail all 5. Then check that no branch target, `addkpc`, data root or formed start lies between that transfer and the span | **every span** ends a flow: a restore-tail `callp` (12), a `b3` or `b3`-copy return (23), a direct unconditional branch (4), the last vector's branch (before 0x11802200) or the formed RTS branch at 0x11816FF6 (before 0x11817014) | verified |
| E. resident loader | branches, formed addresses and data words into 0x11800000–0x11801FFF | Only the reset vector forms one (0x11802008 → 0x11800020). Nothing else in the image transfers to the loader. | verified |

Patch sets and our code (checked against `patches/*/*.toml` with `ft991a.patchset`, and
every 0x118xxxxx constant in `dsp/`):

- `perf-idle` writes 0x11804CC0–0x11804CDF (PAD1). That is the zero pad at the start of the
  EDMA3 span 0x11804CC4, a partial packet that is outside the whole-packet count.
- `dnr-v2b-nlms` overlays 0x11806B00–0x118071DF. That covers the whole packets of the spans
  0x11806AEC (96 B) and 0x11806E44 (160 B).
- No patch set and none of our code calls into any span.

### 9.2 The 76 register branches

| class | count | why the target set is closed |
|---|---|---|
| formed by MVKL/MVKH | 21 | 16 vectors, 4 RTS start-up branches, and 0x118164D0 `[!b0] b b4`. At 0x118164D0, b4 = 0xFFFFFFFF and b0 = (b4 == −1) \| …, so b0 ≠ 0 and the branch is never taken. Every formed value is branched to unmodified (check A) |
| copy of `b3` | 38 | the copy register's nearest writer is the `mv`/`or 0` from `b3` (back-scan). Example: 0x11808A88 `or 0,b3,b8` sits in the delay slots of 0x11808A7A `ldw …,b3`, so b8 is the return address |
| `b irp` | 6 | IRP is written only by the hardware (check B) |
| switch table load | 4 | 0x1180384A: 10 entries at 0x1181EAC4, `cmpltu 9`. 0x118072F4: 4 at 0x1181EB14, `cmpltu 3`. 0x1180AD2C: 5 at 0x1181EAEC, `cmpltu 4`. 0x1180ADE8: 5 at 0x1181EB00, `cmpltu 4`. Each index comes from `ldhu` (zero-extended) and the bound test is unsigned, so the index cannot leave the table. All 24 entries are live instruction starts, and none lies in a span |
| RTS pointer load | 5 | 0x118164F8 and 0x11816554 branch to *0x11833510 and *0x11833514. Their `.cinit` values are 0x11817220, the `_nop` stub (`_lock`/`_unlock`, inferred role). 0x11816518 and 0x11816538 take *0x11833500 and *0x118334FC, whose `.cinit` values are 0; the branch is predicated on the loaded value, so it is not taken. 0x11816478 is in the `.pinit` loop, which never runs (next row). The only code that forms these four addresses is this function, which only loads them |
| **left open by the first pass** | 2 | **0x11816464 `bnop b0`** is in the `_auto_init` `.pinit` loop. The table address is the constant 0xFFFFFFFF (0x1181643C/40), and `cmpeq -1,a3,a0` makes a0 = 1, so `[a0] bnop 0x11816484` always skips the loop. **0x11817264 `b a3`** is the return of the register-save helper 0x11817260. All 52 calls to it are `callp …,a3`, so a3 is the return address. (The other 51 `callp …,a3` go to the restore tail 0x11817240, which returns through `b3` from the stack.) |

**Computed code addresses are therefore ruled out [verified, static].** In reached code,
control leaves a straight line only through one of these:

- a direct transfer, which `reach.py` follows;
- a register branch of a class above;
- a return through `b3`, `a3` (check B) or IRP.

In each case the target is one of:

- a formed constant, used unmodified;
- a return address written by a `callp` or an `addkpc`, whose continuation `reach.py`
  follows;
- an entry of a bounded table whose entries are all known;
- a `.cinit` pointer to 0x11817220;
- the interrupted instruction.

None of these can be a base plus an offset. The MAIN parameter link (NOTES §12) moves data
only: field stores and a state machine, with no function table.

### 9.3 Results by group

| group (§2.1) | spans ≥ 40 B | span bytes | whole packets | tag |
|---|---|---|---|---|
| EDMA3 driver API | 6 | 3,328 | **3,136** | verified (static) |
| application copies with no caller | 17 | 5,828 | **5,376** (5,120 in the NLMS image) | verified (static) |
| McASP driver API | 4 | 784 | **640** | verified (static) |
| RTS pieces | 5 | 340 | **288** | verified (static) |
| UART0 API | 2 | 124 | **64** | verified (static) |
| other 40–104 B | 7 | 388 | **192** | verified (static) |
| **total, spans ≥ 40 B** | **41** | **10,792** | **9,696** (9,440 in the NLMS image) | verified (static) |
| spans under 40 B (pads, slivers) | 73 | 1,168 | 64 | inferred (not checked one by one) |

The roles in §2.1 (EDMA3, McASP, "copy of", and so on) are still [inferred]. Only
unreachability is verified.

**Loaded space the NLMS image can reuse without growing any record:**

- 9,440 B in these spans;
- 1,472 B of the DNF family left after the NLMS kernel (§4);
- **10,912 B in total.**

### 9.4 Contiguous whole-packet runs (stock image; 32-byte aligned at both ends)

| run | bytes | group | in the NLMS image |
|---|---|---|---|
| 0x11805620–0x11805C5F | **1,600** | EDMA3 | free |
| 0x11805DE0–0x1180619F | 960 | band-pass init copy | free |
| 0x118052C0–0x118055DF | 800 | EDMA3 | free |
| 0x11809BE0–0x11809DFF | 544 | McASP | free |
| 0x1180DE80–0x1180E07F | 512 | "transmit processing" copy (0x1180DF48) | free |
| 0x1180C860–0x1180CA1F | 448 | manual-notch designer variant | free |
| 0x11804640–0x118047DF | 416 | EDMA ping/pong clear | free |
| 0x11804F60–0x118050DF | 384 | EDMA3 | free |
| 0x118067A0–0x1180691F | 384 | APF designer copy | free |
| 0x118078C0–0x11807A3F | 384 | AGC designer variant | free |
| 0x11808900–0x11808A1F | 288 | 0x11830F28 / 0x1181EA0C user | free |
| 0x1180A6E0–0x1180A7FF | 288 | NOR sector-table user | free |
| 0x118122C0–0x118123DF | 288 | `sqrtf`/double user | free |
| 0x11802200–0x118022FF | 256 | IF set-up variant | free |
| 23 runs of 32–224 B | 2,144 | all groups | 1,888 (the 96 B and 160 B DNF-family runs are under NLMS) |
| **total** | **9,696** | | **9,440** |

For comparison, the DNF family left after NLMS is 0x118071E0–0x1180779F (1,472 B, §4). The
runs are separated by live code: 0x118055E0–0x1180561F (64 B) between the two large
EDMA3 runs, and 0x11805C60–0x11805DDF (384 B) between the EDMA3 run and the band-pass copy.
No two runs join. A `callp` reaches ±4 MB, so splitting code across runs costs one call
per crossing and no reach.

### 9.5 Limits (be candid)

- **The resident loader** (0x11800000–0x11801FFF) is not in the `.dat`. The application
  transfers to it only through the reset vector (check E). The loader hands over through
  the container entry `c_int00`, and the application owns ISTP, so the loader cannot run
  again while the application runs. Whether it calls into the application before
  `c_int00` is [inferred: no] and not checkable statically. The same limit applies to the
  DNF family (§4) and to every placement so far.
- **Data-flow is approximated in listing order.** Checks B and C scan back to the nearest
  writer in address order. Every case that did not match a standard pattern was read by
  hand: the 2 tail-branch returns, the delay-slot `or` at 0x11808A88, 0x118164D0, and the
  2 open branches.
- **Saved return addresses** on the stack are assumed to be stored and reloaded unchanged,
  as the TI ABI does. No code stores a formed code address anywhere (check A); only `b3`
  copies reach the stack.
- **Not done:** the cross-image check on the FTDX10 IFDSP (§7.1 step 3), the per-patch-set
  pinned list (step 4), and the 64 B of whole packets in spans under 40 B.
- **Bench confirmation** (§7.2 trap fill) is still recommended before a release image puts
  code in a run. It is cheap for the runs actually used: fill those runs only.

### 9.6 Use for the CW decoder

`cw_dsp_facts.md` §3.1 gives the placement option. In short:

- the code goes in the DNF leftover (1,472 B) plus the 1,600 B EDMA3 run, with the 800 B
  EDMA3 run as overflow;
- the constants go in the region-A margin;
- the state goes in the stock DNF RAM.
