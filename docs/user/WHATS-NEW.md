# What's new: the FT-991A, improved

The FT-991A is a capable all-band, all-mode radio, but its firmware has not moved on much
since newer Yaesu models arrived with better noise reduction and better screens. This
project brings some of those ideas to the FT-991A as small, reviewed changes on top of
Yaesu's own firmware. Everything can be removed again with Yaesu's own updater.

> **Independent community project.** Not affiliated with, endorsed by or supported by
> Yaesu. "Yaesu", "FT-991A", "FTDX10" and "FTX-1" are used only to identify radios. No
> Yaesu code is in this project: ideas and parameter values from other radios are
> reimplemented in our own code.

**Where things stand.** Nothing has been released yet. Each feature below has a
**status**, and we only claim what has been measured:

| status | what it means |
|---|---|
| **Release 1** | in the first release. Built, pinned and tested on the host; the release waits for the maintainer's bench sign-off |
| **Final: built** | planned for the final release. Built and proven by tests and emulation; **bench testing pending** |
| **Final: in development** | planned for the final release. Parts are built; the rest is still being written |

**On the radio so far:** the maintainer has flashed MAIN, DSP and TFT images on his own
radio as smoke tests (they boot and run); DNR v2 stage A passed a quick listening test;
and the new waterfall palette looked smoother. Everything else is proven in tests and
emulators only, not on air. No on-air performance figures are claimed below; the noise
reduction figures come from the project's lab models on synthetic signals.

How to install: [INSTALL.md](INSTALL.md).

## Contents

- [The highlights](#the-highlights)
- [Feature by feature](#feature-by-feature)
- [Before and after](#before-and-after)
- [Which chip does what](#which-chip-does-what)
- [The trade-offs, honestly](#the-trade-offs-honestly)
- [What does not change](#what-does-not-change)
- [Why you can trust the build](#why-you-can-trust-the-build)
- [Glossary](#glossary)

## The highlights

- **Quieter receive, chosen per mode.** Voice gets a Wiener noise reducer, the kind used
  in newer radios, which treats weak and strong signals alike. CW and data keep a fast,
  low-delay adaptive filter, retuned with the FTDX10's DNR parameters. You can override
  the choice from the menu.
- **A waterfall you can actually read.** 64 colour steps instead of 29, an adjustable
  reference level and range, a smoothed or peak-hold trace, and scope spans down to
  5 kHz.
- **Your screen, your way.** Tap the scope to cycle five Classic layouts, from stock to
  full-screen spectrum. Or switch to the New layout: an arc meter with needles, larger
  digits, tap-to-toggle tiles and status at a glance.
- **More headroom in the DSP.** Rewritten hot spots do the same work in a fraction of the
  time, which leaves room for the new features.
- **Safe by design.** You build the image yourself from Yaesu's own files, it must match
  the tested image byte for byte, and you go back to stock with Yaesu's own updater.

## Feature by feature

### Noise reduction (DSP, with menus on MAIN)

| feature | what you get | status |
|---|---|---|
| **DNR v2 stage A** | The stock LMS noise reducer with the FTDX10's complete DNR parameter set and its −10 dB in / +10 dB out scaling. In the lab model it has 9.8 to 12.0 dB more headroom before it misbehaves on strong signals than stock ([lab report](../../lab/reports/d5.2-dnr-lms-evaluation.md)). | Release 1 |
| **Wiener NR for voice** | A spectral noise reducer for SSB, AM and FM voice, in the style of the FTX-1's. In the lab model, on voice in white noise, it gains +2.4, +5.0, +7.2 and +7.9 dB SNR at DNR levels 1, 5, 10 and 15, and gives the same result whatever the signal level: the DNR level means the same thing on a weak and a strong station ([lab report](../../lab/reports/d5.3-wiener-nr.md)). | Final: built |
| **New DNF** | A new notch filter with a selectable speed. | Final: built |
| **Menu 160 DNR RESPONSE** | `NORMAL` (41 ms, finer) or `FAST` (20 ms, lower delay) for the Wiener NR. | Final: built |
| **Menu 161 DNF SPEED** | `SLOW`, `NORMAL` or `FAST`. | Final: built |
| **Menu 162 DNR ALGORITHM** | `AUTO` (default): Wiener for voice, the LMS family for CW and data. `WIENER` or `LMS` force one. `LMS` is stage A. | Final: built |
| **NLMS DNR for CW and data** | A normalised LMS that scales its step by the signal's power, so it stays stable on strong signals where the stock LMS diverges. In the final release AUTO uses it for CW and data. The kernel is built and proven equal to its specification in the emulator; it is not yet in an image ([WS11 brief](../workstreams/WS11-dsp-features.md)). | Final: in development |

All menus are also settable by CAT (`EX160` to `EX162`). Details:
[menu-dsp](../../patches/menu-dsp/README.md), [dnr-v2a](../../patches/dnr-v2a/README.md),
[dnr-v2b](../../patches/dnr-v2b/README.md).

### Scope and waterfall (TFT, with settings from MAIN)

| feature | what you get | status |
|---|---|---|
| **64-step waterfall palettes** | All eight waterfall colour schemes (menu 118) redrawn with 64 steps instead of 29, from our own colour ramps, so weak signals stand out from the noise in finer shades. | Release 1 |
| **Full 10-bit waterfall samples** | The waterfall colour is worked out from the scope's full 10-bit samples, not the 8-bit ones stock uses. | Release 1 |
| **Smoothed or peak-hold trace** | The spectrum line can be raw (stock), averaged or peak-hold. | Display code in release 1, which shows the raw (stock) trace; you choose the mode with menu 157 in the final release |
| **Scope spans 5, 10 and 20 kHz** | Menu 116 and CAT `EX116` go down to 5 kHz (stock stops at 50 kHz). The firmware already held these spans; we unlocked them ([scope-spans](../../patches/scope-spans/README.md)). | Release 1 |
| **Menus 155–157: WF REF LEVEL, WF RANGE, WF TRACE** | Choose where the waterfall's colour range starts and how wide it is, so the colours are spent on the signals you care about, and pick the trace mode. Values 0 are the stock look. | Final: in development (pull request open) |

Details: [tft-waterfall](../../patches/tft-waterfall/README.md),
[scope-frame](../../patches/scope-frame/README.md).

### Screen layouts (TFT, with menus on MAIN)

**Classic layouts.** Tap the scope to step through them. Menu 158 sets the one you get at
power-on; the default is the stock screen.

| state | name | what you see |
|---|---|---|
| 1 | Original | the stock screen |
| 2 | Compact | a shorter meter, and a waterfall nearly twice as tall (50 rows against 29) |
| 3 | Full screen | meter hidden, scope takes the space, stock proportions |
| 4 | Full screen, compact | meter hidden, a taller waterfall |
| 5 | Spectrum only | the stock SPECTRUM display, whatever menu 115 says |

While you transmit, the full-screen states bring the meter back, and your chosen state
returns after transmit. In the full-screen states a tap anywhere on the scope area works.
The compact layout follows the design that M0OAI published and bench-tested in
[FT991A-Waterfall-Envy](https://github.com/M0OAI/FT991A-Waterfall-Envy) (MIT licence);
our code is written from scratch ([scope-layout](../../patches/scope-layout/README.md)).

**The New layout** (menu 159 DISPLAY STYLE = NEW). A redesigned main screen:

- an **arc meter with red needles**: S-meter in receive; in transmit, PO on its own inner
  needle alongside the meter you have selected (ALC, SWR, COMP, ID or VDD);
- a red **HI-SWR** warning at the top right of the meter, leaving the status line free;
- a **MENU page** in the same style: the meter, digits and tiles stay, and the menu lines
  are shown larger in place of the scope;
- the operating mode in larger text beside the digits;
- larger, clearer VFO digits in an open font (Saira, SIL Open Font Licence);
- four **tiles** under the digits: ATT, IPO, TUNER, and SPLIT or VOX. They show state at a
  glance and **toggle with a tap**. A tap on TUNER switches the tuner on or off; holding
  it never starts a tune;
- **AGC, NB and DNR status** shown on screen, which stock only shows on a soft key you
  have assigned;
- a scope with a 71-row waterfall; a tap toggles between split (spectrum and waterfall)
  and spectrum only.

| feature | status |
|---|---|
| Classic state 1 and the tap catcher | Final: built (draws exactly as stock) |
| Classic state 5 SPECTRUM ONLY by tap, menu 158 value 5 | Final: built, not yet bench-confirmed |
| Classic states 2, 3 and 4 | Final: built (drawn by the layout engine), not yet bench-confirmed |
| New layout | Final: built (meter, digits, status line, tiles, top rows, scope), not yet bench-confirmed |
| New-layout tiles (MAIN side) | Final: built |
| AGC, NB and DNR status sent to the display (MAIN side) | Final: built |
| PO sent to the display during transmit (MAIN side) | Final: built |

Details: [menu-display](../../patches/menu-display/README.md),
[tile-keys](../../patches/tile-keys/README.md),
[rx-state-bits](../../patches/rx-state-bits/README.md),
[po-in-tx](../../patches/po-in-tx/README.md),
[New layout art](../../patches/scope-layout/new-layout.md).

### Extended TX (MAIN and TFT, opt-in)

Menu **154 EXT TX** lets the radio use the wider transmit-range tables that already exist
in its firmware for some regions. It is not an always-on "unlock":

- **Off by default.** With it off, transmit limits are exactly stock.
- **Deliberate to turn on.** One step clockwise shows `SURE? TURN -`; one step
  anticlockwise from there turns it on. The armed state never persists.
- **Always visible.** While it is on, a magenta **`EXT TX`** label replaces the clock at
  the top right of every Classic page. On the New main screen it sits at the bottom right
  of the meter, and the clock stays. The MAIN and display images ship together or not at all.
- **Readable by software.** CAT `EX154;` and `YX;` report it, so logging software can
  record it. CAT cannot turn it on.
- **Your legal responsibility.** It changes what the radio permits, not what the law
  permits. Transmitting outside your licence privileges is illegal in most countries.
  Legitimate uses include MARS and CAP, and holders of other appropriate licences. The
  radio's filters and amplifier are optimised for the amateur bands: check spurious
  emissions on any frequency outside them before transmitting there.

Read [SAFETY.md](../../SAFETY.md) before using it. Status: **Final: built** (MAIN item,
indicator bit and display label all merged; bench pending).

### CAT build ID (MAIN)

A new vendor CAT command, `YI;`, answers `YI01CATID001;` on the custom firmware and `?;`
on stock. Logging and control software can tell which firmware it is talking to
([cat-build-id](../../patches/cat-build-id/README.md)). Status: **Release 1**.

### DSP performance (DSP)

None of these changes what you hear: they do the same work faster, which leaves room for
the new noise reduction.

| change | measured in the project's C674x emulator | status |
|---|---|---|
| **Faster stock DNR filter** (`lms()` rewritten, output bit-identical to stock) | one 48-sample block: 179,870 → 26,795 cycles, 6.7 times fewer, about 10 % of the DSP's whole budget freed ([perf-lms](../../patches/perf-lms/README.md)) | Final: built |
| **Skip the DNR filter while DNR is off** | saves the remaining ~27k cycles per block with DNR off; differs from stock only in the first 4 ms after switching DNR on, by at most about −47 dB of the DNR output, inside its fade-in | Final: built |
| **DSP sleeps while it waits** (IDLE instead of a busy loop, identical output) | the DSP rests between audio blocks instead of spinning ([perf-idle](../../patches/perf-idle/README.md)); any effect on current draw has not been measured | Final: built |
| **Faster Wiener NR** (FFT and division reworked, bit-identical FFT) | worst block 249.7k → 213.0k cycles (NORMAL) and 119.7k → 103.6k (FAST) | Final: built |

The figures are cycle counts in the project's model of the DSP, not hardware timing
([analysis/perf/NOTES.md](../../analysis/perf/NOTES.md),
[WS10 brief](../workstreams/WS10-performance.md)). A bench timing check is planned.

## Before and after

| | stock | with this firmware |
|---|---|---|
| Noise reduction on voice | LMS, 15 levels; behaves differently on weak and strong signals | Wiener NR, level-independent, two response speeds (final) |
| Noise reduction on CW and data | LMS, stock tables | FTDX10 parameters and scaling (release 1); NLMS (final) |
| Choice of noise reducer | none | menu 162: AUTO, WIENER or LMS (final) |
| Notch speed | fixed | menu 161: SLOW, NORMAL, FAST (final) |
| Waterfall colours | 29 steps | 64 steps, from full 10-bit samples |
| Waterfall level window | fixed | reference level and range, menus 155–156 (final) |
| Spectrum trace | raw | raw, averaged or peak-hold, menu 157 (final) |
| Narrowest scope span | 50 kHz | 5 kHz |
| Screen layouts | one | five Classic layouts by tap, plus the New layout (final) |
| ATT, IPO, TUNER, SPLIT, VOX on screen | through soft keys you assign | tap-to-toggle tiles in the New layout (final) |
| AGC, NB, DNR on screen | only on an assigned soft key | status in the New layout (final) |
| Transmit ranges | fixed by region | stock, unless you turn on menu 154 (final) |
| Firmware identity over CAT | none | `YI;` |
| DSP time in the DNR filter, per block | 179,870 cycles | 26,795 cycles, or none with DNR off (final, emulator figure) |

## Which chip does what

The FT-991A has three processors, each with its own firmware and its own Yaesu updater.

| chip | what it runs | release 1 | final release adds |
|---|---|---|---|
| **MAIN** | front panel, menus, CAT, transmit limits | scope spans 5/10/20 kHz, CAT `YI`, the menu extension | menus 154–162, extended TX, the settings the display and DSP need, tile keys, AGC/NB/DNR status, PO in transmit |
| **DSP** | receive and transmit audio | DNR v2 stage A | Wiener NR, NLMS, new DNF, the performance work |
| **TFT** | display, scope, touch | 64-step waterfall, 10-bit samples, trace modes | Classic layouts 1–5, the New layout, the `EXT TX` label |

## The trade-offs, honestly

- **Bench testing is still under way.** Most features have only been proven in tests and
  emulators. Release 1 ships only after the maintainer's bench round passes; the final
  release only after its own.
- **Wiener NR adds delay**: 41 ms (NORMAL) or 20 ms (FAST), against about 3 ms for the
  LMS. Fine for voice, noticeable for fast CW, which is why AUTO keeps the LMS family for
  CW and data.
- **Wiener NR and steady tones.** A carrier present from switch-on is treated as noise
  and turned down with it. Keyed CW is not affected, but a wanted steady tone is. Use
  the notch (DNF) for heterodynes, and `LMS` in menu 162 if you prefer.
- **Wiener NR's lab results are synthetic.** They use a model of speech, not real
  recordings; a listening check on the radio is part of the bench round.
- **Stage A's scaling is a trade.** In the lab model, the −10 dB input scaling that buys
  about 10 dB of headroom also costs about 10 dB of sensitivity at low signal levels:
  the same trade-off the FTDX10 makes.
- **Blank span labels.** At 5, 10 and 20 kHz the two span labels under the scope are
  blank, because the display has no artwork for them. The markers are correct.
- **The waterfall colour legend** in the backdrop artwork still shows the stock 29-step
  ramp.
- **The version screen does not change.** Images keep the stock version numbers; use
  `YI;` to tell them apart.
- **A MAIN update clears your memories and settings**, as any Yaesu MAIN update does.
- **Settings clones copy extended TX.** Cloning settings from a radio with menu 154 on
  turns it on in the receiving radio without the confirmation step. Check for the
  `EXT TX` label after cloning; a menu reset turns it off.

## What does not change

- **Your transmitted signal**, unless you turn on extended TX. Transmit audio
  processing is not a target of any feature.
- **Transmit limits**, with menu 154 OFF (the default): exactly stock, checked
  exhaustively by the tests.
- **AGC, contour and the CW APF** stay stock. The lab compared AGC and contour with a
  newer radio's versions and recommended keeping the FT-991A's own, and found that the
  stock CW APF already does better on its skirts than the alternative studied.
- **Every stock menu item, CAT command and key**, except that `EX116` accepts three more
  span values, and the unused stub command `BG` (which only ever answered `?;`) is
  replaced by `YI`.
- **The C4FM processor**: not touched.
- **The way back**: Yaesu's official files and updaters restore stock, chip by chip.

## Why you can trust the build

- **No Yaesu firmware is distributed.** You download it from Yaesu; the project ships
  only text patch sets and a tool ([ADR 0008](../adr/0008-release-bundle.md)).
- **Byte-for-byte reproducible.** The tool refuses to build unless your official file
  matches by SHA-256, and refuses again unless the result matches the image the
  maintainer tested.
- **Small and auditable.** Every patch set lists each changed address with its stock and
  new value, and the build refuses any change outside the declared ranges
  ([patches/](../../patches/README.md)).
- **Proven against stock.** Performance rewrites are shown bit-identical to Yaesu's code
  by running both in the project's own emulators.
- **Open quality gates.** Every change passes linters, type checks, 100 % branch
  coverage, mutation testing and a firmware guard before it merges
  ([CONTRIBUTING.md](../../CONTRIBUTING.md)).
- **Safety rules in writing.** [SAFETY.md](../../SAFETY.md) governs extended TX and
  rollback.

## Glossary

| term | meaning |
|---|---|
| **MAIN** | the radio's main processor: front panel, menus, CAT, transmit limits. |
| **DSP** | the digital signal processor: receive and transmit audio, noise reduction, notch. |
| **TFT** | the colour touch display and its processor: scope, waterfall, meter, touch. |
| **CAT** | Computer Aided Transceiver: the command set logging and digital-mode software use to control the radio. |
| **DNR** | Digital Noise Reduction, the radio's receive noise reducer (levels 1–15). |
| **LMS** | Least Mean Squares: the adaptive filter behind the stock DNR. Low delay; good at bringing out tones such as CW. |
| **NLMS** | normalised LMS: scales its learning rate by the signal's power, so it behaves the same on weak and strong signals and stays stable on strong ones. |
| **Wiener NR** | a noise reducer that splits the audio into frequency bands, estimates the noise in each, and turns each band down by how much noise it holds. Good on broadband noise in voice. |
| **DNF** | Digital Notch Filter: removes steady tones such as heterodynes. |
| **Cycles** | the DSP's unit of work. It has 1,474,560 cycles for each 4 ms block of 48 audio samples. |
