# DNR v2b (WS6 stage B): NOT FOR RELEASE

Three patch sets put our compiled C behind five stock calls on DSP V01.12. They share one
C file, `dsp/target/dnr_v2b/dnr_v2b.c`, and differ only in where the run-time state lives
("Memory"):

| Set | Image | State | Use |
|---|---|---|---|
| `dnr-v2b-noborrow.toml` | `dsp/target/dnr_v2b_noborrow` | WS2's two cleared regions only | **recommended for the bench** |
| `dnr-v2b.toml` | `dsp/target/dnr_v2b` | Wiener core state in the stock DNF's RAM | kept, built and pinned (WS2 #60: safe to borrow) |
| `dnr-v2b-canary.toml` | `dsp/target/dnr_v2b_canary` | as no-borrow, plus a canary over the stock DNF's RAM | bench only, session 2 (`docs/bench/dnr-v2b.md`) |
| `dnr-v2b-nlms.toml` | `dsp/target/dnr_v2b_nlms` | as no-borrow; the NLMS scratch overlays `wnr` | WS11 D11.3: stage B plus the NLMS DNR ("NLMS" below), bench round C (#193) |

| Call | Stock target | New target | What runs |
|---|---|---|---|
| DNR call site 0x11809294 | `dnr_process` 0x1180DA0C | `dnr_v2b` | Wiener NR (WS5) for voice. For CW and data, the stock leaky-LMS DNR with v2a's −10/+10 dB scaling ("stage A"), unless the user overrides it. |
| DNF call site 0x1180928C | stock DNF 0x118072C0 | `dnf_v2b` | The stock chain's ±0.9 clip (strict, in every mode, as stock), then WS5's DNF with its speed setting. A DNF reset raised by INT5 is done here, before the block. |
| INT5 path 0x11804118 | stock DNF init 0x11807240 | `dnf_v2b_int5` | Interrupt context: one store that raises a flag, nothing else. |
| Start-up 0x11814FC0 | parameter initialiser 0x1180EF84 | `params_v2b` | The stock initialiser, then the gates of IDs 0x7A–0x7D, before GIE. |
| Start-up 0x11814FE8 | stock DNF init 0x11807240 | `dnf_v2b_reset` | Sets up our state (and, in the canary image, fills the canary). |

With all three calls into the stock DNF redirected, the stock DNF never runs, and WS2 found
nothing else in the stock image that touches its RAM (`analysis/dsp/NOTES.md` §7.4,
verified static).

**Recommendation: `dnr-v2b-noborrow` as the default bench image.** It needs nothing from
the stock image's RAM, so WS2's residual risk (an address formed in a way the static scan
did not model, NOTES §7.4) cannot touch our state. It has 1,048 B spare in region A and 792 B
in region B. The borrow layout has more room (9,256 B spare in the stock DNF's RAM, 7,016 B
in B), which only matters if the kernels grow past those margins. Run the canary image in
session 2 either way: it is what would let the borrow layout be used later.

It is **not for release**. Before it may be considered:

1. `dsp-noop-hook` must pass its bench procedure (`docs/bench/dsp-noop-hook.md`). Until
   then, nothing shows that GCC-compiled code returns correctly through the call site on
   a real radio.
2. The image must pass `docs/bench/dnr-v2b.md`.
3. WS7's MAIN must send the mode class, the response and the DNF speed (#84; the IDs and
   menus 160–162 are agreed, 162 approved by the maintainer).

Until WS7's change is in, MAIN never sends IDs 0x7A–0x7D, and every value reads as "not
sent". So **each set behaves like v2a**: stage-A LMS on every mode, plus our DNF. The Wiener
path needs WS7's change before it can be benched.

The sets conflict with each other, with `dnr-v2a.toml` and with `dsp-noop-hook.toml`, which
use the same call site. Each combines with `dnr-v2a-params.toml` (table rows only), which
tunes the stage-A path.

## Behaviour

MAIN's values come from the parameter array, at `0x1183200C + 2·id` (verified,
`analysis/main/dsp_link.md` §2; NOTES §12.1, WS2 #103). The value 0 always means the
default.

| ID | Meaning | Read by |
|---|---|---|
| 0x45 (stock) | DNR level: 0 = off, 1–15 | `dnr_v2b`. Wiener treats 0 as a bypass with no delay. Stage A calls the stock DNR unscaled, as v2a does. |
| 0x46 (stock) | DNF on/off (non-zero = on) | `dnf_v2b` |
| 0x7A (agreed, #84) | mode class: 0 = not sent, 1 = voice, 2 = CW, 3 = data | `dnr_v2b`: AUTO uses Wiener only for 1 |
| 0x7B (agreed, #84; menu 162 DNR ALGORITHM) | algorithm: 0 = AUTO, 1 = WIENER, 2 = LMS | `dnr_v2b`; an unknown value counts as AUTO |
| 0x7C (agreed, #84; menu 160 DNR RESPONSE) | response: 0 = NORMAL (512 points, 41 ms), 1 = FAST (256 points, 20 ms) | `dnr_v2b`, through `wnr_set_mode` (the kernel applies it between frames) |
| 0x7D (agreed, #84; menu 161 DNF SPEED) | DNF speed: 0 = NORMAL, 1 = SLOW, 2 = FAST | `dnf_v2b` |

When the path changes from LMS to Wiener, the Wiener kernel is re-initialised. Expect an
output gap of one Wiener latency (41 ms NORMAL, 20 ms FAST).

**The INT5 reset.** The stock INT5 path re-runs the DNF init on every INT5 block (3 kHz)
while bits 12–15 of ID 0x70 are set (NOTES §7.4; the meaning of ID 0x70 is unknown). It runs
in interrupt context and can pre-empt our DNF or Wiener block mid-way, so `dnf_v2b_int5`
only stores 1 to `dnf_reset_pending`. `dnf_v2b` tests and clears it at the start of its next
block and then re-initialises the DNF, so the stock behaviour (DNF reset while that state
holds) is kept without touching state in use. A store that lands between the test and the
clear is covered by the reset that follows it. `dsp/target/build.sh` checks that every
function listed in `<image>/isr` (here `dnf_v2b_int5`) has no call, no branch other than
the return and no stack access; it is six instructions (`b b3`, two `mvk`/`mvkh`, `stw`,
`nop`) and uses only A3 and A4, registers the stock caller already treats as clobbered by
the stock init it replaces [inferred from the stock call].

**The gates.** The stock initialiser 0x1180EF84 clears the whole gate table and opens its
own 53 IDs; 0x7A–0x7D stay closed, so a stock DSP drops writes to them (NOTES §12.3, §12.5,
WS2 #103, verified). `params_v2b` calls it and then writes 1 to `0x1183210C + 2·id` for
0x7A–0x7D, before GIE and the main loop, so no write from MAIN is dropped, even one sent
before the first audio block. With the gates open, queries 0xFA–0xFD also read back the
stored values, which MAIN can use to detect a patched DSP.

## Call sites [verified]

Five 32-bit `callp .S2` instructions are retargeted (GNU tic6x objdump, binutils 2.43.1, on
`AH067_V0112.dat`; each word was also decoded in place, in its real fetch packet):

- **The word.** The new word is `0x10000012 | p | ((target − fetch packet) >> 2) << 7`,
  where p is the instruction's own parallel bit, which is kept.
- **The formula.** It reproduces all five stock words. Each new word decodes, in place in
  its fetch packet (0x11804118's is a compact packet with its header at 0x1180411C), to the
  intended target.
- **The arguments.** The parallel `addaw .D1X b15,770,a4` (A4 = the block buffer) at
  0x11809290 and 0x11809298 is untouched. The other three calls take no argument: the two
  DNF-init calls as stock (the init sets A4 itself), and 0x11814FC0 sits in `main`'s list of
  argument-less initialiser calls (0x11814FA8–0x11814FF8), with the next instruction
  another `callp`, so no return value is used.

| Address | Stock word (file order) | Stock disassembly | New word: no-borrow and borrow | New word: canary |
|---|---|---|---|---|
| 0x11809294 | `93f10810` | `callp .S2 0x1180da0c,b3` | `13302b10` → `dnr_v2b` 0x1181ec00 | `13302b10` → 0x1181ec00 |
| 0x1180928C | `1308fc1f` | `callp .S2 0x118072c0,b3` | `13802b10` → `dnf_v2b` 0x1181ee80 | `13b02b10` → 0x1181f000 |
| 0x11804118 | `12280610` | `callp .S2 0x11807240,b3` | `12ee3510` → `dnf_v2b_int5` 0x1181f070 | `92313610` → 0x1181f28c |
| 0x11814FC0 | `92f8f31f` | `callp .S2 0x1180ef84,b3` | `12191410` → `params_v2b` 0x1181f088 | `925c1410` → 0x1181f2a4 |
| 0x11814FE8 | `124ce41f` | `callp .S2 0x11807240,b3` | `12071410` → `dnf_v2b_reset` 0x1181f018 | `92401410` → 0x1181f1e4 |

The three calls into the stock DNF family (0x11806B00–0x1180779F) are the only ones from
code outside it, and no data word or MVKL/MVKH pair outside it holds a family code address
(NOTES §7.4, items 4 and 5, verified). 0x11814FC0 is the only call to 0x1180EF84 (NOTES §12.3,
verified). `tests/golden/test_dnr_v2b.py` checks, for each set, that every stock word
decodes to its stock target and every new word to the symbol the pinned layout names.

## Machine code [verified: `dsp/target/build.sh`, GNU binutils 2.43.1 objdump]

Each set's section at 0x1181EC00 is the loaded output of `dsp/target/build.sh <image>`:

- **Pins.** Code then constants, SHA-256 pinned in `dsp/target/<image>/<image>.sha256`,
  layout and symbol map in `<image>.layout`. No-borrow and borrow: 11,108 bytes each (the
  same code; only the state addresses differ). Canary: 11,652 bytes. NLMS: 11,684 bytes.
- **Sources.** `dsp/target/dnr_v2b/dnr_v2b.c` (ours; the canary image adds
  `-DDNR_V2B_CANARY` through `dnr_v2b_canary/cflags`), WS5's
  `dsp/kernels/src/{wnr,wnr_fft,wnr_tables,dnf}.c` (with the #95 state split),
  `dsp/target/rt/` (ours) and libgcc's `__c6xabi_divu` and `__c6xabi_divremu`.
- **What `build.sh` proves.** The bytes are reproducible. The raw-byte disassembly equals
  the ELF's. No instruction names B14, the stock data-page pointer. `dnf_v2b_int5` is a
  stack-free leaf (`<image>/isr`).
- **The entry.** `dnr_v2b` is the first byte.

| Symbol | No-borrow | Borrow | Canary |
|---|---|---|---|
| `dnr_v2b` | 0x1181EC00 | 0x1181EC00 | 0x1181EC00 |
| `dnf_v2b` | 0x1181EE80 | 0x1181EE80 | 0x1181F000 |
| `dnf_v2b_reset` | 0x1181F018 | 0x1181F018 | 0x1181F1E4 |
| `dnf_v2b_int5` | 0x1181F070 | 0x1181F070 | 0x1181F28C |
| `params_v2b` | 0x1181F088 | 0x1181F088 | 0x1181F2A4 |
| `ready` (loaded, initialised to 0) | 0x11821928 | 0x11821928 | 0x11821B48 |

The padding section at 0x1181EB24–0x1181EBFF is 220 zero bytes, never executed. It is
there because a record can only grow at its end.

## Stock DNF RAM: safe to borrow [verified, static; WS2 #60, NOTES §7.4]

The stock DNF's RAM, 0x11822000–0x11825C77 (15,480 B), holds its two canceller structs,
64 B of state and an 8 KB ring. WS2's verdict (NOTES §7.4, `analysis/dsp/scripts/dnf_ram_scan.py`):
**safe to borrow once all three calls into the stock DNF are redirected**, which every set
here does. Only the DNF family forms addresses in it; nothing reaches it through data, `.cinit`,
B14 or EDMA. The residual risk, an address formed some other way, is unverified; the canary
image checks it on the bench.

The stock DNF also keeps its hand-over state at DP+328..343. The sets leave those bytes alone.

## Top of data area [verified, static]: nothing addresses it

WS2's scan reports nothing in 0x11835FC0–0x11837FFF (NOTES §7.4, "The two free regions").
The highest stock `.cinit` destination is 0x11835FBD, and the highest DP-relative access is
0x11835FBF (NOTES §7.1).

## Memory

The memory map is `dsp/target/README.md`, "Memory map". Loaded bytes are the same range in
every set: the padding, then the code, constants and `ready` from 0x1181EC00, carried by
`[[section]]` (record 0x1181EAC4 grows to 11,424 B, or 11,968 B in the canary image). State
is NOLOAD and declared as `[[reserve]]`, so `ft991a build` refuses any set that loads or
reserves the same bytes.

| State | No-borrow | Borrow | Canary |
|---|---|---|---|
| `wnr_buf` (`wnr_buffers`, 1,152 B) | 0x11821768, region A | 0x11821768, region A | 0x11821988, region A |
| `wnr` (`wnr_state` core, 6,224 B) | 0x11836490, region B | 0x11822000, stock DNF RAM | 0x11836490, region B |
| `dnf` (`dnf_state`, 1,232 B) | 0x11835FC0, region B | 0x11835FC0, region B | 0x11835FC0, region B |
| flags (`dnf_reset_pending`, `in_wiener`; canary: also `canary_bad`, `canary_pos`) | 0x11837CE0, region B | 0x11836490, region B | 0x11837CE0, region B |
| the canary | — | — | 0x11822000–0x11825C77 (reserved) |
| spare in A / B | 1,048 B / 792 B | 1,048 B / 7,016 B (and 9,256 B of stock DNF RAM) | 504 B / 784 B |

## Not verified

These are inferred or unknown. The bench procedure covers the first four.

- **The boot loader.** It must accept record 0x1181EAC4 grown to 11,424 bytes (11,968 in
  the canary image); the no-op hook proves at most 412.
- **Run-time access.** Nothing may reach the stock DNF RAM (borrow layout) or the top of the
  data area through an address the static scans did not model (NOTES §7.4, residual risk).
  The canary image checks the stock DNF RAM on the bench.
- **The stack.** The deepest chain needs about 144 B (`-fstack-usage`), and the stock
  stack's headroom is unknown. `dnf_v2b_int5` uses none.
- **The cycle load.** See below. Cache misses are not modelled.
- **ID 0x70.** What bits 12–15 mean, and so when the INT5 reset fires, is unknown
  (NOTES §7.4). Our behaviour matches stock either way.
- **The DSP's division.** GCC's c6x port computes `a / b` as RCPSP plus two Newton steps,
  so the image's Wiener output is not bit-identical to the host build that `test_wnr.c`
  checks. A host model of that division meets the WS10 accuracy rule for every RCPSP
  inside TI's specification; since WS10 D10.9 (a2) no division has to produce an exact
  power of two, so nothing beyond TI's data sheet is assumed (`analysis/perf/NOTES.md`
  §9.4, which also describes an optional bench self-check).
- **Unsent IDs.** What the parameter array holds before MAIN writes 0x7A–0x7D: 0, because
  the stock initialiser clears it (NOTES §12.3, verified), and 0 maps to every default.

## Cycles (estimate)

The method:

- **Per-line costs.** Taken from the GCC listing with WS2's rules (NOTES §11.1): an
  execute packet is 1 cycle, `nop n` is n, `bnop x,n` is 1+n, `callp` is 6, and libgcc's
  `__c6xabi_divu` is 90 (an upper bound).
- **Execution counts.** Each line's cost is multiplied by how often that line runs, which
  comes from gcov line counts of the same C on the host (48-sample blocks of noise plus a
  tone, level 10).
- **Per block.** The cost of a block is the difference between runs of k and k − 1 blocks.

There are no wait states, and L1D misses on the Wiener state are not modelled. The
budget is 1,474,560 cycles per block (NOTES §11).

These figures were measured on the pre-#95 Wiener kernel and have not been re-measured.
#95 keeps every arithmetic operation (bit-identical output) and adds a copy of the overlap
into the ring once per frame (about 240 words), so the frame block should rise by a few
thousand cycles at most [inferred]. The canary image adds a 64-word compare per block.

| Path | Worst block | Mean block |
|---|---:|---:|
| Wiener NORMAL (512; the whole frame in one block every 5.3 blocks) | 371k | 69k |
| Wiener FAST (256) | 182k | 69k |
| WS5's DNF (48 samples) | 44k | 44k |
| clip and dispatch | about 1k | about 1k |

These replace the stock DNR (177.5k) and DNF (135k) (NOTES §11.2). In the voice, CW and
LMS rows below, the clip and dispatch cost is included with the DNF.

| Mode | Stock load (NOTES §11.3) | With v2b, worst block | Share of budget |
|---|---:|---:|---:|
| SSB, Wiener NORMAL | 575k | 575 − 312.5 + 371 + 45 = 679k | 46 % (60 % with WS2's +30 % on the stock part) |
| SSB, Wiener FAST | 575k | 490k | 33 % |
| CW, LMS (default) | 883k | 883 − 135 + 45 = 793k | 54 % (70 %) |
| CW, forced WIENER NORMAL | 883k | 883 − 312.5 + 371 + 45 = 987k | 67 % (84 %) |

Every case fits. The tightest is a user forcing Wiener on CW, in the block where the
stock CW zero-in FFT and a Wiener frame coincide. The bench procedure measures the load.

## NLMS (WS11 D11.3)

`dnr-v2b-nlms.toml` is the no-borrow set with the NLMS DNR (D11.2's kernel, `nlms-refined`, #205)
in place of `lms()` where the user or AUTO picks it. It is **not for release** until it
passes bench round C (#193).

**Path per block.** With `-DDNR_V2B_NLMS`, `dnr_v2b` reads ID 0x7B once per block and
takes exactly one path:

| ID 0x7B | Voice (class 1) | CW, data (2, 3) | Class not sent (0) |
|---|---|---|---|
| 0 AUTO (and unknown values) | Wiener | **NLMS** | stage A |
| 1 WIENER | Wiener | Wiener | Wiener |
| 2 LMS | stage A | stage A | stage A |
| 3 NLMS (#192) | NLMS | NLMS | NLMS |

AUTO uses NLMS on CW and data by the maintainer's decision. Stage A stays available as
explicit LMS. NLMS with the DNR level at 0 runs stage A, which passes the block through.
NLMS skips v2a's −10/+10 dB wrapper, because the kernel normalises its step.

**Dispatch.** dnr_process's only `lms()` call, 0x1180DC90 [verified, NOTES §8.1], is
retargeted to `lms_entry` (`dsp/target/dnr_v2b_nlms/lms_entry.s`). `lms_entry` loads
`lms_select`, which `dnr_v2b` writes before every `dnr_process` call. It then continues at
the stock `lms()` 0x1180D900 (0) or at the kernel (otherwise):
- the stock path takes 13 cycles; every register the callee reads (A11 included) and B3
  are unchanged; only A0 is used, and stock `lms()`, perf-lms and perf-lms-dnroff all write
  A0 before reading it;
- the NLMS path takes 33 cycles to the kernel and 12 back. It pushes a 24-byte stack
  frame holding B3, A2, A16, A17, B19 and B20, then stores the kernel's `K` input:
  `K[min(level, 15)]` from `nlms_ktable` (`dsp/target/dnr_v2b_nlms/nlms_ktable.s`,
  `NLMS_REFINED.scale`) to `nlms_scratch+0`. The level is the u16 at `*A11`, which
  `dnr_process` latched for this block before calling `lms()` [verified, perf NOTES §3.1
  step 1]. It calls the kernel with B3 pointing back into `lms_entry`, then restores the
  six registers, pops the frame and returns.
- why the frame: `dnr_process` keeps A2, A16, A17, B19 and B20 across the call, because
  stock `lms()` never writes them [verified, perf NOTES §2.1a]. The kernel writes all five
  (they are ABI scratch). The first version jumped to the kernel without saving them, and
  on the radio the DF image's DNR went silent, saturated or muted (2026-12-05).

`perf-lms.toml` or `perf-lms-dnroff.toml` can replace `lms()` underneath.

**Placement and its dependency.** `lms_entry` (160 B), `nlms_ktable` (64 B) and the
kernel (1,600 B from 0x11806BE0, byte for byte its pin in `feat_nlms.pin`) overwrite the
first 1,824 B of the stock DNF's code (3,232 B). The table sits between `lms_entry` and the
kernel so that the kernel is the last thing assembled, as when it is pinned alone. The stock bytes are pinned
by SHA-256.
- That code is dead **only because this set redirects all three calls into the DNF family**
  (0x1180928C, 0x11804118, 0x11814FE8; NOTES §7.4, verified static). The test checks this.
- No other spare space fits. Region B is not loaded: a new record is unverified with the
  boot loader. Region A's 1,064 B sit behind `wnr_buffers` and are smaller than the kernel.
- The C grows by 576 B, which leaves **472 B** spare in region A (24 B before WS10 D10.9 (e), 16 B before (e2), 192 B before (f)): any further growth of
  the NLMS image's C must move something out of region A first. `lms_select`, `lms_last`
  and `nlms_power` take 12 B of region B, which leaves 780 B.

**Shared RAM, and nothing carried across a switch.**
- *The scratch.* The kernel's 2,728 B of scratch (`dsp/target/feat_nlms/README.md`) are
  the start of `wnr` (Wiener's state, 6,224 B, 8-byte aligned).
  - The kernel writes its scratch before reading it in every call (D11.2's proof, which
    treats unwritten memory as unknown).
  - Every non-Wiener block clears `in_wiener`, so the next Wiener block re-initialises
    all of `wnr` and `wnr_buffers`.
- *The weights and error.* The weights (0x1182F7D8) and the previous error (0x1182F5BC)
  are stock DNR state shared by both kernels. They are cleared whenever the kernel about to
  run is not the one that adapted them last (`lms_last`). Stage B never changes kernel, so
  with ID 0x7B at WIENER or LMS the image behaves exactly as stage B.
- *The smoothed power.* The kernel takes `ps` (`nlms-refined`) at `nlms_scratch+4`, which
  is inside `wnr`, so Wiener blocks overwrite it. `nlms_power` (C, region B) is the copy
  that persists: the NLMS path writes it to scratch+4 before the call and reads it back
  after. It is zeroed where the model's full reset zeroes it: with the weights on a kernel
  change, and after stock's OFF→ON reset. That reset runs inside `dnr_process` after
  `lms()` and cannot know `ps`, so the NLMS path reads stock's `prev` (u16 0x1182F5C6)
  before the call and the latched level (u16 0x1182F5C4) after it, and zeroes
  `nlms_power` when prev was 0 and the level is not: exactly stock's condition [verified,
  `analysis/perf/NOTES.md` §3.1 steps 8–9]. `K` (scratch+0) is written by `lms_entry` on
  every NLMS call.

**Name and pins.** The kernel is `nlms-refined`: the D11.1b specification
(`NLMS_REFINED` in `lab/ft991a_lab/nlms.py`), chosen by the maintainer in #196 in place of
the earlier `nlms-ftdx10`. It uses the FTDX10 step and leak tables, so it needs
`dnr-v2a-params.toml`. Each layer is pinned once, and each pin is checked by the test named:

| What | Pin | Checked by |
|---|---|---|
| Kernel alone (1,600 B, linked at 0x11840000) | `feat_nlms.pin`: `f4f125ba59fc660922832cb452912e4076cca17e9f0c4bdcfbc74ca97bbf5180` | `tests/golden/test_feat_nlms.py` |
| Kernel at its placement | assembled bytes equal `feat_nlms.s` at 0x11806BE0 with scratch at `wnr` | `tests/golden/test_dnr_v2b_nlms.py` |
| Stock bytes replaced (1,824 B at 0x11806B00) | `expected_sha256` `3e0206b4998dc81411925e241f4bc088addf5d96e232796e4ce80e1cd24453ad` | the patch engine, at build |
| K table | `NLMS_REFINED.scale(0..15)` | `tests/golden/test_dnr_v2b_nlms.py` |
| Leak and step tables under `dnr-v2a-params.toml` | `FTDX10_TABLES_UNSCALED`, all 17 levels, patched or already stock | `tests/golden/test_dnr_v2b_nlms.py` |
| Stage-B C with the flag (11,684 B) | `dsp/target/dnr_v2b_nlms/dnr_v2b_nlms.sha256`: `9aaaf92911cc27985e478033d6c33543ad3c76aded447a7330213eeb73a838c0` | `rebuild committed code` (CI) |
| DSP images | the `dnr-v2b-nlms` rows under "Image pins" below | `tests/golden/test_dnr_v2b_nlms.py` |

The set keeps `not-for-release` in its name until bench round C (#193) passes, as the
other stage-B sets do. Dropping it is a release decision, not part of D11.3.

**Byte identity.** Without the flag, `dnr_v2b.c` compiles to stage B's pinned bytes
(`dsp/target/build.sh dnr_v2b_noborrow`, `dnr_v2b` and `dnr_v2b_canary` all match their
pins).

**Proof** (`tests/golden/test_dnr_v2b_nlms.py`):
- *Static, every run:* the code pin; the call words against the layout; the reserves; the
  DNF dependency; that the scratch overlays only `wnr`; and that everything else equals
  the no-borrow set.
- *With binutils:*
  - the placed bytes are the two sources linked with the layout's addresses;
  - `lms_entry`'s stock path keeps every register but A0;
  - the kernel, at 0x11806BE0 with its real scratch, equals D11.2's specification
    (symbolic);
  - the whole NLMS call (`lms_entry`, the kernel and back) equals the specification and
    hands back A2, A16, A17, B19, B20, B3 and every callee-saved register, plain and under
    every interrupt case.
- *Interpreter runs of `dnr_v2b`:* these use a test double of `dnr_process`
  (`tests/golden/dnr_process_double.s`), because the stock routine's SPLOOPD filters are
  outside the interpreter. They show:
  - Wiener after NLMS equals a fresh Wiener start;
  - NLMS after Wiener, or after junk in `wnr`, equals NLMS straight on;
  - a kernel change clears the weights;
  - `nlms_power` is carried across NLMS blocks and zeroed after stock's OFF→ON reset and on
    a kernel change (the double models stock's latch, `prev` and that reset);
  - Wiener blocks between NLMS blocks overwrite `ps` in the scratch, yet NLMS resumes
    exactly as if they had not happened (output, `ps` and DNR state); a mutant without
    the copy into scratch+4 fails this test;
  - `lms_entry` stores `K[min(level, 15)]` for levels 0–15, 16, 999, 0x7FFF and 0xFFFF,
    keeps every argument register, saves the six registers in its frame, and the table
    equals `NLMS_REFINED.scale`;
  - AUTO routes by class;
  - with explicit WIENER and LMS, under random switching, levels and classes, the
    output and the DNR state equal stage B's bit for bit.
- *With firmware:* the image pins (below).

**Not verified:**
- The stock `dnr_process` around the call is not run in the interpreter: the double
  stands in for it, with stock's buffers and arguments.
- Cycles with the double: an NLMS block is 16,150 (16,147 before the WS10 DF fix made the E pass wait for its epilog; 16,128 before lms_entry saved the registers dnr_process keeps) and a stage-A block (D10.1 `lms()`)
  30,827. With #212's FFT, the worst Wiener frame block in the same harness is 105,834
  (NORMAL) and 78,628 (FAST); the first Wiener block after NLMS (re-initialisation) is
  9,169 and has no frame, and the blocks after it equal a fresh start cycle for cycle. Stock
  `dnr_process`'s own cost is not included.
- Audio quality and the strong-signal behaviour go to the bench (#193).

## WS10 DF fix: hand-scheduled code broke two C674x rules

Bench, DG image (DF + `dnr-guard`, 0ebfeeab…): WIENER in LSB dropped out for 18-35 ms every
3-5 s, with a 6-19.5 s level drop of about 11 dB; WIENER and AUTO on AM dropped out for
10-33 ms; NLMS on AM got about 15 dB louder after 1.5 s, then silent from 4.5 s to 31.8 s.
LMS (stock code) was fine. Two rules of SPRUFE8B that the interpreter did not check
[verified, the guide's text]:

- 3.8.5: "No other memory access may be used in parallel with a nonaligned memory access."
- 3.8.12: no single-cycle instruction on a `.L`, `.S` or `.M` unit 3 cycles after a 4-cycle
  one (ADDSP, SUBSP, MPYSP, INTSP, SPTRUNC) on that unit: both write the register file in
  one cycle and the result is undefined.

`tests/c674x_emu.py` now refuses both, so every proof fails on the DF code [verified]:

| code | breaks | fix |
|---|---|---|
| NLMS kernel (`feat_nlms.s`) | 3.8.5: `LDNDW` and `STNDW` in pairs (M pass, tap loop); 3.8.12: the E pass after its epilog, R1, and 11 places in the T tail | aligned `LDDW`/`STDW` where the address is 8-aligned, one `LDNDW` per cycle; units moved, E waits 3 cycles (`dsp/target/feat_nlms/README.md`) |
| `wnr_rpost` (`wnr_fft.c`) | 3.8.12: the XOR that negates `ei - ti` on `.L2`, 3 cycles after an ADDSP there | XOR on `.D2` one cycle after `ei - ti` lands; the `c` store moves to `.D1` |
| `wnr_ipre` (`wnr_fft.c`) | 3.8.12: the XOR that negates `ci` on `.L2`, against an earlier iteration's ADDSP | `ai - ci` in place of `ai + (-ci)`: the same bits (IEEE 754 defines x - y as x + (-y)) |
| `wnr_bins` (`wnr.c`) | 3.8.12: 8 places | 5 fixed by moving units; of the last 3, one by moving two instructions earlier, two by one more cycle (ii = 47; below) |

That these hazards are the bench faults is [inferred]: they are the only rule breaks the
interpreter finds in our DSP code, the stock LMS path has none and was fine, and undefined
register writes in the per-bin gain loop and the real-FFT split fit short, data-dependent
dropouts, as corrupted NLMS energy lanes fit the step size running away.

**The last three in `wnr_bins` [verified, interpreter].** Three single-cycle instructions
collided with an ADDSP 3 cycles earlier: `.L2` (ADD b8,b23,b23), `.S1` (CMPLTSP a17,a6,a2)
and `.L1` ([A2] MV a21,a19). No assignment of units removes them at ii = 46 (an exhaustive
search over every instruction's legal units, the assembler's own list). The fix:

- the `.L2` one: `MVK 191,b23` moves 8 cycles earlier and the ADD to `.D2`, 3 cycles earlier
  (`.D` writes are not in the rule), so no cost;
- the other two: ii 46 to 47, one cycle added after the old branch packet. The branch and
  the count decrement move into it (still 5 packets before the loop end), CMPLT moves into
  it too, and the ADDSP of `exp` series (b17 + b16) moves from `.L2` to `.S2`. Every other
  instruction keeps its order, so every register's lifetime keeps its order and the loop
  stays single-assignment (interrupt-safe).

`test_wnr_cycles.py` proves the new loop as before (25 shapes, plain and drained, equal to
the C definition's operation graphs; a concrete cross-check; output digests unchanged), and
the interpreter now raises on any write hazard anywhere in it. Cost: 47 (bins + 7) + 46
cycles a call, +264 cycles in the worst NORMAL block (33,327 to 33,591) and +136 in FAST
(18,143 to 18,279). A zero-cost schedule for the last two was not found: a local search over
time and unit moves (up to two moves of up to 8 cycles each, constant loads included, every register lifetime
kept) found none.

The images are rebuilt with GCC 16.2.0 (`dsp/target/build.sh --update`), and
`tools/toolchain/rebuild-check.sh` passes.

## Image pins

Built on stock DSP V01.12 (`tests/golden/test_dnr_v2b.py` pins all six):

| Set | Alone | With `dnr-v2a-params.toml` | Bytes |
|---|---|---|---:|
| `dnr-v2b-noborrow` | `ae2dfec6dfbcb28f8baa6ac3f15258ddf000bd0df335cff25e87eb6bd5c9c817` | `b070f279cdcd9857f9e66dc9a17a2c0c44b3970db6899c114d36be3cb9a9e2b9` | 135,300 |
| `dnr-v2b` | `79f6cf862d427173232f17f03e150dce10f8174a5354d8012396b9703d72221d` | `75dd4bb3fa93109f331eea06ac3ccfd2c034ddc278da16a4dad549f662be7a33` | 135,300 |
| `dnr-v2b-canary` | `df6b857240dc75fa379bf75a876851539d0635f84ec0937706b17defb3d11355` | `64222d544e79582e0cd61e4dbdb2b1630a56d815258dd9530511e4a3bbb79ddd` | 135,844 |
| `dnr-v2b-nlms` | `568a8e48f06183642f47a8e78f4e4de5b27bb803ca7fe1b17db194254d8a1115` | `955c235674d7362490f3d89df37b091923a128e2293962c81c6594dd7a962a19` | 135,876 |

`dnr-v2b-nlms` with `perf-lms.toml`: `cbabe9e324ceafce872491e5570cbc0e9e37b27fbd3951443749100343f7b6e0`;
with `perf-lms-dnroff.toml`: `c38acd1777e68a9e55384aedffd6c9c3de5abbcfe9a17dac793c40758923cdf2`
(`tests/golden/test_dnr_v2b_nlms.py`).
