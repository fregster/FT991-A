# Bench plan: one round, three configurations

The maintainer runs **one test round** with the radio in three configurations, in this
order:

| config | what is in the radio | checklists |
|---|---|---|
| **A** | stock, all three chips: the baseline every later result compares with | [`round-a-stock`](round-a-stock.md) |
| **B** | release 1: `main-bundle`, `dsp-bundle`, `tft-bundle` | [`round-b-main`](round-b-main.md), [`round-b-dsp`](round-b-dsp.md), [`round-b-tft`](round-b-tft.md) |
| **C** | final: every planned feature, one image per chip (`main-final`, `dsp-final`, `tft-final`) | [`round-c-tft`](round-c-tft.md), [`round-c-dsp`](round-c-dsp.md), [`round-c-main`](round-c-main.md) |

There is one session per configuration per chip, and **one checklist per image**. Each
checklist merges the checks of every feature procedure it lists under "Covers"; the
maintainer works from the checklist alone. The feature procedures (`scope-spans`,
`dnr-v2a`, `ext-tx`, …) stay as the reference for why each check exists, but are not run
on their own any more. This plan never copies an expected SHA-256: check every image
against section 2 of its checklist.

Evidence from before this plan (the D1 sign-off, the M1 and T1 flashes) counts as smoke
evidence only. `round-a-stock` records it; it replaces no check.

`tests/test_bench_plan.py` checks this file: each configuration has one session per chip,
in the order A, B, C; each session flashes one chip and runs its checklist; sessions
come after the sessions they need; every procedure is scheduled or covered by a
checklist; and every `ft991a build` command below matches a checklist's section 2.

## Rules the plan follows

- **One chip per session.** A session changes only MAIN, only DSP or only TFT.
- **Prove the rollback first.** Round A is a stock-to-stock reflash of every chip, with
  `smoke-test`. It holds for the whole round on the same PC, cable and radio; if the round
  is interrupted for days, or anything in that path changes, repeat that chip's stock
  reflash before its next image.
- **As few reflashes as possible.** Each chip is flashed once per configuration and
  stays in the radio for the next session: 9 flashes for the whole round, plus the final
  rollback if the maintainer wants the radio back on stock. No stock flash between B and C.
- **MAIN is the update bridge.** DSP and TFT updates go through MAIN. In B, MAIN goes
  first (MB is proven before it carries the other two updates). In C, MAIN goes **last**:
  the final TFT and DSP are proven under the release-1 MAIN, and the final MAIN, with
  extended TX, only goes in once the TFT that shows the extended-TX indicator is in the
  radio (`SAFETY.md`).
- **`smoke-test` after every flash**, and `tx-sanity` into the dummy load after every MAIN
  or DSP image. Transmit only into the dummy load, never with the signal generator
  connected.
- **TFT checks that need the transmit flag run with the final MAIN.** `scope-layout` 5.9
  (Classic states 1–5 in transmit) needs `tx-status-bit`, which only MF has, and a passing
  `tx-sanity`. It is therefore the last transmit step of C-M (`round-c-main` 5.7), not part
  of C-T.
- **A stop ends the session.** Roll back that chip (TFT, then DSP, then MAIN, as each
  checklist's section 7 says), log it, and do not go on until the cause is understood.

## Sessions

| Session | Chip | Procedures | After | Decides | Estimate |
|---|---|---|---|---|---|
| A-M | MAIN | `flash-main`, `smoke-test`, `cat-conformance`, `tx-sanity`, `rx-state-bits`, `round-a-stock` | none | MAIN rollback path; stock CAT, menu and transmit references | 2.5 h |
| A-D | DSP | `flash-dsp`, `smoke-test`, `round-a-stock` | A-M | DSP rollback path; stock audio recordings | 2.5 h |
| A-T | TFT | `flash-tft`, `smoke-test`, `round-a-stock` | A-D | TFT rollback path; stock display photos and sweep counts | 1.5 h |
| B-M | MAIN | `flash-main`, `smoke-test`, `cat-conformance`, `tx-sanity`, `round-b-main` | A-T | `main-bundle` can be released | 3 h |
| B-D | DSP | `flash-dsp`, `smoke-test`, `tx-sanity`, `round-b-dsp` | B-M | `dsp-bundle` can be released | 4 h |
| B-T | TFT | `flash-tft`, `smoke-test`, `round-b-tft` | B-D | `tft-bundle` can be released; release 1 works as a whole | 2 h |
| C-T | TFT | `flash-tft`, `smoke-test`, `round-c-tft` | B-T | `tft-final` is safe under the release-1 MAIN and DSP | 2 h |
| C-D | DSP | `flash-dsp`, `smoke-test`, `tx-sanity`, `round-c-dsp` | C-T, P1 | `dsp-final` is safe and correct on the LMS path | 3.5 h |
| C-M | MAIN | `flash-main`, `smoke-test`, `cat-conformance`, `tx-sanity`, `rx-state-bits`, `round-c-main` | C-D | `main-final` can be released, and the three final images work together, including the TFT in transmit (`scope-layout` 5.9) | 5 h |

```
A-M ──► A-D ──► A-T ──► B-M ──► B-D ──► B-T ──► C-T ──► C-D ──► C-M
stock                   release 1               final (TFT first, MAIN last)
```

Round C waits until the final images are complete ([Final products](#final-products)).
Release 1 does not wait for it: it can ship once A and B have passed.

## Performance sessions (outside the round)

WS10's performance sets are measured on their own images, not in the round. Each session
uses the round's drill and rollback, with the other two chips stock, and neither changes
a round image.

| Session | Chip | Procedures | After | Decides | Estimate |
|---|---|---|---|---|---|
| P1 | DSP | `flash-dsp`, `smoke-test`, `perf-dsp` | A-D | WS10: the DSP performance sets (L `perf-lms`, I `perf-idle`, IL, D `perf-lms-dnroff`, ID) sound like stock, lose no link bytes, and I/IL lower supply current; then `tx-sanity` once per passing image, in a later DSP sitting | 6 h |
| P2 | MAIN | `flash-main`, `smoke-test`, `perf-main-pass-time` | none | WS10: the MAIN super-loop pass time on stock, measured passively on the DSP and TFT links; whether MAIN or TFT pass-time work is worth doing | 2.5 h |
| P3 | TFT | `flash-tft`, `smoke-test`, `perf-tft-paint` | B-T | WS10: the faster scope painters (P `perf-tft-paint`, PW with `tft-waterfall`) draw as stock and as W, and the sweep rate does not drop | 2 h |
| B0 | MAIN | `flash-main`, `smoke-test`, `swr-scale` | A-M | SWR plan B0: what `RM6` means in true SWR, PO at 5 W and settling, on the stock radio; the scale the SWR scan and SWR PROTECT depend on | 3 h |
| SP | MAIN | `flash-main`, `smoke-test`, `swr-protect`, `tx-sanity` | A-M | WS7 D7.7: SWR PROTECT (image P) caps, trips, holds during a tune and is stock when OFF; B-F0.1 and B-F0.3 | 3 h |

- **P1 (DSP).** It needs A-D passed and logged, so the DSP rollback path is proven. MAIN
  and TFT are stock. None of these images adds or grows a `.dat` record: each is the stock
  size. The build commands and pins are in `perf-dsp` section 2.
  - Order: drill with stock S, `smoke-test`, then `perf-dsp` with images L, I, IL, D and
    ID. D and ID are nearly identical, so the DNR OFF→ON toggles of `perf-dsp` step 5.3
    matter most there.
  - Rollback: `perf-dsp` section 7.
  - It waits for #181 (D and ID) and #182 (I with the IER.NMIE check) to merge.
  - **Gate:** `dsp-final` carries `perf-lms` and `perf-idle`, so P1 must pass (images L, I
    and IL) before C-D flashes DF.
- **B0 (MAIN, stock).** Not a performance session: it waits here until the SWR plan adds
  round D (when SWR PROTECT's bench is ready). Nothing is flashed; `flash-main` is A-M's
  stock drill, which still holds. It transmits at 5 W AM only, into the dummy load and the
  100, 150 and 300 Ω resistive loads, with the `swr-scan` tool and a serial terminal.
- **SP (MAIN).** Runs after B0 has passed, because its expected caps use B0's SWR scale
  (`swr-protect` needs `swr-scale` first). It flashes image P (`swr-protect` section 2),
  transmits only into the dummy load and the resistive loads, and rolls back to stock.
  SWR PROTECT joins `main-final` only after SP passes (ADR 0013).
- **P2 (MAIN).** Nothing is flashed except the drill. `perf-main-pass-time` is passive:
  a logic analyser on the links, no CAT, on the stock radio. It can run in any MAIN
  sitting with stock MAIN, for example straight after A-M's drill.
- **P3 (TFT).** It needs B-T passed, so the TFT rollback path and W are proven. MAIN and
  DSP are stock. Images and pins are in `perf-tft-paint` section 2. No round image
  carries `perf-tft-paint` (tft-final reaches WS8's painter instead), so P3 gates no
  round session.

## Before the round

At the desk, no radio. Install the tools (`uv sync`), put the official stock files and
updaters in one folder, and check them:

```sh
uv run ft991a identify <stock-main> <stock-dsp> <stock-tft>
```

Each must be named as the stock V02.07, V01.12 and V02.00 file. Check the updaters'
SHA-256 against the checklists. Then build every image of the configuration (commands
below) and, for each image:

- compare the hash `ft991a build` prints with the checklist's section 2;
- MAIN and DSP: `uv run ft991a verify <image>` must pass;
- every image: `uv run ft991a preflight <image> --stock <stock> --manifest <dir>/manifest.json <patch sets>`,
  and keep the report for the log.

A hash mismatch is a stop condition: do not flash, report it.

Release 1 (configuration B):

```sh
uv run ft991a build <stock-main> patches/menu-ext/menu-ext.toml patches/scope-spans/scope-spans.toml patches/cat-build-id/cat-build-id.toml -o build/B-MB
uv run ft991a build <stock-dsp> patches/dnr-v2a/dnr-v2a.toml -o build/B-DV
uv run ft991a build <stock-tft> patches/tft-waterfall/tft-waterfall.toml -o build/B-TB
```

Final (configuration C), with the parts merged so far:

```sh
uv run ft991a build <stock-tft> patches/tft-waterfall/tft-waterfall.toml patches/scope-layout/scope-layout.toml patches/scope-layout/scope-layout-s2.toml patches/ext-tx-label/ext-tx-label.toml patches/scope-layout/new-layout.toml -o build/C-TF
uv run ft991a build <stock-dsp> patches/dnr-v2b/dnr-v2b-nlms.toml patches/dnr-v2a/dnr-v2a-params.toml patches/perf-idle/perf-idle.toml patches/perf-lms/perf-lms.toml patches/dnr-guard/dnr-guard.toml -o build/C-DF
uv run ft991a build <stock-main> patches/menu-ext/menu-ext.toml patches/scope-spans/scope-spans.toml patches/cat-build-id/cat-build-id.toml patches/menu-dsp/menu-dsp.toml patches/scope-frame/scope-frame.toml patches/menu-display/menu-display.toml patches/ext-tx/ext-tx-core.toml patches/ext-tx/ext-tx-menu.toml patches/tx-status-bit/tx-status-bit.toml patches/tile-keys/tile-keys.toml patches/po-in-tx/po-in-tx.toml patches/menu-waterfall/menu-waterfall.toml patches/rx-state-bits/rx-state-bits.toml patches/cat-ext/cat-ext.toml patches/cat-dnr/cat-dnr.toml -o build/C-MF
```

## Final products

`release/products.toml` lists `main-final`, `dsp-final` and `tft-final`, each pinned to
the image built from the parts merged so far. As each part below lands, its owner (or
WS9) adds its patch set to the product, re-pins `output_sha256` from the golden test, and
updates section 2 of the round-C checklist and the build command above in the same pull
request. Round C runs when this table is empty, or when the maintainer decides to run it
with what has landed (the checklists mark the steps of a missing part "not in image").

## Parts still to land

| part | chip | PR |
|---|---|---|
| New-layout status line and its badges (WS8 PR 3a); the meter and VFO-A digits are in TF (#215), checked in C-T 5.5 and C-M 5.8 | TFT | #219 |
| New-layout painter (WS8 PR 3b), including the tiles that send touch codes 5–9; these unblock the `tile-keys` steps in C-M 5.5 | TFT | none yet |
| APF | DSP | none yet |

## Build exclusions

`ft991a build` refuses overlapping patch sets, so a forbidden combination cannot reach a
radio by accident. These are the combinations the parts depend on:

| never together | why |
|---|---|
| `dsp-noop-hook.toml`, `dnr-v2a.toml`, `dnr-v2b*.toml` (any two) | all retarget the same DNR call site. `dnr-v2b` is built with `dnr-v2a-params.toml` (the parameter rows only), which is allowed |
| `scope-layout/bench-trace.toml` with `scope-layout.toml` | bench-trace is built *instead of* `scope-layout.toml` |
| `scope-layout/bench-trace.toml` with `tft-waterfall/bench-window.toml` or `bench-averaged.toml` | all three write the `tft-waterfall` settings block |
| `tft-waterfall/bench-window.toml` with `bench-averaged.toml` | one bench overlay at a time |
| `perf-lms/perf-lms.toml` with `perf-lms-dnroff.toml` | both replace `lms()`; D is built *instead of* L |

Not in the round, and not for release: the no-op hook N (`dsp-noop-hook`; D1's sign-off
is smoke evidence), the canary image C and the borrow layout of `dnr-v2b`, the third-party
reference T and the parameters-only P (`dnr-v2a`), the bench overlays (`bench-window`,
`bench-averaged`, `bench-trace`, `bench-defaults`).
