# DNR v2b (WS6 stage B): NOT FOR RELEASE

`dnr-v2b.toml` puts our compiled C behind three stock calls on DSP V01.12:

| Call | Stock target | New target | What runs |
|---|---|---|---|
| DNR call site 0x11809294 | `dnr_process` 0x1180DA0C | `dnr_v2b` 0x1181EC00 | Wiener NR (WS5) for voice. For CW and data, the stock leaky-LMS DNR with v2a's −10/+10 dB scaling ("stage A"), unless the user overrides it. |
| DNF call site 0x1180928C | stock DNF 0x118072C0 | `dnf_v2b` 0x1181EEA0 | The stock chain's ±0.9 clip (strict, in every mode, as stock), then WS5's DNF with its speed setting. |
| 0x11804118 and 0x11814FE8 (start-up) | stock DNF init 0x11807240 | `dnf_v2b_reset` 0x1181F018 | Our DNF reset. The stock DNF never runs, so its RAM is free for our state. |

It is **not for release**. Before it may be considered:

1. `dsp-noop-hook` must pass its bench procedure (`docs/bench/dsp-noop-hook.md`). Until
   then, nothing shows that GCC-compiled code returns correctly through the call site on
   a real radio.
2. This set must pass `docs/bench/dnr-v2b.md`.
3. Three questions to other workstreams must be answered:
   - WS2 #60: nothing outside the DNF reads the stock DNF's RAM at run time.
   - WS2 #8: the gate table, and that IDs 0x7A–0x7D are unread.
   - WS7 #84: MAIN sends the mode class, the response and the DNF speed. The IDs and
     menus 160–162 are agreed (162, the algorithm override, approved by the maintainer);
     WS7's MAIN PR is not open yet.

Until WS7's change is in, MAIN never sends IDs 0x7A–0x7D, and every value reads as "not
sent". So **this set behaves like v2a**: stage-A LMS on every mode, plus our DNF. The Wiener
path needs WS7's change before it can be benched.

It conflicts with `dnr-v2a.toml` and `dsp-noop-hook.toml`, which use the same call site.
It combines with `dnr-v2a-params.toml` (table rows only), which tunes the stage-A path.

## Behaviour

MAIN's values come from the parameter array, at `0x1183200C + 2·id` (verified,
`analysis/main/dsp_link.md` §2). The value 0 always means the default.

| ID | Meaning | Read by |
|---|---|---|
| 0x45 (stock) | DNR level: 0 = off, 1–15 | `dnr_v2b`. Wiener treats 0 as a bypass with no delay. Stage A calls the stock DNR unscaled, as v2a does. |
| 0x46 (stock) | DNF on/off (non-zero = on) | `dnf_v2b` |
| 0x7A (agreed, #84) | mode class: 0 = not sent, 1 = voice, 2 = CW, 3 = data | `dnr_v2b`: AUTO uses Wiener only for 1 |
| 0x7B (agreed, #84; menu 162 DNR ALGORITHM) | algorithm: 0 = AUTO, 1 = WIENER, 2 = LMS | `dnr_v2b`; an unknown value counts as AUTO |
| 0x7C (agreed, #84; menu 160 DNR RESPONSE) | response: 0 = NORMAL (512 points, 41 ms), 1 = FAST (256 points, 20 ms) | `dnr_v2b`, through `wnr_set_mode` (the kernel applies it between frames) |
| 0x7D (agreed, #84; menu 161 DNF SPEED) | DNF speed: 0 = NORMAL, 1 = SLOW, 2 = FAST | `dnf_v2b` |

When the path changes from LMS to Wiener, the Wiener kernel is re-initialised. Expect an
output gap of one Wiener latency (41 ms NORMAL, 20 ms FAST). WS5's 57-ms "spread" mode is
not used.

## Call sites [verified]

Four 32-bit `callp .S2` instructions are retargeted (GNU tic6x objdump, binutils 2.43.1, on
`AH067_V0112.dat`):

- **The word.** The new word is `0x10000012 | p | ((target − fetch packet) >> 2) << 7`,
  where p is the instruction's own parallel bit, which is kept.
- **The formula.** It reproduces all four stock words. Each new word decodes, in place in
  its fetch packet, to the intended target.
- **The arguments.** The parallel `addaw .D1X b15,770,a4` (A4 = the block buffer) at
  0x11809290 and 0x11809298 is untouched. The two init calls take no argument (the stock
  init sets A4 itself).

| Address | Stock word (file order) | Stock disassembly | New word | New disassembly |
|---|---|---|---|---|
| 0x11809294 | `93f10810` | `callp .S2 0x1180da0c,b3` | `13302b10` | `callp .S2 0x1181ec00,b3` |
| 0x1180928C | `1308fc1f` | `callp .S2 0x118072c0,b3` | `13842b10` | `callp .S2 0x1181eea0,b3` |
| 0x11804118 | `12280610` | `callp .S2 0x11807240,b3` | `12e33510` | `callp .S2 0x1181f018,b3` |
| 0x11814FE8 | `124ce41f` | `callp .S2 0x11807240,b3` | `12071410` | `callp .S2 0x1181f018,b3` |

These are the only calls into the stock DNF family (0x11806B00–0x11807720) from code
outside it: every direct branch and call target was checked. The only data words that
point into the family are its own four-entry switch table at 0x1181EB14–0x1181EB23, which
only 0x118072F0 (inside the DNF) reads. `tests/golden/test_dnr_v2b.py` recomputes the new
words from the pinned symbol map.

## Machine code [verified: `dsp/target/build.sh dnr_v2b`, GNU binutils 2.43.1 objdump]

The section at 0x1181EC00 is the loaded output of `dsp/target/build.sh dnr_v2b`:

- **Pins.** It is 11,324 bytes, code then constants. The SHA-256 is pinned in
  `dsp/target/dnr_v2b/dnr_v2b.sha256`. The layout and symbol map are pinned in
  `dnr_v2b.layout`.
- **Sources.** `dsp/target/dnr_v2b/dnr_v2b.c` (ours), WS5's `dsp/kernels/src/{wnr,wnr_fft,wnr_tables,dnf}.c`,
  `dsp/target/rt/` (ours) and libgcc's `__c6xabi_divu` and `__c6xabi_divremu`.
- **What `build.sh` proves.** The bytes are reproducible. The raw-byte disassembly equals
  the ELF's. No instruction names B14, the stock data-page pointer.
- **The entry.** `dnr_v2b` is the first byte.

| Symbol | Address |
|---|---|
| `dnr_v2b` | 0x1181EC00 |
| `dnf_v2b` | 0x1181EEA0 |
| `dnf_v2b_reset` | 0x1181F018 |
| `ready` (loaded, initialised to 0) | 0x11821838 |
| `wnr` (`wnr_state`, NOLOAD) | 0x11821840–0x1182401B |
| `dnf` (`dnf_state`, NOLOAD) | 0x11835FC0–0x1183648F |
| `in_wiener` (NOLOAD) | 0x11836490 |

The padding section at 0x1181EB24–0x1181EBFF is 220 zero bytes, never executed. It is
there because a record can only grow at its end.

## Stock DNF RAM [verified, static]: only DNF code addresses it

The stock DNF's RAM, 0x11822000–0x11825C77, holds:

- the canceller structs at 0x11822000 and 0x11822E1C;
- the variables at 0x11823C30–0x11823C77;
- the 8 KB capture ring at 0x11823C78.

The check is `analysis/dsp/scripts/gap_scan.py`, run with `LO, HI = 0x11822000, 0x11825C78`
and `GAP_HI = 0x11825C78`. Its findings:

- **Data words.** No 32-bit value at any byte offset of any data record points into the
  range, as a global address or as its local alias.
- **`.cinit`.** No `.cinit` record writes it (destinations 0x1182B110–0x11835FBD).
- **Code-formed addresses.** 37 MVKL/MVKH pairs form addresses in the range. All 37 are
  at 0x11806B84–0x11807708, inside the DNF family.
- **Branches and B14.** No direct branch or call targets the range, and B14-relative
  addressing cannot reach it.

With the four calls above retargeted, no stock code that addresses this range is reachable
by a direct call. Indirect calls through code pointers are the case this check cannot
exclude, which is why WS2 #60 and the bench run are still required (see Not verified).

The stock DNF also keeps its hand-over state at DP+332..336 (0x11835F54–0x11835F5F). This
set leaves those bytes alone.

## Top of data area [verified, static]: nothing addresses it

The same scan with `LO, HI = 0x11835FC0, 0x11838000` (and `GAP_HI` equal to `HI`) reports
`NOTHING REACHES 0x11835FC0-0x11837FFF`. The highest stock `.cinit` destination is
0x11835FBD, and the highest DP-relative access is 0x11835FBF (NOTES §7.1).

## Memory

The memory map is `dsp/target/README.md`, "Memory map". It is the same layout as the D6.2
placement image, with this dispatcher as the entry.

| Range | Bytes | Contents | How the build protects it |
|---|---:|---|---|
| 0x1181EB24–0x1181EBFF | 220 | padding | `[[section]]` |
| 0x1181EC00–0x1182183B | 11,324 | code, constants, `ready` | `[[section]]` (record 0x1181EAC4 grows to 0x1182183C) |
| 0x11821840–0x11821FFF | 1,984 | `wnr_state`, first part | `[[reserve]]` |
| 0x11822000–0x1182401B | 8,220 | `wnr_state`, rest (stock DNF RAM) | `[[reserve]]` |
| 0x11835FC0–0x11836493 | 1,236 | `dnf_state`, `in_wiener` | `[[reserve]]` |

`ft991a build` refuses this set together with any set that loads or reserves those bytes.

## Not verified

These are inferred or unknown. The bench procedure covers the first four.

- **The boot loader.** It must accept record 0x1181EAC4 grown to 11,640 bytes (the no-op
  hook proves at most 412).
- **Run-time access.** Nothing may reach the stock DNF RAM or the top of the data area
  through a pointer at run time. WS2 #60 is open.
- **The stack.** The deepest chain needs about 144 B (`-fstack-usage`), and the stock
  stack's headroom is unknown.
- **The cycle load.** See below. Cache misses are not modelled.
- **The gate table.** `start()` and every `dnf_v2b_reset()` write 1 to
  `0x1183210C + 2·id` for IDs 0x7A–0x7D, so that the link receiver accepts them. The stock
  start-up sequence clears the gate table (0x1180EF84, called at 0x11814FC0) and then
  reaches our reset at 0x11814FE8, so the gates are open before the audio loop [call order
  verified]. The gate semantics are inferred
  (`analysis/main/dsp_link.md` §2; WS2 #8). If they are wrong, those IDs stay "not sent"
  and the set behaves like v2a.
- **Unsent IDs.** What the parameter array holds before MAIN writes 0x7A–0x7D. Every value
  that is not known maps to the default, so this is safe either way.

## Cycles (estimate)

The method:

- **Per-line costs.** Taken from the GCC listing with WS2's rules (NOTES §11.1): an
  execute packet is 1 cycle, `nop n` is n, `bnop x,n` is 1+n, `callp` is 6, and libgcc's
  `__c6xabi_divu` is 90 (an upper bound).
- **Execution counts.** Each line's cost is multiplied by how often that line runs, which
  comes from gcov line counts of the same C on the host (48-sample blocks of noise plus a
  tone, level 10).
- **Per block.** The cost of a block is the difference between runs of k and k − 1 blocks.

There are no wait states, and L1D misses on the 10 KB Wiener state are not modelled. The
budget is 1,474,560 cycles per block (NOTES §11).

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

## Image pin

Built on stock DSP V01.12 with this set alone: SHA-256
`213b6d73aef617be944e6822f27dd15271568e6b3af45756bb31b5d64eac9074`, 135,516 bytes. With
`dnr-v2a-params.toml` as well: `4d9498c58131276f6bd233e9d4523321a341845121333b64620b0ce49fa98487`,
135,516 bytes. `tests/golden/test_dnr_v2b.py` pins both.
