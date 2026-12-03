# Bench plan: the order of sessions

This is the schedule for the human maintainer: which bench sessions to run, in which
order, and what each one decides. The procedures themselves stay the authority for every
step, limit, hash and stop condition; this plan only sequences them. It never copies an
expected SHA-256, so it cannot drift from them: check every image against **section 2 of
its procedure**.

`tests/test_bench_plan.py` checks this file: every procedure in [`README.md`](README.md)
is scheduled here, every procedure named here exists (or is listed under
[Waiting for a merge](#waiting-for-a-merge)), sessions come after the sessions they need,
each session changes one chip, and every `ft991a build` command below matches the
procedure's own section 2 (ignoring the `-o` folder).

## Rules the plan follows

- **One chip per session.** A session changes only MAIN, only DSP or only TFT, compared
  with the last proven state. Going back to stock (a rollback) is always allowed.
- **Prove the rollback first.** Each session starts with a stock-to-stock reflash of its
  chip (`flash-main`, `flash-dsp` or `flash-tft`) and `smoke-test`. That drill holds for
  the rest of the session on the same PC, cable and radio, so a session runs it once,
  not once per procedure.
- **Roll back between procedures.** After each procedure's images, flash stock again
  with that procedure's section 7. The stock state it leaves is the starting state of the
  next procedure in the session (several procedures need a stock reference anyway), so no
  extra flash is needed.
- **`smoke-test` after every flash.** The estimates below include it (about 15 minutes).
- **A stop ends the session for that chip.** Roll back, log it, and do not start the
  next procedure until the cause is understood. A stop also blocks every later session
  that lists the stopped session under "After".
- **Build every image before the session** (see [Before the first session](#before-the-first-session)),
  so the bench time is spent on the radio.

Estimates are rough and [unverified]: about 20 minutes per MAIN flash including the reset,
15 per DSP flash, 25 per TFT flash (the TFT image is 2.7 MB at 115200 baud), plus the
steps. Every session may be split at a point where the radio is back on stock; the next
sitting then starts with the drill again.

## Sessions

| Session | Chip | Procedures | After | Decides | Estimate |
|---|---|---|---|---|---|
| M1 | MAIN | `flash-main`, `smoke-test`, `cat-conformance`, `cat-build-id`, `scope-spans` | none | New MAIN code in unused flash is programmed and runs; the 5/10/20 kHz spans can be released | 4.5 h |
| D1 | DSP | `flash-dsp`, `smoke-test`, `dsp-noop-hook` | none | Our compiled C runs in the DSP audio chain identically to stock; a grown `.dat` record boots | 3.5 h |
| D2 | DSP | `flash-dsp`, `smoke-test`, `dnr-v2a` | D1 | DNR v2 stage A can be released | 6–7 h |
| T1 | TFT | `flash-tft`, `smoke-test`, `tft-waterfall` | none | The TFT update path is safe for our images; the waterfall and trace can be released | 5 h |
| T2 | TFT | `flash-tft`, `smoke-test`, `scope-layout` | T1 | Catching scope taps inside the TFT is harmless | 3 h |
| M2 | MAIN | `flash-main`, `smoke-test`, `cat-conformance`, `tx-sanity`, `ext-tx`, `tx-status-bit`, `po-in-tx` | M1 | Extended TX (MAIN side) behaves as `SAFETY.md` requires; the TX flag and PO in the status frames are harmless | 7.5 h |
| F1 | MAIN | `flash-main`, `smoke-test`, `scope-frame` | M1, T1 | Stage a of `scope-frame`: image F with the stock TFT | 1.5 h |
| F2 | TFT | `flash-tft`, `smoke-test`, `scope-frame` | F1 | Stage b of `scope-frame`: the patched TFT W under F | 1 h |
| F3 | MAIN | `flash-main`, `smoke-test`, `scope-frame` | F2 | Stage c of `scope-frame`: scope settings from MAIN reach the TFT; `scope-frame` can be released | 2 h |
| E1 | TFT | `flash-tft`, `smoke-test`, `ext-tx-label` | T1, M2 | Stage E1 of `ext-tx-label`: the label image L draws as stock with stock MAIN | 1.5 h |
| E2 | MAIN | `flash-main`, `smoke-test`, `ext-tx-label` | E1 | Stage E2 of `ext-tx-label`: the label shows on every page while item 154 is ON; extended TX and its label can be released together | 2.5 h |
| D3 | DSP | `flash-dsp`, `smoke-test`, `dnr-v2b` | D1, D2 | DNR v2 stage B phase 1 (MAIN stock) is safe and correct | 5 h |
| M3 | MAIN | `flash-main`, `smoke-test`, `menu-dsp`, then the MAIN-only check of dnr-v2b step 5.7 | D3, M1 | Phase 2 session 1: WS7's MAIN image with the stock DSP changes nothing | 2.5 h |
| D4 | DSP | `flash-dsp`, `smoke-test`, `dnr-v2b` | M3 | Phase 2 session 2: Wiener NR, the menu override and the new menus work under WS7's MAIN | 3.5 h |
| N1 | TFT | `flash-tft`, `smoke-test`, `new-layout` | T1, M2 | The New-layout meter: CLASSIC stays stock, NEW draws the arcs and split needles, and CLASSIC takes the stock meter back cleanly (step 5.4, inferred). Draft: PR 2 extends it | 2 h |
| K1 | MAIN | `flash-main`, `smoke-test`, `tile-keys` | M1, M2 | The New-layout tiles can toggle ATT, IPO, TUNER, SPLIT and VOX, and a TUNER hold never tunes. **Blocked** until a TFT image that sends touch codes 5–9 exists and has passed its own TFT session | 3 h |
| BM | MAIN | `flash-main`, `smoke-test`, `cat-conformance`, `tx-sanity`, `bundle-main` | M1 | Release 1: the MAIN bundle can be released | 3 h |
| BD | DSP | `flash-dsp`, `smoke-test`, `tx-sanity`, `bundle-dsp` | BM, D2 | Release 1: the DSP bundle (DNR v2a) can be released under the MAIN bundle | 2.5 h |
| BT | TFT | `flash-tft`, `smoke-test`, `bundle-tft` | BD, T1 | Release 1: the TFT bundle can be released; all three bundles work together | 2 h |
| BM2 | MAIN | `flash-main`, `smoke-test`, `cat-conformance`, `tx-sanity`, `bundle-main-dnr` | BT, D4 | Release 2: the MAIN bundle with the DNR menus can be released | 3 h |
| BD2 | DSP | `flash-dsp`, `smoke-test`, `tx-sanity`, `bundle-dsp-wiener` | BM2 | Release 2: the Wiener DSP bundle can be released under it | 2.5 h |
| P1 | DSP | `flash-dsp`, `smoke-test`, `perf-dsp` | D1 | WS10: the DSP performance sets (L `perf-lms`, I `perf-idle`, IL, D `perf-lms-dnroff`, ID) sound like stock, lose no link bytes, and I/IL lower supply current; then `tx-sanity` once per passing image, in a later sitting | 6 h |
| P2 | MAIN | `flash-main`, `smoke-test`, `perf-main-pass-time` | none | WS10: the MAIN super-loop pass time on stock, measured passively on the DSP and TFT links; whether MAIN or TFT pass-time work is worth doing | 2.5 h |

M1, D1 and T1 can run in any order; the table order is the recommended one (MAIN first,
because MAIN is the recovery path for the other two and M1 also gates M2 and F1–F3).

```
M1 ──► M2
 │
 ├──────────────► F1 ──► F2 ──► F3
 │                ▲
T1 ──► T2         │
 └────────────────┘
D1 ──► D2 ──► D3 ──► M3 ──► D4
M2 ──► K1 (also needs a TFT that sends codes 5–9)
T1, M2 ──► E1 ──► E2   (extended-TX label)

Release 1:  M1 ──► BM ──► BD (also after D2) ──► BT (also after T1)
Release 2:  BT, D4 ──► BM2 ──► BD2
D1 ──► P1      P2 (any time; stock only)
```

## Before the first session

At the desk, no radio. Install the tools (`uv sync`), put the official stock files and
updaters in one folder, and check them:

```sh
uv run ft991a identify <stock-main> <stock-dsp> <stock-tft>
```

Each must be named as the stock V02.07, V01.12 and V02.00 file. Check the updaters'
SHA-256 against the flash procedures. Then build the images for the sessions you plan
to run (the commands are in each session below) and, for each image:

- compare the hash `ft991a build` prints with the procedure's section 2;
- MAIN and DSP: `uv run ft991a verify <image>` must pass;
- every image: `uv run ft991a preflight <image> --stock <stock> --manifest <dir>/manifest.json <patch sets>`,
  and keep the report for the log.

A hash mismatch is a stop condition: do not flash, report it.

## M1: MAIN, receive only

**Prerequisites.** None. DSP and TFT stock.

**Build.**

```sh
uv run ft991a build <stock-main> patches/cat-build-id/cat-build-id.toml -o build/cat-build-id-B
uv run ft991a build <stock-main> patches/scope-spans/scope-spans.toml -o build/scope-spans-N
```

**Order.**

1. Drill: `flash-main` with stock S as a stock-to-stock reflash, then `smoke-test`.
2. `cat-conformance` sections 4 and 5.1 on stock: the stock regression recording
   (`stock.json`). It is also `cat-build-id`'s stock baseline (its step 4.4), so that
   suite run is not repeated.
3. `cat-build-id` from its step 4.4 (the `YI;` and `BG;` checks in the terminal)
   onwards. Its step 5.5 is `cat-conformance` 5.2–5.3 on image B. It ends on stock (its
   step 5.8).
4. `scope-spans` from its step 5.1 (the drill already covers its step 4.3), with
   `cat-conformance` 5.2–5.3 on image N after its step 5.2. It ends on stock
   (section 7).

**Decides.** `cat-build-id` decides whether the official updater programs MAIN records
beyond the stock end. Every later MAIN image with new code depends on that: `ext-tx`,
`tx-status-bit`, `scope-frame` and WS7's DNR menu image. If `YI;` answers `?;`, stop the
session there: M2, F1 and M3 are blocked until it is understood. `scope-spans` adds no
code in new flash, so it can still run.

**Rollback.** `flash-main` section 7 with stock S; `cat-build-id` section 7 adds the
`YI;` → `?;` check that stock is back.

## D1: DSP, the no-op hook

**Prerequisites.** None. MAIN and TFT stock.

**Build.**

```sh
uv run ft991a build <stock-dsp> patches/dsp-noop-hook/dsp-noop-hook.toml -o build/dsp-noop-hook-N
```

**Order.**

1. Drill: `flash-dsp` with stock S, then `smoke-test`.
2. `dsp-noop-hook`: the S reference recordings (its step 4.5), then image N, then its
   rollback.

**Decides.** Whether our compiled C runs in the audio chain without changing anything,
and whether the DSP boot loader accepts a grown record. **It gates every later DSP
session** (D2, D3, D4). A stop here blocks them all.

**Rollback.** `dsp-noop-hook` section 7 (flash S, smoke test, compare with the S
recordings).

## D2: DSP, DNR v2 stage A

**Prerequisites.** D1 passed and logged. MAIN and TFT stock.

**Build.**

```sh
uv run ft991a build <stock-dsp> tests/golden/patchsets/third-party-dnr-retune.toml -o build/dnr-v2a-T
uv run ft991a build <stock-dsp> patches/dnr-v2a/dnr-v2a-params.toml -o build/dnr-v2a-P
uv run ft991a build <stock-dsp> patches/dnr-v2a/dnr-v2a.toml -o build/dnr-v2a-V
```

**Order.** `dnr-v2a` images S, T, P, V in that order. The first image is stock S, so its
flash is also the session's drill: follow it with `smoke-test`.

**Decides.** Whether DNR v2 stage A can be released (the release gate, relative to
stock). Image V is also the reference for D3.

**Rollback.** `dnr-v2a` section 7.

**Splitting.** This is the longest session. It can be split between two images. The
recordings of the earlier images stay valid; start the second sitting with the drill
(stock S) and go on with the next image.

## T1: TFT, the first modified display image

**Prerequisites.** None. MAIN and DSP stock. `flash-tft` needs the maintainer's written
go-ahead and the preflight reports before any modified TFT image is flashed.

**Build.**

```sh
uv run ft991a build <stock-tft> patches/tft-waterfall/tft-waterfall.toml -o build/tft-waterfall-W
uv run ft991a build <stock-tft> patches/tft-waterfall/tft-waterfall.toml patches/tft-waterfall/bench-window.toml -o build/tft-waterfall-B
```

When WS8's PR #62 (the TFT side of `scope-frame`) has merged, `tft-waterfall` also uses
image A:

```sh
uv run ft991a build <stock-tft> patches/tft-waterfall/tft-waterfall.toml patches/tft-waterfall/bench-averaged.toml -o build/tft-waterfall-A
```

**Order.**

1. Drill: `flash-tft` with stock S (the first TFT flash of the project, so record every
   TFW message and the time), then `smoke-test`.
2. `tft-waterfall`, from its step 4.5.

**Decides.** Whether the TFT update path is safe for our images at all, and whether the
waterfall and trace can be released.

**Rollback.** `tft-waterfall` section 7. MAIN is stock, so the TFT bridge in MAIN is
known good.

**Timing note.** PR #62 changes image W (it then follows MAIN's frame bytes) and adds
image A. If T1 runs before #62 merges, the run is valid for that W, but `tft-waterfall`
and the W in F2 must be repeated with the new W. Running T1 after #62 merges saves a
session.

## T2: TFT, scope layout stage S1

**Prerequisites.** T1 passed (image LW contains `tft-waterfall`). MAIN and DSP stock.

**Build.**

```sh
uv run ft991a build <stock-tft> patches/scope-layout/scope-layout.toml -o build/scope-layout-L
uv run ft991a build <stock-tft> patches/scope-layout/scope-layout.toml patches/tft-waterfall/tft-waterfall.toml -o build/scope-layout-LW
```

Optional, bench only (`scope-layout` step 5.5). LT sets the `tft-waterfall` settings lock,
so it also works after PR #62 (see [Build exclusions](#build-exclusions)):

```sh
uv run ft991a build <stock-tft> patches/scope-layout/bench-trace.toml patches/tft-waterfall/tft-waterfall.toml -o build/scope-layout-LT
```

**Order.** Drill (`flash-tft` with S, `smoke-test`; skip it if T2 follows T1 on the same
day, PC, cable and radio), then `scope-layout`.

**Decides.** Whether S1's tap catching is harmless. It can run straight after T1 in the
same sitting.

**Rollback.** `scope-layout` section 7.

## M2: MAIN, transmit into a dummy load

**Prerequisites.** M1 passed: `cat-build-id` showed that new MAIN records are programmed.
DSP and TFT stock. Dummy load, wattmeter and spectrum analyser as in `tx-sanity`.

**Build.**

```sh
uv run ft991a build <stock-main> patches/menu-ext/menu-ext.toml patches/ext-tx/ext-tx-core.toml patches/ext-tx/ext-tx-menu.toml -o build/ext-tx-X
```

and, once WS8's PR #85 has merged:

```sh
uv run ft991a build <stock-main> patches/tx-status-bit/tx-status-bit.toml -o build/tx-status-bit-X
```

Both procedures call their image X. Keep the two build folders apart, as above.

**Order.**

1. Drill: `flash-main` with stock S, then `smoke-test`.
2. `tx-sanity` on S. This is the same-day stock baseline that both `ext-tx` (its step
   4.3) and `tx-status-bit` need.
3. `ext-tx` from its step 5.1, including `tx-sanity` on X (its step 5.7.3). After its
   step 5.3, run `cat-conformance` 5.2–5.3 on X (it checks `YX;` and that no stock answer
   changed; the stock recording from M1 holds if the settings are the same). It ends on
   stock.
4. `tx-status-bit` from its step 5.1 (if #85 has merged). It ends on stock.

**Decides.** The MAIN half of the extended-TX gate: off is stock, on is exactly the wide
tables, the confirmation step works, CAT cannot set it. **Not a release decision by
itself:** extended TX needs WS8's TFT indicator (issue #53), which has no procedure yet.
`tx-status-bit` decides whether the TX flag can be the base for scope-layout S3.

**Rollback.** `ext-tx` section 7 and `tx-status-bit` section 7 (stock S, item 154 left
OFF).

**Splitting.** The session can be split after `ext-tx`. A new sitting needs the drill
and, if on another day, a new `tx-sanity` baseline on S.

## F1, F2, F3: scope settings from MAIN to the TFT

`scope-frame` changes MAIN, then the TFT, then MAIN again. The plan runs it as three
one-chip stages, back to back on one day, so each stage changes one chip compared with a
state already proven:

| stage | starts from | changes | proven by |
|---|---|---|---|
| F1 | MAIN S, TFT S | MAIN to F | `scope-frame` step 5.1 |
| F2 | MAIN F, TFT S | TFT to W (proven with stock MAIN in T1) | `scope-frame` step 5.2 |
| F3 | MAIN F, TFT W | MAIN to D, then back to F | `scope-frame` steps 5.3–5.4 |

**Prerequisites.** M1 (new MAIN records are programmed) and T1 (image W works) passed;
WS8's PRs #69 and #62 merged, so W is the version that reads MAIN's frame bytes. DSP
stock.

**Build.**

```sh
uv run ft991a build <stock-main> patches/scope-frame/scope-frame.toml -o build/scope-frame-F
uv run ft991a build <stock-main> patches/scope-frame/scope-frame.toml patches/scope-frame/bench-defaults.toml -o build/scope-frame-D
uv run ft991a build <stock-tft> patches/tft-waterfall/tft-waterfall.toml -o build/tft-waterfall-W
```

**Order.** F1: MAIN drill (`flash-main` with S, `smoke-test`), photos (its step 4.4),
then step 5.1. F2: step 5.2. F3: steps 5.3 and 5.4.

**Decides.** Whether `scope-frame` can be released.

**Rollback.** `scope-frame` section 7: **MAIN first** (MAIN program mode needs no
working display), then the TFT to stock S with `flash-tft` section 7.

## E1, E2: the extended-TX label

`ext-tx-label` changes the TFT, then MAIN, as two one-chip stages:

| stage | starts from | changes | proven by |
|---|---|---|---|
| E1 | MAIN S, TFT S | TFT to L | `ext-tx-label` step 5.1 |
| E2 | MAIN S, TFT L | MAIN to X (WS7's extended-TX image, the version that sets frame byte 37 bit 5) | `ext-tx-label` steps 5.2–5.5 |

**Prerequisites.** T1 (the TFT path is safe for our images) and M2 (the MAIN side of
extended TX) passed; WS7's X sets frame byte 37 bit 5 (issue #53). DSP stock.

**Build.**

```sh
uv run ft991a build <stock-tft> patches/ext-tx-label/ext-tx-label.toml -o build/ext-tx-label-L
```

X is built as in `ext-tx` section 2.

**Decides.** Whether the label can be released; extended TX is released only with it
(`SAFETY.md`).

**Rollback.** `ext-tx-label` section 7: MAIN first, then the TFT.

## D3: DSP, DNR v2 stage B, phase 1

**Prerequisites.** D1 passed and logged (`dnr-v2b` refuses to start otherwise); D2 run
(image V and its recordings); WS2 issue #60 answered (maintainer decision); WS6's PR #93
merged. MAIN and TFT stock.

**Build.**

```sh
uv run ft991a build <stock-dsp> patches/dnr-v2a/dnr-v2a.toml -o build/dnr-v2b-V
uv run ft991a build <stock-dsp> patches/dnr-v2b/dnr-v2b-noborrow.toml patches/dnr-v2a/dnr-v2a-params.toml -o build/dnr-v2b-B
```

**Order.** Drill (`flash-dsp` with S, `smoke-test`), then `dnr-v2b` sections 4 to 5.6:
S and V references, image B, rollback.

**Decides.** Whether B is safe and correct with MAIN stock: the grown record, the free
RAM, the cycle load, the unchanged LMS path and WS5's DNF on the radio.

**Rollback.** `dnr-v2b` section 7.

## M3 and D4: DNR v2 stage B, phase 2

Two sessions, in the order the maintainer decided (`dnr-v2b` step 5.7).

**M3 (MAIN only).** WS7's MAIN image M (menu items 160–162 and the new MAIN→DSP IDs,
PR #94) with the stock DSP, proven alone by `menu-dsp` (the procedure `dnr-v2b` step 5.7
calls "WS7's procedure"):

```sh
uv run ft991a build <stock-main> patches/menu-ext/menu-ext.toml patches/menu-dsp/menu-dsp.toml -o build/menu-dsp-M
```

Drill, M, `smoke-test`, `menu-dsp`, then `dnr-v2b` step 5.7 session 1. Leave M in the
radio.

**D4 (DSP only).** Image B (built as in D3) under the proven M: `dnr-v2b` step 5.7
session 2. Step 9 also needs the canary image C (bench only):

```sh
uv run ft991a build <stock-dsp> patches/dnr-v2b/dnr-v2b-canary.toml patches/dnr-v2a/dnr-v2a-params.toml -o build/dnr-v2b-C
```

M3 lists `dnr-v2b` only in its text, not as a session procedure: the procedure's header
targets the DSP, and its MAIN-only check in step 5.7 session 1 runs straight after
`menu-dsp`.

**Rollback.** DSP to stock S first (`flash-dsp` section 7), then MAIN to stock S
(`flash-main` section 7).

## K1: MAIN, tap-to-toggle tiles

**Prerequisites.** M1 passed (`cat-build-id`: new MAIN records are programmed) and M2 run
(`tx-sanity` baseline). **Blocked:** the procedure needs a TFT image T that sends touch
codes 5–9 (the New layout, or a bench overlay WS8 will supply). Neither exists yet; T
gets its own TFT session with stock MAIN first, and stays in the radio for K1. DSP stock.
Dummy load and wattmeter as in `tx-sanity`.

**Build.**

```sh
uv run ft991a build <stock-main> patches/tile-keys/tile-keys.toml -o build/tile-keys-K
```

**Order.** Drill (`flash-main` with S, `smoke-test`), then `tile-keys` from its step 5.1
(S under T, and the panel tune control), K, and its rollback.

**Decides.** Whether `tile-keys` can be released: the taps toggle the right functions and
no hold or slide on the TUNER tile ever tunes.

**Rollback.** `tile-keys` section 7 (MAIN to S; the TFT stays at T).

## BM to BD2: the release bundles

A user installs one image per chip, so a release ships combined products
(`release/products.toml`). Each part has passed its own session first; these sessions
check the combination, and leave the radio with the bundles a user would have. The
release gate needs each bundle's log as well as its parts' logs.

**Release 1** does not wait for DNR v2 stage B: `main-bundle` (scope spans, vendor `YI`,
the empty menu extension) is ready after M1 and BM, `dsp-bundle` (DNR v2a) after D1, D2
and BD, and `tft-bundle` after T1 and BT.

```sh
uv run ft991a build <stock-main> patches/menu-ext/menu-ext.toml patches/scope-spans/scope-spans.toml patches/cat-build-id/cat-build-id.toml -o build/bundle-MB
uv run ft991a build <stock-dsp> patches/dnr-v2a/dnr-v2a.toml -o build/bundle-DV
uv run ft991a build <stock-tft> patches/tft-waterfall/tft-waterfall.toml -o build/bundle-TB
```

**BM (MAIN only).** DSP and TFT stock. Drill, MB, `smoke-test`, `bundle-main` (with
`cat-conformance` 5.2–5.3), `tx-sanity` on MB. Leave MB in the radio.

**BD (DSP only).** Under MB. Drill with stock S through MB, DV, `smoke-test`,
`bundle-dsp`, `tx-sanity`. Leave DV in the radio.

**BT (TFT only).** Under MB and DV. Drill, TB, `smoke-test`, `bundle-tft`.

**Release 2** adds DNR v2 stage B: `main-bundle-dnr` (MB plus the menu items 160–162) and
`dsp-bundle-wiener`, which need each other, after D3, M3, D4, BM2 and BD2. Start from the
release-1 radio, or roll TFT and DSP back to stock first.

```sh
uv run ft991a build <stock-main> patches/menu-ext/menu-ext.toml patches/scope-spans/scope-spans.toml patches/cat-build-id/cat-build-id.toml patches/menu-dsp/menu-dsp.toml -o build/bundle-MB2
uv run ft991a build <stock-dsp> patches/dnr-v2b/dnr-v2b-noborrow.toml patches/dnr-v2a/dnr-v2a-params.toml -o build/bundle-DB
```

**BM2 (MAIN only).** DSP and TFT stock. Drill, MB2, `smoke-test`, `bundle-main-dnr`,
`tx-sanity`. Leave MB2 in the radio.

**BD2 (DSP only).** Under MB2. Drill through MB2, DB, `smoke-test`, `bundle-dsp-wiener`,
`tx-sanity`.

**Rollback.** TFT, then DSP, then MAIN, each to stock (`flash-tft`, `flash-dsp`,
`flash-main` section 7). If a DSP or TFT rollback fails through a MAIN bundle, roll MAIN
back first.

## P1 and P2: WS10 performance

**P1 (DSP).** Prerequisites: D1 passed and logged (the DSP update path is known good).
MAIN and TFT stock. None of these images adds or grows a `.dat` record: each is the stock
size.

```sh
uv run ft991a build <stock-dsp> patches/perf-lms/perf-lms.toml -o build-L
uv run ft991a build <stock-dsp> patches/perf-idle/perf-idle.toml -o build-I
uv run ft991a build <stock-dsp> patches/perf-idle/perf-idle.toml patches/perf-lms/perf-lms.toml -o build-IL
uv run ft991a build <stock-dsp> patches/perf-lms/perf-lms-dnroff.toml -o build-D
uv run ft991a build <stock-dsp> patches/perf-idle/perf-idle.toml patches/perf-lms/perf-lms-dnroff.toml -o build-ID
```

Order: drill with stock S, `smoke-test`, then `perf-dsp` images L, I, IL, D, ID. D and ID
are near-identical, so the DNR OFF→ON toggles of `perf-dsp` step 5.3 matter most there.
Decides whether each set can be released. Rollback: `perf-dsp` section 7. `tx-sanity`
with each passing image runs in a later DSP sitting.

**P2 (MAIN).** Nothing is flashed but the drill: `perf-main-pass-time` is passive (logic
analyser on the links, no CAT) on the stock radio. It can run in any MAIN sitting, for
example straight after M1's drill. Decides whether further MAIN or TFT pass-time work is
worth doing (its section 8).

## Build exclusions

`ft991a build` refuses overlapping patch sets, so a forbidden combination cannot reach a
radio by accident. These are the combinations the procedures depend on:

| never together | why |
|---|---|
| `dsp-noop-hook.toml`, `dnr-v2a.toml`, `dnr-v2b.toml` (any two) | all three retarget the same DNR call site. `dnr-v2b` is built with `dnr-v2a-params.toml` (the parameter rows only), which is allowed |
| `scope-layout/bench-trace.toml` with `scope-layout.toml` | bench-trace is built *instead of* `scope-layout.toml` |
| `scope-layout/bench-trace.toml` with `tft-waterfall/bench-window.toml` or `bench-averaged.toml` | all three write the `tft-waterfall` settings block (bench-trace sets its lock, byte 3, so the frame-0x21 refresh of #62 never overwrites the tap counter) |
| `tft-waterfall/bench-window.toml` with `bench-averaged.toml` | one bench overlay at a time, each with `tft-waterfall.toml` |
| `perf-lms/perf-lms.toml` with `perf-lms-dnroff.toml` | both replace `lms()`; D is built *instead of* L |

Not for release, ever: the third-party reference T and the parameters-only P
(`dnr-v2a`), the no-op hook N, B of `dnr-v2b` until its gate, the bench overlays
(`bench-window`, `bench-averaged`, `bench-trace`, `bench-defaults`).

## Waiting for a merge

Procedures this plan already schedules whose files are not on `integration` yet. When one
merges, remove its row.

None: `tx-status-bit` (#85), `scope-frame` (#69) and `dnr-v2b` (#93) have merged.

## Not scheduled yet

- **Items 158 and 159** (`menu-display`, PR #86): no bench procedure yet.
- **Scope-layout stages S2 and later**: their procedures come with their images.
