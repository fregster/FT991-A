# Novice walkthrough: working notes

Working notes from a guided build-and-flash session, kept so they can be turned into a
step-by-step guide for someone new to this project (`NOVICE-GUIDE.md`, to follow). Each
note says whether it was **seen** in this session, **from the docs**, or a
**correction** from the maintainer. Corrections win over everything else.

Repository state: public `main` at `1cf5a86` (Batch 4 release candidate).

Maintainer corrections and decisions are collected in the
[log at the end](#corrections-and-decisions-log).

## 1. Tools on the PC

- **Seen:** the PC had Python 3.14 but no `uv`, so the documented `uv sync` /
  `uv run ft991a …` commands did not work as written.
- **Seen:** `ft991a` has no run-time dependencies (`dependencies = []`), so it can be run
  straight from a source checkout with plain Python 3.12+ and no downloads. A novice guide
  should still lead with the supported route (install `uv`, or `pip install` the release
  wheel) and mention running from source only as a fallback.
- **From the docs:** release users install the wheel with
  `python -m pip install ft991a-<version>-py3-none-any.whl` and get an `ft991a` command
  (`docs/release/README.md` §2).

## 2. Getting the stock files

- **From the docs:** the official MAIN V02.07, DSP V01.12 and TFT V02.00 files come from
  the FT-991A product page on yaesu.com (Files tab), each zip with its updater.
- **Seen:** the three stock files hashed exactly to the pins in `known_files.py`, and
  `ft991a identify` named each one. A novice should run `identify` before anything else:
  if it does not name the file, stop.
- **Seen:** the updaters (`YFSW024.exe` for MAIN, and the DSP and TFT updaters) are
  *not* part of the stock firmware files themselves. They come only from the Yaesu zips,
  and their SHA-256 must be checked against `flash-main` / `flash-dsp` / `flash-tft` §2:
  - MAIN `YFSW024.exe`: `039f6b51…bbb24`
  - DSP updater: `07ca8d4d…c6a95`
  - TFT updater: `56c762cf…32c7a`
- **Seen:** in the downloaded MAIN zip (`FT-991A_MAIN_V0207.zip`) the extracted folder
  held the `.SFL` and the PDF guide but **not** `YFSW024.exe`, although the zip contains
  it (667 136 bytes). Windows Defender showed no detection, so the likely cause is that
  the file was simply not extracted (inferred). Pulling it out of the zip again gave the
  pinned hash. Guide text: "If `YFSW024.exe` is missing after you unzip, open the zip
  again and extract it on its own; then check its hash."
- **Seen:** the official update guide PDF (`FT-991A_Firmware_Ver_Up_Manual_ENG_2405-C.pdf`)
  ships inside the MAIN zip. Point novices at it by name.
- **Tip:** keep stock files in their own folder (for example `firmware/stock/` inside the
  checkout, which git ignores) and never mix them with built images. Every image has the
  same file name as its stock file, so the folder is the only thing telling them apart.

## 3. Building

- **Seen:** the build commands in `docs/bench/PLAN.md` ("Before the round") build every
  image. Each build prints the SHA-256 of the image it wrote.
- **Seen:** all six images (release 1: B-MB, B-DV, B-TB; final: C-MF, C-DF, C-TF)
  matched `release/products.toml` and section 2 of their round checklists on the first try.
- **Seen:** `ft991a verify` passed on every MAIN and DSP image and `ft991a preflight`
  printed `PASS` for all six. Save each preflight report next to its image
  (`build/<image>/preflight.md`); the bench log needs it.
- **Tip:** a hash that does not match is a stop. Do not flash; report it.

## 4. Flashing (to be filled in as we go)

- **From the docs:** one chip per session, MAIN first, and the very first session is a
  stock-to-stock reflash of each chip (round A) to prove the way back works.
- **From the docs:** MAIN program mode: everything unplugged except DC and USB, hold
  [TXW] + [SPLIT] and switch the *external supply* on (not the radio's POWER key). The
  display stays blank.
- **From the docs:** a MAIN update clears memories and settings (the reset in
  `flash-main` 5.6). Save them first.
- **Seen:** each updater keeps its settings in an `.ini` file:
  - `YFSW024.ini` holds the bare COM port number (one byte, here `3`). One also turned up
    in an image folder, so YFSW024 may write it where the image is (inferred).
  - `TFW.ini` holds the COM port (`COM3`).
  - `FW-DSP.ini` holds the COM port **and the last folder it opened an image from**.
  These are per-PC: never copy them around with images. **Novice warning:** FW-DSP
  reopens the last folder, so after a test image it offers that image again. Check the
  folder and the hash before every write, rollback included.
- **Seen:** all three updaters had the pinned hashes: MAIN `YFSW024.exe`, DSP
  `FW-DSP.exe` 2.1.0.3, TFT `TFW.exe` V02.00 (needs .NET Framework 3.5).

## 5. Smoke test and CAT

- **From the docs:** the CAT check is read-only and the **user** runs it; agents never
  send CAT to a real radio (CLAUDE.md rule 3). The assistant first offered to "run it with
  you" and corrected itself: the guide must say the reader runs every radio-facing
  command.
- **Without `uv`**, the CAT client runs from a source checkout as
  `$env:PYTHONPATH="src"; python -m ft991a.cat run --port COM3 --record <file> --label <label>`.
  `run` is read-only unless `--allow-set` is given; never pass that in a smoke test.
- **Seen:** the COM port (COM3 here) can be read from any updater's `.ini`, which saves a
  novice a trip to Device Manager once one update has worked.

## 6. Final images are not release images

- **Seen:** with all three final images in (C-MF, C-DF, C-TF), the display locked up:
  - in CLASSIC, on a tap on the spectrum/waterfall;
  - on selecting menu 159 = NEW. Because 159 is stored in MAIN's EEPROM and sent to the TFT
    at power-on, the radio then booted straight back into the locked New layout.
- **From the docs:** `docs/user/WHATS-NEW.md` already says the drawing code for Classic
  states 2–4 and for the New layout has not landed; the "final" pins are "the parts merged
  so far" (`PLAN.md`, Final products). The lockups fit that (inferred).
- **Guide text:** a novice flashes only the **release products** listed as ready by
  `ft991a release check` (release 1 today: `main-bundle`, `dsp-bundle`, `tft-bundle`),
  never the round-C "final" images, which are bench builds of work in progress.
- **Recovery (from the docs, verified in `patches/menu-display/README.md`):** the full
  reset (hold [F(M-LIST)], press [POWER]) and the menu reset both return 159 to CLASSIC
  and 158 to ORIGINAL. The full reset is done by MAIN, so it works with the display locked.
  TFT update mode is entered from the front panel and does not use the TFT, so a locked
  TFT can still be rolled back with `TFW.exe`.
- **Seen:** after a hard power cycle the radio then stuck on the `YAESU` start screen.
  Decision: roll back the TFT first (the order `round-c-tft` §7 gives: TFT, DSP, MAIN).
- **Guide text:** TFW wants the updater and the `.bin` in one short, local folder that is
  not cloud-synced (official guide; `flash-tft` 5.3). A checkout under OneDrive does not
  qualify, so copy both to something like `C:\ft991a-flash\tft-stock\` and hash-check them
  there.
- **Seen:** the maintainer reflashed the TFT with the release 1 image W (`tft-waterfall`,
  SHA-256 `363789e9…6c06`, the same bytes as `tft-bundle`) instead of stock, and the radio
  booted normally again. So a known-good modified TFT also recovers a hung one; stock is
  still the documented rollback. Radio now: MAIN MF, DSP DF, TFT W.
- **Seen:** with MAIN MF, DSP DF and TFT W, DNR failed on receive: enabling DNR killed
  the audio until a reboot (DNR off did not bring it back); with DNR on at boot, CW had
  pulsing sounds and LSB faded to silence. DF had skipped its own gate (P1 `perf-dsp`)
  and contains sets marked not for release. Second confirmation of the lesson above: a
  novice flashes release products only.
- **Guide text:** "If the audio disappears or pulses after a DSP update, write down what
  you did, record a short clip if you can, then roll the DSP back to stock. Do not keep
  trying settings." Recordings stay off the repository; list them with their SHA-256 in
  the log.
- **Docs gap:** `flash-tft` §7.4 assumes MAIN is stock ("Because MAIN is stock, the update
  mode should still be reachable"). With a modified MAIN, `round-c-tft` §7 says: if a TFT
  or DSP update fails through it, flash MAIN to stock first and retry. The guide should
  say so in one place.
- **Existing guide:** `docs/user/INSTALL.md` is already a user-facing install guide. The
  novice material from these notes should go into it (and its "If something goes wrong"
  section), not into a second guide.

## Corrections and decisions log

- **Maintainer, 2026-12-05:** always `git pull` before building any firmware image, so the
  build uses the latest patches and pins. Guide text: "Before every build, update your
  checkout (`git pull`) and note the commit you built from in the bench log."

- **Maintainer, 2026-12-05:** tooling and documentation from this session may be committed
  to the public repo or the private firmware repo, as fits. Plan: the receive-audio
  capture script (winmm, capture device only) and the receive-only CAT experiment driver
  go into the public repo under `tools/bench/` with a short how-to; the bench logs and the
  novice notes go in with the `ws9-novice-guide` branch. Recordings are not tooling: they
  hold other amateurs' voices and callsigns, so they stay off the public repo; whether the
  private repo keeps them is a separate decision. Also agreed: a sub-agent with CAT access
  collects an SSB and FT8 receive corpus (DNR off, plus short DNR-on comparisons labelled
  with the DSP image).

- **Maintainer, 2026-12-05:** granted the assistant USB CAT access to the radio on COM3
  for this session, "Do not tx". This is a maintainer exception to CLAUDE.md rule 3 for
  this session only, not a change to the rule. Scope applied: CAT only through
  `ft991a.cat` (its deny-list blocks TX, MX, AC, KY, PB, PS and the service codes); no
  `key()`; never VOX on (`VX1`) or break-in; reads freely; sets only for receive
  settings (DNR on/off and level, menus 160–162, mode, VFO frequency). One agent at a time
  on the port. Also approved: installing `uv` and the locked dev dependencies, and building
  the pinned GNU binutils (tic6x, sh, h8300) in WSL Ubuntu.
- **Maintainer, 2026-12-05:** asked the assistant to act as director, with one sub-agent
  fixing the final-DSP DNR faults and one investigating the final-TFT lockups.

- **Maintainer, 2026-12-05:** flashed the final MAIN image (`build/C-MF`, SHA-256
  `53964b0c…3318`) straight away instead of the stock-to-stock drill (A-M). The radio
  starts. This departs from `PLAN.md`: round A (prove the rollback) and round B were
  skipped, and round C puts MAIN in **last**, after the final TFT and DSP. Consequences
  noted for the guide:
  - Extended TX (menu 154) must stay OFF until the final TFT (`C-TF`) is in, because only
    that TFT draws the `EXT TX` indicator (`SAFETY.md`, `round-c-main` §4.4).
  - With the stock DSP, the final MAIN's mode-class signal has no DSP side to use, so
    DNR AUTO behaves like stage A until `C-DF` is in (from the B3 notes; inferred).
  - YFSW024 writing a modified image and the radio booting is good evidence the MAIN write
    path works on this PC and cable, but the rollback (stock over a modified image) is
    still unproven until it is done once.
  - Guide text should present the plan order as the safe default, and say plainly what
    you give up by skipping it.

- **Maintainer, 2026-12-05:** the Yaesu updaters were on the Desktop, not in the
  firmware download folders. Decision: keep them in the private bench repo too, so a bench
  PC needs one checkout. They went on its `bench-builds` branch under `updaters/`, not on
  `main`: the private `main` README says no executables belong there, and CI checks
  `main` out for the golden tests. For the public guide this means: "keep the three
  updaters and three stock files together in one folder you control, hashes checked".
