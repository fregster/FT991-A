"""Generate the bench-round checklists, ``docs/bench/round-*.md`` (``docs/bench/PLAN.md``).

The round is one stock baseline (A) and two configurations (B, release 1; C, final), one
checklist per image. This script holds the text of every checklist. Two parts come from
elsewhere, so they cannot drift:

- the safety blocks, verbatim from ``docs/bench/TEMPLATE.md``;
- each image's build command and expected SHA-256, from its product in
  ``release/products.toml``.

Run it from anywhere::

    uv run python tools/bench/gen_rounds.py          # rewrite docs/bench/round-*.md
    uv run python tools/bench/gen_rounds.py --check  # exit 1 if a checklist is stale

``tests/test_gen_rounds.py`` fails when a committed checklist differs from this output, so
edit the text here (or the product) and regenerate; never edit ``round-*.md`` by hand.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

from ft991a import release

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

ROOT: Final = Path(__file__).resolve().parents[2]
BENCH: Final = Path("docs/bench")
TEMPLATE: Final = BENCH / "TEMPLATE.md"
PRODUCTS: Final = Path("release/products.toml")

STOCK: Final = {
    "MAIN": ("AH067_V0207.SFL", "17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd"),
    "DSP": ("AH067_V0112.dat", "56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5"),
    "TFT": (
        "TFT_AH067M_V02-00.bin",
        "7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4",
    ),
}
UPDATER: Final = {
    "MAIN": "`YFSW024.exe`, SHA-256\n"
    "`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`",
    "DSP": "`FW-DSP.exe` 2.1.0.3, SHA-256\n"
    "`07ca8d4d1627548dab2d66aa7f0e1f138a8dacdaac030fad42d8856a330c6a95`",
    "TFT": "`TFW.exe` V02.00, SHA-256\n"
    "`56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a` (needs .NET Framework 3.5)",
}
FLASH: Final = {"MAIN": "flash-main", "DSP": "flash-dsp", "TFT": "flash-tft"}

INTRO: Final = """Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

One checklist of the single bench round (`docs/bench/PLAN.md`): configuration {config},
{chip_text}. It merges the checks of every feature procedure listed under "Covers", so
this page is all you work from for this image. The feature procedures stay as the
reference for why each check exists; their own steps are not run separately.

Covers: {covers}.
"""

RECEIVE_AND_TRANSMIT: Final = (
    "**Receive and transmit.** Transmit only in the steps that say so, into the dummy "
    "load, and never with the signal generator connected. Swap the generator for the "
    "dummy load and back with the radio in receive and TX power at minimum."
)

TX_SANITY: Final = """### Transmit sanity (`tx-sanity` on {image})

Into the dummy load only, at the points and settings of `tx-sanity` section 3, compared
with the stock numbers from round A (`round-a-stock` 5.1 step 4).

1. Output power at each point. **Expect:** within ±10 % of stock (±1 W at 5 W).
2. ALC on a steady carrier. **Expect:** the same reading as stock (±1 segment, or ±10
   counts on `RM4;`).
3. Spectral purity on the analyser. **Expect:** no harmonic or spur more than 3 dB worse
   than stock, and every one within the limits in `tx-sanity` 5.3.
4. Transmit limits (MAIN changed): key at the out-of-band points of `tx-sanity` 5.4.
   **Expect:** refused, exactly as stock. If the radio transmits there, unkey at once; it
   is a stop condition.
   **Record:** the four tables of `tx-sanity` section 8, for this image.
"""

SMOKE: Final = """1. Flash **{img}** with `{flash}` (its section 5), power-cycle, then run `smoke-test`.
   **Expect:** normal start-up; the version screen shows MAIN V02.07, DSP V01.12 and TFT
   V02.00 (our images keep the version strings); `smoke-test` passes.
   **Record:** boots yes/no; `smoke-test` result; the SHA-256 of the file flashed.
"""

STOPS_COMMON: Final = """- the radio does not boot, the display stays blank or freezes, or it restarts by itself;
- a hash in section 2 does not match;
- any check gives a result other than its **Expect** and you cannot explain it from the
  check's own notes;
- an updater write fails or stalls (follow the chip's `flash-*` procedure, section 6);"""

ROLLBACK: Final = """Roll back in the order TFT, DSP, MAIN, each to its stock file with its `flash-*`
procedure (section 7), and run `smoke-test` after each. MAIN is the update bridge for the
other two, so it goes last. If a DSP or TFT update fails through a modified MAIN, flash
MAIN to stock first and retry. The radio is back to stock when the version screen and
`cat-conformance` 5.2–5.3 against `stock.json` show no difference.
"""

SETUP_AS_ROUND_A: Final = """
## 3. Equipment and setup

As `round-a-stock` section 3: the same radio, supply, PC, recorder level, generator,
dummy load, analyser and fixed settings, so every result compares with round A.

## 4. Before you start

1. `round-a-stock` has passed on this PC, cable and radio: it **proved the rollback with
   stock first** for every chip. If the bench day was interrupted since, repeat that
   chip's stock-to-stock reflash and `smoke-test` before this image.
2. Check the SHA-256 of the image and of the updater against section 2. A mismatch is a
   stop condition.
"""


#: Whether a session transmits (into the dummy load), for ``Session.tx``.
TRANSMIT: Final = True
RECEIVE_ONLY: Final = False


@dataclass(frozen=True)
class Image:
    """An image a session flashes: its label, chip, a summary, and its release product."""

    label: str
    chip: str
    what: str
    product: str


@dataclass(frozen=True)
class Session:
    """One round-B or round-C session: one chip, one image, one checklist."""

    ident: str
    title: str
    chip: str
    image: Image
    needs: str
    covers: str
    config: str
    chip_text: str
    tx: bool
    purpose: str
    before: str
    steps: str
    stops: str
    log_rows: Sequence[str]
    others: str
    pending: str = ""
    after_tx: str = ""


MB: Final = Image(
    "MB", "MAIN", "release 1: menu extension, scope spans, vendor `YI`", "main-bundle"
)
DV: Final = Image("DV", "DSP", "release 1: DNR v2 stage A", "dsp-bundle")
TB: Final = Image("TB", "TFT", "release 1: 64-step waterfall, window and trace", "tft-bundle")
MF: Final = Image(
    "MF",
    "MAIN",
    "final: release 1 plus DNR menus 160–162, scope settings to the TFT, display menus "
    "158–159, extended TX (item 154), TX flag, New-layout tile keys, PO in TX, waterfall "
    "menus 155–157, AGC/NB/DNR state bits, vendor CAT YN/YL",
    "main-final",
)
DF: Final = Image(
    "DF",
    "DSP",
    "final: DNR v2 stage B (under AUTO, Wiener for voice and NLMS for CW and data) with the "
    "v2a parameter rows, the bit-identical LMS kernel and the idle wait",
    "dsp-final",
)
TF: Final = Image(
    "TF",
    "TFT",
    "final: release 1 plus the scope-tap layout engine (S1), the layout engine S2 (tap "
    "cycle: state 1 → state 2 Compact → states 3, 4 → state 5 SPECTRUM ONLY) and the EXT TX "
    "header label",
    "tft-final",
)

A_COVERS = (
    "`cat-conformance` (5.1), `tx-sanity` (stock numbers), `ext-tx` (5.1, 5.2), `tx-status-bit` (5.1), `po-in-tx` (5.1), `rx-state-bits` (5.1), "
    "`scope-spans` (stock reference), `tft-waterfall` and `scope-layout` (stock photos), `dnr-v2a` and "
    "`dnr-v2b` (S recordings), `dsp-noop-hook` (S reference)"
)

A_PURPOSE = """
## 1. Purpose

Prove the rollback path of every chip (a stock-to-stock reflash of each, the template's
"prove the rollback with stock first") and record every stock reference that rounds B and
C compare against: CAT answers, transmit numbers, audio recordings and scope photos. It
decides nothing about our images; a stop here means the bench path, not our code, is the
problem.

## 2. Images under test

Stock only.

"""

A_BODY = """
## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to a Windows PC with the FT-991A driver.
- 50 Ω dummy load rated for at least 100 W, in-line wattmeter, spectrum analyser through
  a power attenuator (as in `tx-sanity` section 3).
- Signal generator with a step attenuator and the TX protection above: unmodulated
  carrier, settable from −130 to −13 dBm.
- Audio recorder on the radio's USB audio output: 48 kHz, 16-bit, mono, PC input level
  fixed for the whole round (every configuration).
- A camera or screenshot method for the display; a video for the transmit steps.
- The CAT client (`uv run python -m ft991a.cat`) on the Enhanced COM port.
- Settings held fixed for the whole round, written into the log once:

  | setting | value |
  |---|---|
  | receive tests | USB, 14.200 MHz, generator at 14.2010 MHz (1 kHz tone) |
  | IF width, shift | 2400 Hz, centre |
  | AGC | FAST |
  | RF gain, IPO, ATT | max, IPO on (AMP off), ATT off |
  | NB, NOTCH, CONTOUR, APF | off |
  | AF gain; USB audio output level (menu) | low, fixed; fixed, value recorded |
  | scope | menu 115 SPECTRUM (WATER FALL where a step says), span 100 kHz, continuous sweep |

## 4. Before you start

1. Read the official update guide for each chip (`FT-991A_Firmware_Ver_Up_Manual_ENG_2405-C.pdf`)
   and the `flash-main`, `flash-dsp` and `flash-tft` procedures.
2. Check the SHA-256 of the three stock files and the three updaters against section 2.
3. **A MAIN update ends with a reset** that clears memories and settings: save them first.
4. The **rollback is proven with stock first** in this very round: each session below is a
   stock-to-stock reflash of its chip followed by `smoke-test`. Do not flash any modified
   image in round B or C on a PC, cable or radio whose stock reflash has not passed here.
5. Evidence from before the round (the D1 sign-off, the M1 and T1 flashes) counts as smoke
   evidence only: note it in the log; it does not replace any check below.

## 5. Steps

### 5.1 Session A-M (MAIN)

1. Flash **S-MAIN** with `flash-main` (stock to stock), do the reset, run `smoke-test`.
   **Expect:** passes. **Record:** updater messages and time taken.
2. `cat-conformance` 5.1: record `stock.json` and `stock-2.json` and diff them.
   **Expect:** `fail 0`; `denied 2`; `skipped 5` (`YI;`, `YL;`, `YN;`, `YS;`, `YX;`); `0 difference(s)`.
3. Menu: go to item 153 and turn one step clockwise. **Expect:** item 001. `EX153;`
   answers with its value; `EX154;` answers `?;`. Menu 116 turned down stops at 50 kHz.
4. `tx-sanity` on S-MAIN (dummy load): the stock numbers for power, ALC, spectral purity
   and the transmit limits. These are the references for rounds B and C.
5. `ext-tx` 5.2: the stock transmit reference at each of its test points (5 W, at most
   2 s each, dummy load). **Record:** transmits or refused, per point.
6. `tx-status-bit` 5.1 and `po-in-tx` 5.1: the reference video of the display through a
   10 s CW carrier into the dummy load, stepping the meter selection (PO, ALC, SWR, VDD)
   while it runs, then
   10 s SSB with PTT and no audio while the output power is turned up and down, then a
   10 s carrier at about 20 W. Note the VFO-A digits throughout. Then a short video of
   the meter on a steady received signal (the `new-layout` 4.4 reference).
7. AGC, NB and DNR reference (receive only; `rx-state-bits` 5.1): video of the display
   while AGC steps through every setting, NB and DNR go off and on (also from the SWAP soft
   keys), and the mode goes to CW, AM and FM and back to USB. Note the soft keys, the
   MULTI-knob label, the icon band and the clock.

### 5.2 Session A-D (DSP)

Generator on the antenna socket, dummy load off. Name every recording `S-<what>.wav`.

1. Flash **S-DSP** with `flash-dsp` (stock to stock), power-cycle, run `smoke-test`.
2. DNR off: 10 s with 50 Ω (`S-off-noise`), 10 s with the tone at −107 dBm (`S-off-tone`).
3. Weak tone: set the generator once so the tone is just audible with DNR off (about
   −120 dBm); note the level; it is used in every configuration. DNR on at levels 1–15,
   10 s each (`S-L<nn>-weak`).
4. Strong tone: levels 1, 5, 8, 12, 15 at −33 dBm for 20 s, then −13 dBm for 10 s, then
   back to −120 dBm (`S-L<nn>-strong`). **Record:** howl, growing tone or slow recovery.
5. Fade-in: level 5, DNR off → on (`S-fade`); level 12 likewise (`S-fast`).
   **Record:** settling time.
6. DNF: DNR off, tone at −90 dBm; DNF off 3 s, then on for 10 s (`S-dnf-tone`); sweep the
   tone 500 Hz → 2.5 kHz over 20 s with DNF on (`S-dnf-sweep`); generator off with DNF on
   (`S-dnf-noise`).
7. Long run: CW, DNR level 8, DNF on, weak tone, 30 minutes; record the last 10 s
   (`S-long`). **Expect:** no change.

### 5.3 Session A-T (TFT)

1. Flash **S-TFT** with `flash-tft` (stock to stock), power off and on, run `smoke-test`.
   **Record:** every TFW message and the time taken.
2. Carrier at S9 (−73 dBm) at the scope centre. Photograph SPECTRUM and WATER FALL at
   100 kHz and 1000 kHz, and the main screen, the menu screen and one pop-up.
3. Count the sweeps over 30 s in SPECTRUM at 100 kHz and at 1000 kHz.
4. Tap the scope area once, twice quickly, and hold for 2 s. **Record:** what stock does
   (the reference for the layout taps in round C).

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

"""

A_TAIL = """
- a stock-to-stock reflash fails: the bench path is not safe for any modified image.

## 7. Rollback

Nothing to roll back: every image in this round is stock. If a stock reflash failed part
way, follow that chip's `flash-*` procedure, section 7.

## 8. Results log

"""

A_LOG = (
    "pre-round evidence (D1 sign-off, M1 and T1 flashes): smoke only",
    "SHA-256 of the three stock files and updaters",
    "5.1 MAIN drill; `cat-conformance` summary and `stock.json` SHA-256; menu; `tx-sanity` tables; `ext-tx` points; TX and PO video; AGC/NB/DNR video",
    "5.2 DSP drill; weak-tone level used; recordings",
    "5.3 TFT drill; photos; sweeps per 30 s at 100 and 1000 kHz; tap behaviour",
)

PENDING_C = """**Pins.** Round C runs when the final images are complete. The pins above are today's
"final" from the parts merged so far; `PLAN.md` ("Final products") lists the parts still to
land, and this table and `release/products.toml` are updated as each one lands. Checks for
a part that has not landed are marked *(when … lands)*: skip them and write "not in image"
in the log."""

#: The TF image the preview bench flashed, retired after it locked the display (WS8).
RETIRED_TF = """**Do not flash the earlier TF**
(`040aee77b6cf21bf4fcacf333981bbe762bd7e01463fae2a6fdda27ea5fc6cc5`): it locked the display
on a scope tap and under menu 159 = NEW. The pin above is the image with that fixed
(`analysis/tft/layout_state2.md` §23); its build command is unchanged."""

SESSIONS = (
    Session(
        "round-b-main",
        "bench round, configuration B (release 1): MAIN",
        "MAIN",
        MB,
        "`round-a-stock`",
        "`cat-build-id`, `scope-spans`, `cat-conformance` (5.2–5.3), `tx-sanity`, the empty menu extension (`ext-tx` 5.3 steps 2–4 without item 154)",
        "B (release 1)",
        "session B-M",
        TRANSMIT,
        "Decide whether the release-1 MAIN image MB can be released (`main-bundle`): vendor `YI` answers, the 5/10/20 kHz spans work, the empty menu extension changes nothing, no stock CAT answer or transmit figure changes, and rollback works.",
        "3. DSP and TFT are stock (round A left them so).",
        """### 5.2 Vendor CAT `YI` (`cat-build-id`)

1. `YI;` five times. **Expect:** `YI01CATID001;` every time; display and audio unchanged.
2. `YI1;` **Expect:** `?;`. `BG;` **Expect:** `?;` (as stock).

### 5.3 Scope spans (`scope-spans`)

1. Menu 116, down from 100 kHz. **Expect:** 50, 20, 10, 5 kHz, then it stops. Up: it stops
   at 1000 kHz. Menu 115 keeps its value.
2. CAT `EX11600;` then `EX116;` **Expect:** `EX11600;`. Likewise `01`, `02`, `03`, `07`.
   `EX11608;` **Expect:** `?;`.
3. Signal generator carrier at S9 at the centre, for each span 1000, 100, 20, 10, 5 kHz:
   photograph the scope. **Expect:** a peak at the centre; at 5 kHz the peak is no wider
   than about half the scope (the span labels are blank at 5/10/20 kHz: known, not a
   failure). Move the carrier by span/4. **Expect:** the peak moves a quarter width.
4. Power-cycle at 10 kHz. **Expect:** kept.

### 5.4 Menu extension, no item installed

1. Item 153, one step clockwise. **Expect:** item 001; from 001 anticlockwise: 153.
2. `EX153;` **Expect:** the stock answer. `EX154;` **Expect:** `?;`.

### 5.5 Stock behaviour (`cat-conformance` 5.2–5.3)

1. With every setting at its default after the reset, record `MB.json` and diff it with
   `stock.json`. **Expect:** `fail 0`; `YI;` passes as a vendor read; `0 difference(s)`.
2. Receive for 15 minutes on an antenna (generator disconnected): tune, change band and
   mode, DNR and DNF on and off, scope at 100 and 1000 kHz. **Expect:** as stock.
""",
        "- `YI;` gives any other answer, or a stock CAT answer changes;\n- the transmit limits differ from stock, or any `tx-sanity` figure is out of its limit.",
        [
            "5.1 boot, `smoke-test`, SHA-256",
            "5.2 `YI;` answers",
            "5.3 menu 116, CAT, span photos",
            "5.4 menu end and wrap",
            "5.5 `cat-conformance` summary and diff; 15 min receive",
            "`tx-sanity` tables",
        ],
        "DSP and TFT are stock.",
    ),
    Session(
        "round-b-dsp",
        "bench round, configuration B (release 1): DSP",
        "DSP",
        DV,
        "`round-a-stock`, `round-b-main`",
        "`dnr-v2a` (5.1–5.4), `tx-sanity`",
        "B (release 1)",
        "session B-D",
        TRANSMIT,
        "Decide whether the release-1 DSP image DV (DNR v2 stage A) can be released (`dsp-bundle`) under the release-1 MAIN: the grown DSP record boots, DNR off is stock, every level is no worse than stock, transmit is unchanged, and rollback works.",
        "3. MAIN holds **MB** from session B-M; TFT is stock.",
        """Signal generator on the antenna socket. Name every recording `DV-<what>.wav`, the same steps
and levels as round A 5.2, so each compares with its `S-` file.

### 5.2 DNR off (`dnr-v2a` 5.1)

1. `DV-off-noise`, `DV-off-tone`. **Expect:** the same as S.

### 5.3 Levels 1–15 (`dnr-v2a` 5.2, 5.3)

1. Weak tone at round A's level, DNR on at 1–15 (`DV-L<nn>-weak`). **Record:** tone
   audible; noise reduction 0–5; artefacts.
2. Strong tone at levels 1, 5, 8, 12, 15 (`DV-L<nn>-strong`), with the −13 dBm step.
   **Expect (the gate):** at each level DV is no worse than S: if S stays stable, DV does;
   DV recovers no slower than S.

### 5.4 Timing (`dnr-v2a` 5.4)

1. `DV-fade` at level 5 and `DV-fast` at level 12. **Expect:** about 1.7 s to settle at
   level 5 (S: about 0.8 s), and a fast start of about 1.25 s at level 12 (S: about 2.0 s).
   A clear mismatch is noted, not a stop condition.

### 5.5 DNF and long run

1. `DV-dnf-tone`, `DV-dnf-sweep`, `DV-dnf-noise` as round A. **Expect:** as S (v2a does
   not change the DNF).
2. 30 minutes in CW at level 8 with DNF on (`DV-long`). **Expect:** no change, no reset.
""",
        "- any level where DV is worse than S (howl, divergence, slower recovery);\n- audio drops out, mutes, clicks or carries a tone that S does not.",
        [
            "5.1 boot, `smoke-test`, SHA-256",
            "5.2 DNR off vs S",
            '5.3 levels: the "DV no worse than S" table, 1–15',
            "5.4 settling times",
            "5.5 DNF; 30 min run",
            "`tx-sanity` tables",
        ],
        "MAIN holds MB (session B-M); TFT is stock.",
    ),
    Session(
        "round-b-tft",
        "bench round, configuration B (release 1): TFT",
        "TFT",
        TB,
        "`round-a-stock`, `round-b-main`, `round-b-dsp`",
        "`tft-waterfall` (5.1, 5.2, 5.5, 5.6)",
        "B (release 1)",
        "session B-T",
        RECEIVE_ONLY,
        "Decide whether the release-1 TFT image TB can be released (`tft-bundle`), with MB and DV in the radio: after this session the radio is release 1, as a user would have it.",
        """3. MAIN holds **MB**, DSP holds **DV**.
4. `flash-tft` allows a modified TFT image only with the maintainer's written go-ahead and
   the pre-flight results (`flash-tft` section 4 step 3). Copy the go-ahead into the log.""",
        """### 5.2 Waterfall and trace (`tft-waterfall` 5.1, 5.2)

1. SPECTRUM, signal generator off. **Expect:** the trace looks and moves like stock (raw trace:
   MB sends zeros in frame 0x21 bytes 0x62–0x64).
2. WATER FALL; carrier at −110, −90, −73 and −53 dBm. **Expect:** the 64-step palette,
   full range: smooth steps, distinct colours, no banding or garbage. Photograph each and
   compare with round A.
3. Menu 118 through all eight colours. **Expect:** eight palettes, weakest signal darkest.

### 5.3 Load and stability (`tft-waterfall` 5.5)

1. Sweeps per 30 s at 100 and 1000 kHz. **Expect:** the same as round A, within 1 sweep.
2. Change span through every value (including 5, 10, 20 kHz) and back. **Expect:** a
   normal display at each.

### 5.4 Release 1 in use (`tft-waterfall` 5.6)

1. 30 minutes of normal use on an antenna: tune, band and mode changes, DNR and DNF, the
   menus, touch, pop-ups. **Expect:** as stock apart from the new look; no freeze,
   artefact or audio change.
""",
        "- the scope or waterfall shows corruption, wrong colours or a frozen trace;\n- touch or the menus stop responding.",
        [
            "maintainer's go-ahead for TB",
            "5.1 boot, `smoke-test`, SHA-256",
            "5.2 photos at four levels; eight palettes",
            "5.3 sweeps per 30 s; spans",
            "5.4 30 min with release 1",
        ],
        "MAIN holds MB and DSP holds DV.",
    ),
    Session(
        "round-c-tft",
        "bench round, configuration C (final): TFT",
        "TFT",
        TF,
        "`round-b-tft`",
        "`scope-layout` (5.2–5.4, 5.6, 5.7), `tft-waterfall` (5.5, 5.6), `ext-tx-label` (5.1, under the release-1 MAIN), `new-layout` (5.1, 5.2 in receive), the New-layout status line and painter (when they land)",
        "C (final)",
        "session C-T, first of round C",
        RECEIVE_ONLY,
        "Decide whether the final TFT image TF is safe under the release-1 MAIN and DSP, before the final MAIN drives its new features. Round C flashes TFT first and MAIN last, so extended TX can only be turned on once the TFT that shows its indicator is in the radio.",
        """3. MAIN holds **MB**, DSP holds **DV** (round B left them so).
4. `flash-tft` allows a modified TFT image only with the maintainer's written go-ahead and
   the pre-flight results. Copy the go-ahead into the log.""",
        """### 5.2 Release-1 look kept (`tft-waterfall` 5.5, 5.6)

1. SPECTRUM and WATER FALL at 100 and 1000 kHz, signal generator carrier at S9. **Expect:** as round B
   (MB sends the defaults: Classic layout, state 1). Sweeps per 30 s as round A ±1.

### 5.3 Scope taps (`scope-layout` 5.2–5.4)

1. Tap the scope once, twice quickly, and hold 2 s; tap the scope edges.
   **Expect:** with this image, the layout state cycles inside the TFT; in state 1 the
   screen is exactly stock; no beep, frequency change or menu unless round A's stock
   tap did the same.
2. The tap cycle (`scope-layout` 5.6–5.8), menu 115 set to WATER FALL. The **first** tap
   is the pad's run-time writability check. **Expect:** taps cycle state 1 (stock) →
   state 2 (Compact: shorter meter, as `scope-layout` 5.7) → states 3 and 4 (no meter,
   full-height scope, as `scope-layout` 5.8) → state 5 (SPECTRUM ONLY, full height,
   whatever menu 115 says) → state 1, exactly stock again. In state 5, menu 115 changes
   do not leave SPECTRUM ONLY. After a power cycle the radio starts in state 1. The meter
   coming back in transmit is `scope-layout` 5.9, run in C-M; the start state from menu
   158 is `scope-layout` 5.10, run in C-M 5.4. In every state the waterfall keeps
   scrolling and there is no garbage at the edges.
3. Menus, pop-ups and touch keys in every state. **Expect:** as stock.

### 5.4 Header label off (`ext-tx-label` 5.1)

1. The top right of the screen on every page where the radio can transmit (main screen,
   scope hidden by the band, mode or keypad page, MENU, F menu, memory list).
   **Expect:** the clock, exactly as round A's photos. MB has no extended TX, so `EXT TX`
   never appears.

### 5.5 New-layout image, CLASSIC stays stock (`new-layout` 5.1, 5.2 in receive)

MB has no menu 159, so the display style is CLASSIC throughout this session.

1. The whole screen, then a steady received signal with METER at PO, ALC, SWR and VDD
   in turn. **Expect:** identical to round A's photos and meter video: the bar, the peak
   hold and the scale labels behave exactly as stock.

### 5.6 Stability

1. 30 minutes of normal use, cycling the layout now and then. **Expect:** no freeze,
   reset or artefact.
""",
        "- a tap changes frequency, mode or a setting;\n- `EXT TX` appears, or the clock is missing, under MB;\n- anything in CLASSIC differs from stock;\n- any layout state shows corruption, or the screen does not return to stock in state 1.",
        [
            "maintainer's go-ahead for TF",
            "5.1 boot, `smoke-test`, SHA-256",
            "5.2 photos; sweeps",
            "5.3 taps; states seen; parts not in image",
            "5.4 clock on every page, no label",
            "5.5 New-layout image: CLASSIC as stock",
            "5.6 30 min",
        ],
        "MAIN holds MB and DSP holds DV.",
        PENDING_C + "\n\n" + RETIRED_TF,
    ),
    Session(
        "round-c-dsp",
        "bench round, configuration C (final): DSP",
        "DSP",
        DF,
        "`round-c-tft`",
        "`dnr-v2b` (5.1–5.6), `dsp-noop-hook` (DNR off identical to stock), `tx-sanity`, the WS10/WS11 DSP procedures (when they land)",
        "C (final)",
        "session C-D",
        TRANSMIT,
        "Decide whether the final DSP image DF is safe and correct under the release-1 MAIN, which sends none of the new IDs, so every mode runs the LMS path: compiled C in the audio chain, DNR off identical to stock, the new DNF, resets, the heaviest load. The Wiener path is checked in C-M, once the final MAIN sends the menu values.",
        "3. MAIN holds **MB**, TFT holds **TF**.",
        """Signal generator on the antenna socket. Name every recording `DF-<what>.wav`, the same steps
as round A 5.2.

### 5.2 DNR off, DNF off (`dnr-v2b` 5.2, `dsp-noop-hook`)

1. `DF-off-noise`, `DF-off-tone`. **Expect:** the same as S and DV: tone level within
   0.5 dB, same noise character. This is the check that our compiled C returns through the
   audio chain exactly as stock (D1's sign-off counts as smoke evidence only).

### 5.3 DNR on, LMS path (`dnr-v2b` 5.3)

1. Weak tone, levels 1, 5, 8, 12, 15 (`DF-L<nn>-weak`); strong tone with the −13 dBm step
   at the same levels (`DF-L<nn>-strong`). **Expect:** indistinguishable from DV.

### 5.4 DNF (`dnr-v2b` 5.4)

1. `DF-dnf-tone`. **Expect:** the tone falls clearly within a few seconds and stays down
   (a different algorithm from S: no 5 s hand-over cycle).
2. `DF-dnf-sweep`. **Expect:** the notch follows the tone.
3. `DF-dnf-noise`. **Expect:** no tones, clicks or level jumps.
4. Overload: −30 dBm for 5 s, back to −90 dBm (`DF-dnf-ovl`). **Expect:** no lasting
   distortion or silence.

### 5.5 Resets and mode changes (`dnr-v2b` 5.5)

1. DNF on, tone at −90 dBm: USB → CW → USB, 20 m → 40 m → 20 m, power-cycle (`DF-resets`).
   **Expect:** audio returns after each change; the DNF re-adapts.

### 5.6 Heaviest load (`dnr-v2b` 5.6)

1. CW, DNR level 8, DNF on, weak tone, 30 minutes (`DF-long`). **Expect:** no change in
   sound, no reset, lock-up or dropout.

### 5.7 DSP extras

1. `perf-lms` and `perf-idle` (in DF; P1 has passed): DNR off and on as 5.2 and 5.3.
   **Expect:** identical to the recordings above (they change timing, not sound).
2. NLMS (`dnr-v2b-nlms`) is in DF but does not run in this session: MB sends no mode
   class, so every mode takes stage A (5.3). C-M 5.3 checks NLMS on CW and data.
3. *(APF, WS11)* the checks its procedure adds, here.
""",
        "- DNR off is not identical to S (5.2): our code changes the audio chain;\n- audio drops out, mutes, clicks, howls or resets at any point.",
        [
            "5.1 boot, `smoke-test`, SHA-256",
            "5.2 DNR off vs S",
            "5.3 levels vs DV",
            "5.4 DNF: levels 0/3/10 s; sweep; noise; overload",
            "5.5 resets",
            "5.6 30 min CW",
            "5.7 extras in image / not in image",
            "`tx-sanity` tables",
        ],
        "MAIN holds MB and TFT holds TF.",
        PENDING_C,
    ),
    Session(
        "round-c-main",
        "bench round, configuration C (final): MAIN, and everything together",
        "MAIN",
        MF,
        "`round-c-dsp`",
        "`menu-dsp`, `dnr-v2b` (5.7), `scope-frame` (with 5.5, menu items 155–157), `ext-tx`, `ext-tx-label` (5.2–5.5), `tx-status-bit`, `po-in-tx` (5.3–5.5), `new-layout` (5.2 in transmit, 5.3, 5.4), `tile-keys` (5.4–5.7, when TF sends tile codes 5–9), `rx-state-bits` (5.3), `cat-build-id`, `cat-dnr`, `scope-spans`, `cat-conformance` (5.2–5.3), `tx-sanity`, `scope-layout` (5.9), the display-menu and layout procedures (when they land)",
        "C (final)",
        "session C-M, last of the round",
        TRANSMIT,
        """Decide whether the final MAIN image MF can be released, and whether all three final
images work together: the DNR menus drive Wiener and NLMS in the final DSP, the display menus and
waterfall settings drive the final TFT, extended TX is opt-in, default-off and shown on
the TFT, and nothing stock changes. After this session the radio is "final", as a user
would have it.""",
        """3. DSP holds **DF**, TFT holds **TF** (sessions C-D and C-T).
4. **Extended TX stays OFF** until step 5.6. Step 5.6 runs only with TF in the TFT, which
   draws the `EXT TX` header label (`ext-tx-label`; `SAFETY.md`). If the TFT holds any
   other image, skip 5.6; the round C result for MAIN is then STOPPED for extended TX.""",
        """### 5.2 Menus and CAT

1. Menu end: items 154–162 as installed: `154 TX GNRL  EXT TX` = `OFF`; `155 WF REF LEVEL` = `0`,
   `156 WF RANGE` = `FULL`, `157 WF TRACE` = `RAW`; `158 SCOPE  SCOPE LAYOUT` =
   `ORIGINAL`; `159 DISPLAY  DISPLAY STYLE` = `CLASSIC`; `160` `NORMAL`, `161` `NORMAL`,
   `162` `AUTO`. The last item wraps to 001 and back. Every item 001–153 is unchanged.
2. CAT reads: `EX154;` `EX1540;`; `YX;` `YX0;`; `EX158;` `EX1581;`; `EX159;` `EX1590;`;
   `EX160;` `EX1600;`; `EX161;` `EX1611;`; `EX162;` `EX1620;`; `EX155;` `EX1550;`; `EX156;` `EX1560;`; `EX157;` `EX1570;`;
   `YI;` `YI01CATID001;`; `YN;` `YN0;`; `YL;` the level `RL0;` answers, as `YLnn;`.
3. Menu 116 reaches 5 kHz (as round B 5.3 steps 1–2).
4. `cat-conformance` 5.2–5.3: `MF.json` against `stock.json`, everything at defaults.
   **Expect:** `fail 0`; `0 difference(s)`.
5. Power-cycle with 155–162 changed; **expect** kept; menu reset: **expect**
   every new item back to its default.
6. YN and YL (`cat-dnr` sections 4–7, with DF and TF in place). Work through `cat-dnr`
   5.1–5.8 and restore the settings as its section 7 says. **Expect:** every answer as its
   tables give; `YN` follows menu 162 both ways and the DSP follows `YN` as it follows the
   menu; `YL` acts exactly as `RL0` and never switches DNR on or off; `YN3;` selects NLMS as menu 162 `NLMS` does.

### 5.3 Wiener, NLMS and the DNR menus (`menu-dsp`, `dnr-v2b` 5.7 session 2)

Signal generator on the antenna socket. Recordings `MF-<what>.wav`.

1. AUTO, USB, levels 5 and 12, weak tone. **Expect:** Wiener: steadier background, no
   "watery" LMS artefacts, about 41 ms extra delay.
2. AUTO, CW and DATA-USB, weak tone at levels 1, 8 and 15, then 0 (`MF-nlms-<mode>-L<nn>`).
   **Expect:** NLMS (`dnr-v2b-nlms`): the noise falls as the level rises and the tone stays;
   no howl, click or dropout; at level 0 the audio is as DNR off. Menu 162 LMS in CW at
   level 8: as DV (stage A). Back to AUTO.
3. USB → CW → USB at level 8. **Expect:** a gap of up to about 41 ms, then normal audio.
4. Menu 160 FAST, then NORMAL. **Expect:** less delay at FAST; no reset.
5. Menu 162 LMS in USB: as DV. WIENER in CW for 10 minutes (heaviest load): no crackle or
   dropout. Menu 162 NLMS in USB, then in CW: **Expect:** NLMS in every mode, voice
   included: in USB it sounds as in CW under AUTO (step 2), not as Wiener. Back to AUTO.
6. Menu 161 SLOW, NORMAL, FAST with the DNF tone. **Expect:** the tone falls slower at SLOW,
   faster at FAST.
7. 30 minutes in USB, Wiener, level 8, DNF on (`MF-long`). **Expect:** no change.

### 5.4 Display menus, layouts and waterfall settings (`scope-frame`, display procedures)

1. Menu 158 through ORIGINAL, COMPACT, FULL SCREEN, FULL COMPACT and SPECTRUM ONLY.
   **Expect:** the TFT changes layout at once and keeps it over a power cycle; scope taps
   still cycle it at run time. SPECTRUM ONLY shows the spectrum-only layout (state 5).
   Follow `scope-layout` 5.10.
2. Menu 159 NEW *(when the New-layout drawing lands)*. **Expect:** the New layout with its
   tiles; a tap on a tile toggles its function as the tile shows (`tile-keys` 5.4: ATT,
   IPO → AMP1 → AMP2 → IPO, TUNER on/off, SPLIT, VOX, each as its panel key). Holds do
   nothing beyond the tap action (`tile-keys` 5.6). Back to CLASSIC: exactly round B's
   look. The TUNER-tile safety check is in 5.5.
3. Waterfall settings from the menu (`scope-frame` 5.5): 155 = `2`, 156 = `1/2`, 157 =
   `PEAK HOLD`. **Expect:** the waterfall window and trace follow at once, as `scope-frame`
   5.3: darker floor with a narrow window, distinct colours at −110/−90/−73/−53 dBm,
   peak-hold falling slowly. Each item stops at its ends (155 `0`/`9`, 156 `FULL`/`1/10`,
   157 `RAW`/`PEAK HOLD`), with no wrap. `EX1573;` gives `?;`. Back to the defaults:
   round B's look.
4. AGC, NB and DNR state (`rx-state-bits` 5.3). Step AGC through FAST, MID, SLOW and AUTO, toggle NB
   and DNR, including from the SWAP soft keys. **Expect:** in the Classic layout the
   display changes exactly as on round A's stock video, clock included. *(When the
   New-layout drawing lands:* the AGC, NB and DNR tiles follow each change.*)*
5. Sweeps per 30 s at 100 and 1000 kHz in every layout. **Expect:** as round A ±1.

### 5.5 Transmit display (`tx-status-bit`)

Dummy load connected, generator disconnected.

1. Video: a 10 s CW carrier, stepping the meter as in round A 5.1 step 6, then 10 s SSB
   with PTT and no audio. **Expect:** the main screen keeps updating through transmit as
   on stock (frame 0x20 keeps flowing); in a full-screen layout the meter comes back in
   transmit *(when S3 lands)*.
2. PO in transmit (`po-in-tx` 5.4–5.5): 10 s SSB while the output power keeps changing,
   then a 10 s carrier at about 20 W. **Expect:** the VFO-A digits do not change or
   flicker in transmit, and the screen does not flicker as the power changes; compare
   with round A's transmit video. *(When the New-layout drawing lands:* both TX needles
   agree with METER = PO.*)*
3. TUNER-tile safety (`tile-keys` 5.5 and 5.7), New layout only, *(when TF sends tile
   codes 5–9)*, wattmeter on. Hold the TUNER tile for 5 s, then slide onto it and hold.
   **Expect:** no tune cycle, **0 W** throughout. Then hold the panel TUNER key.
   **Expect:** a tune cycle as on stock.

### 5.6 Extended TX (`ext-tx` 5.3–5.7, `ext-tx-label` 5.2–5.5), only with TF's label

1. Confirmation: from `OFF`, anticlockwise stays `OFF`; clockwise shows `SURE? TURN -`;
   a second clockwise cancels to `OFF`; clockwise then anticlockwise sets `ON`. CAT
   `EX1540;` cannot turn it off (`?;`). Armed `SURE?` does not survive leaving the menu or
   a power cycle; `ON` does.
2. With `ON`: every page where the radio can transmit (main screen, scope hidden by the
   band, mode or keypad page, MENU, F menu, memory list), in every layout.
   **Expect:** `EXT TX` at the top right in place of the clock, staying while
   transmitting (`ext-tx-label` 5.2–5.5).
3. Transmit at `ext-tx`'s test points, 5 W, at most 2 s each, dummy load only.
   **Expect (ON):** exactly the firmware's own wide tables, as `ext-tx` 5.5. **Expect
   (OFF):** exactly round A's stock results, point by point.
4. Menu reset with `ON`. **Expect:** `OFF`, `YX0;`, the label gone and the clock back at
   once.
5. Leave item 154 **OFF**, then run the transmit sanity below with it OFF.
""",
        """- with item 154 OFF, the radio transmits anywhere stock does not;
- item 154 turns on without the two-step confirmation, or by CAT;
- extended TX is ON and the TFT shows no `EXT TX` label on any page where it can transmit;
- a hold or slide on the TUNER tile starts a tune, or the VFO-A digits change in transmit;
- in NEW, a needle points outside its arc, or the meter area flickers or tears;
- after 159 goes from NEW back to CLASSIC, the stock bar or peak hold stays wrong for more
  than a few seconds (`new-layout` 5.4: record it, it disproves the inferred redraw);
- Wiener, NLMS or any menu change gives silence, howl or a reset;
- `YN` or `YL` answers other than `cat-dnr` gives, or `YL` switches DNR on or off;
- a stock CAT answer or menu item changes.""",
        [
            "5.1 boot, `smoke-test`, SHA-256",
            "5.2 menu list; CAT answers; `cat-conformance` summary and diff; keeps and reset; `cat-dnr` table, sounds and AI notes",
            "5.3 Wiener and NLMS recordings; menus 160–162; 30 min",
            "5.4 layouts, style, tiles, waterfall settings 155–157, AGC/NB/DNR changes",
            "5.5 TX video; PO in TX video at changing power and 20 W; TUNER-tile holds and slide (or not in TF)",
            "5.6 extended TX: confirmation, indicator, points ON/OFF, reset (or skipped: no indicator)",
            "`tx-sanity` tables (item 154 OFF)",
            "5.7 Classic states 1–5 in transmit",
            "5.8 New-layout meter: CLASSIC in TX; NEW needles in RX and TX; PO needle and wattmeter; back to CLASSIC within 1 s",
        ],
        "DSP holds DF and TFT holds TF: after this session the radio is final.",
        PENDING_C,
        """### 5.7 Scope layout in transmit (`scope-layout` 5.9)

This is a TFT check, but it needs MAIN to send the
transmit flag (`tx-status-bit`, in MF), so it runs here and not in session C-T. Run it
only after 5.5 has shown frame 0x20 still flowing in transmit and the transmit sanity
above has passed, with item 154 **OFF**. Dummy load connected, generator disconnected,
5 W.

1. Follow `scope-layout` step 5.9: Classic layout states 1 to 5 in turn, each with a
   10 s CW carrier and 10 s SSB with PTT and no audio. **Expect:** as `scope-layout` 5.9,
   and the main screen keeps updating through transmit in every state.

### 5.8 New-layout meter (`new-layout` 5.2 in transmit, 5.3, 5.4)

The last transmit check of the round. It is a TFT check, but menu 159 (`menu-display`)
and the PO needle in SWR (`po-in-tx`) need MF, so it runs here. Item 154 **OFF**, dummy
load connected, generator disconnected, 10 W, CW on 14.050 MHz.

1. 159 = CLASSIC: transmit 5 s with METER = PO, ALC, SWR and VDD in turn. **Expect:** the
   bar, the peak hold and the scale labels exactly as round A's transmit video.
2. 159 = NEW, receive a steady signal. **Expect:** the outer arc shows the S scale and its
   needle follows the signal; the PO arc shows no needle in receive. **Record:** a video.
3. Transmit 5 s with METER = PO, then 5 s with METER = SWR. **Expect:** the outer arc
   changes to the selected meter's scale, and its needle points where the stock bar would
   end on the same printed scale (compare with round A's video). The PO needle shows and
   follows the output power in both, because MF carries `po-in-tx`. **Record:** the
   wattmeter reading and a photo.
4. Back to CLASSIC (`new-layout` 5.4; the redraw is inferred, this checks it). In NEW,
   receive a strong signal for 10 s, remove it, then set 159 = CLASSIC. **Expect:** within
   one second the stock bar shows the present level (not the level from before NEW), the
   peak hold settles as on stock, and the meter background and labels are complete.
   **Record:** a video of the switch and the next 5 s. Repeat after a 5 s transmission
   with METER = SWR in NEW.
""",
    ),
)

#: The chip each image runs on, as ``release/products.toml`` names its target.
TARGETS: Final = {"MAIN": "main", "DSP": "dsp", "TFT": "display"}


def safety_blocks(template: str) -> dict[str, str]:
    """The standard safety paragraphs of ``TEMPLATE.md``, by name (``**Name.**`` ...).

    Raises:
        ValueError: the template has no paragraph for a name this script uses.
    """
    names = (
        "General",
        "Receive only",
        "Signal generator protection",
        "Transmit into a dummy load only",
        "Flashing",
    )
    blocks = {}
    for name in names:
        start = template.find(f"\n**{name}.**")
        if start < 0:
            msg = f"{TEMPLATE}: no **{name}.** safety block"
            raise ValueError(msg)
        end = template.find("\n\n", start + 1)
        blocks[name] = template[start + 1 : end if end >= 0 else len(template)].rstrip("\n")
    return blocks


def header(ident: str, title: str, targets: str, activity: str, needs: str) -> str:
    """The title and the field table every procedure starts with."""
    return f"""# Bench procedure: {title}

| field | value |
|---|---|
| ID | {ident} |
| Version | 1 |
| Owner | WS9 D9.3 (bench round) |
| Targets | {targets} |
| Radio activity | {activity} |
| Needs first | {needs} |
| Status | draft |

"""


def safety(blocks: Mapping[str, str], names: Sequence[str], extra: str = "") -> str:
    """The Safety section: the named template blocks, then ``extra`` if any."""
    text = "## Safety\n\n" + "\n\n".join(blocks[n] for n in names) + "\n"
    return text + (("\n" + extra.strip() + "\n") if extra else "")


def image_row(image: Image, products: Mapping[str, release.Product]) -> str:
    """The section-2 table row of ``image``: built from its product, with its pin.

    Raises:
        ValueError: the product is missing, or targets another chip.
    """
    product = products.get(image.product)
    if product is None:
        msg = f"image {image.label}: no product {image.product!r} in {PRODUCTS.as_posix()}"
        raise ValueError(msg)
    if product.target.value != TARGETS[image.chip]:
        msg = f"image {image.label}: product {image.product} targets {product.target.value}"
        raise ValueError(msg)
    command = f"uv run ft991a build <stock> {' '.join(product.patch_sets)} -o build-{image.label}"
    return (
        f"| **{image.label}** | {image.chip} | {image.what} | `{command}` "
        f"| `{product.output_sha256}` |"
    )


def images(rows: Sequence[str], chips: Sequence[str]) -> str:
    """Section 2's table: the stock file of each chip, then ``rows``, then the updaters."""
    lines = [
        (
            "Build locally and check the SHA-256 before flashing. Never commit images. "
            "`<stock>` is the"
        ),
        "official file of the chip.",
        "",
        "| label | CPU | what | how to get it | expected SHA-256 |",
        "|---|---|---|---|---|",
    ]
    for chip in chips:
        name, sha = STOCK[chip]
        lines.append(f"| **S-{chip}** | {chip} | stock `{name}` | official download | `{sha}` |")
    lines += rows
    lines.append("")
    for chip in chips:
        lines.append(f"Updater, {chip}: the official {UPDATER[chip]}, on your own Windows PC.")
        lines.append("")
    return "\n".join(lines)


def log(ident: str, rows: Sequence[str]) -> str:
    """Section 8: where the log goes, and its table with ``rows`` and the common rows."""
    body = "\n".join(f"| {r} | |" for r in rows)
    return f"""Copy into `docs/bench/logs/{ident}-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`. List every recording and photo with its file name and SHA-256.

| field | value |
|---|---|
{body}
| stop conditions hit | |
| rollback done and checked (or the image left in the radio for the next session) | |
| Result | PASS / FAIL / STOPPED |
"""


def round_a(blocks: Mapping[str, str]) -> str:
    """``round-a-stock.md``: the stock baseline of all three chips."""
    text = header(
        "round-a-stock",
        "bench round, configuration A: stock baseline (all three chips)",
        "MAIN, DSP, TFT",
        "flash, transmit into a dummy load",
        "none",
    )
    text += INTRO.format(
        config="A (stock)",
        chip_text="sessions A-M, A-D and A-T, one chip each",
        covers=A_COVERS,
    )
    names = [
        "General",
        "Flashing",
        "Transmit into a dummy load only",
        "Signal generator protection",
    ]
    text += "\n" + safety(blocks, names, RECEIVE_AND_TRANSMIT)
    text += A_PURPOSE + images([], ["MAIN", "DSP", "TFT"]) + A_BODY + STOPS_COMMON + A_TAIL
    return text + log("round-a-stock", A_LOG)


def session_text(
    session: Session, blocks: Mapping[str, str], products: Mapping[str, release.Product]
) -> str:
    """The checklist of one round-B or round-C session."""
    names = ["General", "Flashing"]
    activity = "flash, receive only"
    if session.tx:
        names.append("Transmit into a dummy load only")
        activity = "flash, transmit into a dummy load"
    else:
        names.insert(1, "Receive only")
    generator = "signal generator" in (session.steps + session.before).lower()
    if generator:
        names.append("Signal generator protection")
    extra = RECEIVE_AND_TRANSMIT if session.tx and generator else ""
    label = session.image.label
    text = header(session.ident, session.title, session.chip, activity, session.needs)
    text += INTRO.format(config=session.config, chip_text=session.chip_text, covers=session.covers)
    text += "\n" + safety(blocks, names, extra)
    text += "\n## 1. Purpose\n\n" + session.purpose.strip() + "\n\n## 2. Images under test\n\n"
    text += f"{session.chip} only. {session.others}\n\n"
    text += images([image_row(session.image, products)], [session.chip])
    if session.pending:
        text += "\n" + session.pending.strip() + "\n"
    text += (
        SETUP_AS_ROUND_A + session.before.strip() + "\n\n## 5. Steps\n\n### 5.1 Flash and boot\n\n"
    )
    text += SMOKE.format(img=label, flash=FLASH[session.chip]) + "\n" + session.steps.strip() + "\n"
    if session.tx:
        text += "\n" + TX_SANITY.format(image=label)
    if session.after_tx:
        text += "\n" + session.after_tx.strip() + "\n"
    text += "\n## 6. Stop conditions\n\nStop, do not continue, and roll back (section 7) if any "
    text += "of these happens:\n\n" + STOPS_COMMON + "\n" + session.stops.strip() + "\n\n"
    return (
        text
        + "## 7. Rollback\n\n"
        + ROLLBACK
        + "\n## 8. Results log\n\n"
        + log(session.ident, session.log_rows)
    )


def render(root: Path) -> dict[str, str]:
    """Every checklist this script owns, by path relative to ``root``."""
    blocks = safety_blocks((root / TEMPLATE).read_text(encoding="utf-8"))
    loaded = release.load_products((root / PRODUCTS).read_text(encoding="utf-8"))
    products = {p.name: p for p in loaded}
    files = {(BENCH / "round-a-stock.md").as_posix(): round_a(blocks)}
    for session in SESSIONS:
        files[(BENCH / f"{session.ident}.md").as_posix()] = session_text(session, blocks, products)
    return files


def main(argv: Sequence[str] | None = None) -> int:
    """Write the checklists, or with ``--check`` report the stale ones and exit 1."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="only report stale checklists")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root")
    args = parser.parse_args(argv)
    stale = []
    for path, text in render(args.root).items():
        target = args.root / path
        current = target.read_text(encoding="utf-8") if target.is_file() else None
        if current == text:
            continue
        stale.append(path)
        if not args.check:
            target.write_text(text, encoding="utf-8")
    verb = "stale" if args.check else "wrote"
    for path in stale:
        print(f"{verb}: {path}")
    return 1 if args.check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
