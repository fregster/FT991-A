# DNR v2b (WS6 stage B): NOT FOR RELEASE

Three patch sets put our compiled C behind five stock calls on DSP V01.12. They share one
C file, `dsp/target/dnr_v2b/dnr_v2b.c`, and differ only in where the run-time state lives
("Memory"):

| Set | Image | State | Use |
|---|---|---|---|
| `dnr-v2b-noborrow.toml` | `dsp/target/dnr_v2b_noborrow` | WS2's two cleared regions only | **recommended for the bench** |
| `dnr-v2b.toml` | `dsp/target/dnr_v2b` | Wiener core state in the stock DNF's RAM | kept, built and pinned (WS2 #60: safe to borrow) |
| `dnr-v2b-canary.toml` | `dsp/target/dnr_v2b_canary` | as no-borrow, plus a canary over the stock DNF's RAM | bench only, session 2 (`docs/bench/dnr-v2b.md`) |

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
did not model, NOTES §7.4) cannot touch our state. It has 1,016 B spare in region A and 792 B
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
  layout and symbol map in `<image>.layout`. No-borrow and borrow: 11,140 bytes each (the
  same code; only the state addresses differ). Canary: 11,684 bytes.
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
| `ready` (loaded, initialised to 0) | 0x11821780 | 0x11821780 | 0x118219A0 |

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
`[[section]]` (record 0x1181EAC4 grows to 11,456 B, or 12,000 B in the canary image). State
is NOLOAD and declared as `[[reserve]]`, so `ft991a build` refuses any set that loads or
reserves the same bytes.

| State | No-borrow | Borrow | Canary |
|---|---|---|---|
| `wnr_buf` (`wnr_buffers`, 1,152 B) | 0x11821788, region A | 0x11821788, region A | 0x118219A8, region A |
| `wnr` (`wnr_state` core, 6,224 B) | 0x11836490, region B | 0x11822000, stock DNF RAM | 0x11836490, region B |
| `dnf` (`dnf_state`, 1,232 B) | 0x11835FC0, region B | 0x11835FC0, region B | 0x11835FC0, region B |
| flags (`dnf_reset_pending`, `in_wiener`; canary: also `canary_bad`, `canary_pos`) | 0x11837CE0, region B | 0x11836490, region B | 0x11837CE0, region B |
| the canary | — | — | 0x11822000–0x11825C77 (reserved) |
| spare in A / B | 1,016 B / 792 B | 1,016 B / 7,016 B (and 9,256 B of stock DNF RAM) | 472 B / 784 B |

## Not verified

These are inferred or unknown. The bench procedure covers the first four.

- **The boot loader.** It must accept record 0x1181EAC4 grown to 11,456 bytes (12,000 in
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

## Image pins

Built on stock DSP V01.12 (`tests/golden/test_dnr_v2b.py` pins all six):

| Set | Alone | With `dnr-v2a-params.toml` | Bytes |
|---|---|---|---:|
| `dnr-v2b-noborrow` | `6a4407ca50508f3c69a25aadb771dfbcec9c0b5d3a1f9bc32de0eb39941ed668` | `6b3b8b17f718688b8163cfffb9a926c53602d0e7b6a3d0e8983d684ed115a2df` | 135,332 |
| `dnr-v2b` | `8c4bb9a49bbf1e0f9f4e5c5b0802b857cf0c41b11cb95d3f8d845618fa66b377` | `f3da344208b5586662639281eb1101a096994cee6dd05d3d8e7969b91efbcadf` | 135,332 |
| `dnr-v2b-canary` | `94acfcae9c855ddea99404450e2c0447dc450379c3810acea87cb967bf51d81f` | `d818cb7cc102beee3480ad8af8743bc03d6739403260e4c367debc96dfaf6c38` | 135,876 |
