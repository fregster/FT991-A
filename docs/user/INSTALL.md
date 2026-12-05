# Installing the custom firmware, and going back to stock

This guide is for FT-991A owners who want to try the project's firmware. You do not need
to be a programmer, but you do need to be comfortable typing a few commands, following
a checklist carefully, and using Yaesu's own update tools.

What the firmware changes, and why you might want it, is in
[What's new](WHATS-NEW.md). This guide covers how to install it and how to remove it.

> **Not available to download yet.** No release has been published. The release
> workflow exists but is switched off on the public repository until the maintainer
> enables it ([docs/release/README.md](../release/README.md)). This guide describes how
> installation will work, so you can read it in advance. When a release appears on the
> project's GitHub **Releases** page, its notes will name the exact files and products.

> **Independent community project.** This project is not affiliated with, endorsed by
> or supported by Yaesu. "Yaesu" and "FT-991A" are used only to identify the radio the
> software is for. Yaesu cannot help you with modified firmware.

## Contents

- [Read this first: safety](#read-this-first-safety)
- [How it works, in one minute](#how-it-works-in-one-minute)
- [What you need](#what-you-need)
- [Step 1: download and check the files](#step-1-download-and-check-the-files)
- [Step 2: install the ft991a tool](#step-2-install-the-ft991a-tool)
- [Step 3: build your image](#step-3-build-your-image)
- [Step 4: flash, one chip at a time](#step-4-flash-one-chip-at-a-time)
- [Step 5: check the radio](#step-5-check-the-radio)
- [Going back to stock](#going-back-to-stock)
- [If something goes wrong](#if-something-goes-wrong)
- [FAQ](#faq)
- [Glossary](#glossary)

## Read this first: safety

Flashing firmware always carries some risk. Read [SAFETY.md](../../SAFETY.md) in full
before you start. In short:

- **You could brick the radio.** A failed or interrupted write can leave a chip unable to
  start. Normally you recover by flashing Yaesu's stock file again with Yaesu's updater
  ([Going back to stock](#going-back-to-stock)). The project has **not yet proved** on a
  radio that every recovery path survives every bad image. If the update tool cannot
  reach the radio at all, the only remaining route is Yaesu service. The display (TFT)
  is the most delicate chip: it has no integrity check of its own, and a damaged display
  loader needs Yaesu service or hardware-level repair
  ([flash-tft](../bench/flash-tft.md), Safety section).
- **Never flash when the power might fail.** Use a stable 13.8 V supply that can deliver
  at least 25 A. Do not flash during a thunderstorm, on a generator or battery that might
  sag, or on a laptop that might go to sleep. Turn off PC sleep and USB selective
  suspend. Never touch the cable or the supply while a write is running.
- **Flash one chip at a time**, and check the radio works before you change the next one.
- **Keep Yaesu's official files.** They are your way back. Keep them, and the updaters,
  in a safe place.
- **Your warranty.** Modified firmware may void your warranty and is not supported by
  Yaesu. Assume it does.
- **Test transmit into a dummy load first.** After installing a new MAIN or DSP image,
  make your first transmissions into a 50 Ω dummy load rated for at least 100 W, never
  into an antenna and never into test equipment that is not protected. The DSP shapes
  your transmit audio, so a fault there could produce a distorted or wide signal
  ([tx-sanity](../bench/tx-sanity.md)).
- **Extended TX is your legal responsibility.** The final release includes an optional
  menu item (154) that lets the radio use wider transmit ranges. It is **off by
  default**, takes a deliberate two-step confirmation to turn on, and shows a magenta
  `EXT TX` label on screen while it is on. It changes what the radio permits, not what
  the law permits: transmitting outside your licence privileges is illegal in most
  countries. See [SAFETY.md](../../SAFETY.md), "Extended TX ranges".
- **FT-991A only.** Never flash these images onto the original FT-991 or any other radio.

**Stop and go back to stock** if the audio is distorted, has tones or howls, or drops
out; if the display, menus or CAT behave strangely; or if the radio does not start
normally.

## How it works, in one minute

The project never distributes Yaesu firmware. Instead:

1. You download the **official firmware and updaters** from the FT-991A product page on
   yaesu.com (the Files tab), exactly as you would for a normal Yaesu update.
2. You download the project's **release**: a small tool (`ft991a`) and a bundle of
   **patch sets**, which are text files describing exactly which bytes change.
3. On your own PC, the tool **builds** your custom image from Yaesu's file plus the
   patch sets.
4. You **flash** that image with **Yaesu's own updater**, as for any update.

Why this way:

- **Legal and licensing.** Yaesu's firmware is Yaesu's. The project has no right to
  redistribute it, or anything that contains it, so it never does
  ([ADR 0001](../adr/0001-no-vendor-binaries.md), [ADR 0008](../adr/0008-release-bundle.md)).
- **Integrity.** Every file is checked by its SHA-256 fingerprint. The tool refuses to
  build unless your Yaesu file is exactly the official version it was made for, and
  refuses again unless the image it builds is **byte-for-byte identical** to the image
  the maintainer tested on a real radio. You flash exactly what was tested, or nothing.
- **A guaranteed way back.** Because you used Yaesu's official file and Yaesu's
  updater, going back to stock is just a normal update with the official file.

## What you need

| what | why |
|---|---|
| FT-991A (not the FT-991) | the only supported radio |
| Stable 13.8 V supply, at least 25 A, with a switch you can reach | the MAIN update mode is entered by switching the supply on |
| A **Windows 10 or 11** PC | Yaesu's updaters run only on Windows |
| Yaesu's FT-991A **virtual COM port driver** (CP210x), installed **before** you first plug in the cable | the updaters talk to the radio through it |
| **.NET Framework 3.5** on that PC | needed by the display updater (TFW) |
| A USB A-B cable, plugged straight into the PC (no hub) | |
| **Python 3.12 or newer** on any PC (Windows, macOS or Linux) | runs the `ft991a` tool that builds your image |
| A 50 Ω **dummy load** rated for at least 100 W | first transmit test after a MAIN or DSP change |
| The official FT-991A files from yaesu.com, Files tab | see the table below |

You build on any computer that has Python; you flash on Windows. Many people will do
both on the same Windows PC.

The official files the tool accepts, each identified by SHA-256 (the full values are in
[`known_files.py`](../../src/ft991a/known_files.py) and the flash procedures):

| chip | official file | version | its updater |
|---|---|---|---|
| MAIN | `AH067_V0207.SFL` | V02.07 | `YFSW024.exe` |
| DSP | `AH067_V0112.dat` | V01.12 | `FW-DSP.exe` |
| TFT (display) | `TFT_AH067M_V02-00.bin` | V02.00 | `TFW.exe` (needs .NET 3.5) |

If Yaesu has published a newer version than these, the tool will not accept it. Use the
versions above.

Also download and read Yaesu's **"FT-991A Firmware Ver Up Manual"** from the same Files
tab. It is the authority on the update procedure for each chip; this guide adds the
checks the project needs around it.

## Step 1: download and check the files

From the project's GitHub **Releases** page, download the three files of one release:

| file | what it is |
|---|---|
| `ft991a-<version>-py3-none-any.whl` | the `ft991a` tool |
| `ft991a-patches-<version>.zip` | the bundle: patch sets, `SAFETY.md`, the release guide, fonts for the display |
| `SHA256SUMS` | the fingerprints of the two files above |

Check the fingerprints. If any check fails, **stop** and do not use the files.

- **Windows (PowerShell):** `Get-FileHash -Algorithm SHA256 <file>`, then compare the
  result with the line for that file in `SHA256SUMS`.
- **macOS:** `shasum -a 256 -c SHA256SUMS`
- **Linux:** `sha256sum -c SHA256SUMS`

Optionally, if you have GitHub's `gh` command installed, you can also check that
GitHub's own release workflow built the files:

```sh
gh attestation verify ft991a-patches-<version>.zip --repo fregster/FT991-A
gh attestation verify ft991a-<version>-py3-none-any.whl --repo fregster/FT991-A
```

## Step 2: install the ft991a tool

The tool needs **Python 3.12 or newer**.

**On Windows**, the simplest path is:

1. Install Python from python.org (3.12 or newer). In the installer, tick
   **"Add python.exe to PATH"**.
2. Open **PowerShell** in the folder where you saved the release files and run:

   ```sh
   py -m pip install ft991a-<version>-py3-none-any.whl
   ```

3. Check it works: `ft991a --version`. If Windows says the command is not found, close
   and reopen PowerShell; the installer's PATH change only applies to new windows.

**On macOS or Linux**:

```sh
python3 -m pip install ft991a-<version>-py3-none-any.whl
ft991a --version
```

The tool uses only Python's standard library, needs no internet access, and never talks
to the radio. It only reads files and writes files.

## Step 3: build your image

**Check your official files.** For each official file you plan to use:

```sh
ft991a identify AH067_V0207.SFL
```

It must name the file as the stock MAIN V02.07, DSP V01.12 or TFT V02.00 file. If it says
`unknown (not a pinned file)`, you have the wrong file: download it again from Yaesu.

**Choose your products.** You flash one image per chip, so choose **one product per
chip**. Most people should take the bundle for each chip:

| product | chip | release | what it holds |
|---|---|---|---|
| `main-bundle` | MAIN | 1 | scope spans 5/10/20 kHz, the `YI` build-ID CAT command, the menu extension |
| `dsp-bundle` | DSP | 1 | DNR v2 stage A |
| `tft-bundle` | TFT | 1 | 64-step waterfall, full-range window, averaged trace |

The release-1 bundles work with stock firmware, or with each other, in the other two
chips, so you can install one, two or all three. The final release will have its own
products, one per chip, that are meant to be installed **together**; its release notes
and `release-manifest.json` (inside the bundle) say which products need which.

**Build.** Keep your official files and your built images in **different folders**,
because the built image has the same file name as the official one. For example, put the
official files in a folder called `stock`, and build into a folder called `custom-main`:

```sh
ft991a release build ft991a-patches-<version>.zip main-bundle --stock stock/AH067_V0207.SFL -o custom-main
ft991a release build ft991a-patches-<version>.zip dsp-bundle --stock stock/AH067_V0112.dat -o custom-dsp
ft991a release build ft991a-patches-<version>.zip tft-bundle --stock stock/TFT_AH067M_V02-00.bin -o custom-tft
```

The tool **refuses, and writes nothing**, unless:

- your official file is exactly the one the product was made for;
- every patch set in the bundle is exactly the one the release recorded;
- every font the display image needs is in the bundle and is the pinned file;
- the image it builds is byte-for-byte the image the maintainer tested.

When it succeeds, it prints the image's SHA-256 and says it matches the release.
**Compare that value with the release notes.** The output folder then holds the image,
with the official file name, and a `manifest.json` that records how it was built.

For MAIN and DSP images you can also run `ft991a verify` on the built file as an extra
check of its structure and checksums (it does not cover the display image):

```sh
ft991a verify custom-main/AH067_V0207.SFL
```

## Step 4: flash, one chip at a time

Flash with **Yaesu's own updater**, following Yaesu's "FT-991A Firmware Ver Up Manual"
for that chip. The project's bench procedures give the same steps with every check the
maintainer uses, and are worth reading before you start:
[flash-main](../bench/flash-main.md), [flash-dsp](../bench/flash-dsp.md),
[flash-tft](../bench/flash-tft.md).

### Before every flash

1. **Restart the radio.** Switch it off and on again before you start, so the update
   begins from a clean start.
2. **Save your memories and settings.** A MAIN update ends with a reset that **clears
   every memory and setting**. Save them with your usual programming software, or write
   them down. DSP and TFT updates keep them.
3. **Check the updater** against the SHA-256 in the flash procedure for its chip.
4. **Use a short local folder** that is not synced to a cloud service (OneDrive, Dropbox
   and similar), for example `C:\ft991a\custom-tft`, and put the updater in it together
   with the image. Yaesu's guide asks for the updater and the file to be in the same
   folder.
5. **Check the file you browse to**, every time: right folder, right SHA-256.
6. Disconnect every cable from the radio except DC and USB. Put a 50 Ω termination on
   the antenna socket, or leave it empty.
7. Close any PC program that can key the radio (logging, digital modes, CAT tools).

### The order

Install in this order, one chip per sitting if you like, checking the radio after each:

1. **TFT (display)**
2. **DSP**
3. **MAIN last**

Why MAIN last: the DSP and TFT updates pass *through* the MAIN chip, so you change MAIN
only once the other two are done, and the update path you rely on stays the one that has
just worked. In the final release there is a second reason: the MAIN image with
extended TX must only go in once the display that shows its `EXT TX` label is already
in the radio ([SAFETY.md](../../SAFETY.md)).

### How each chip enters update mode

These are the key combinations the bench procedures use. Yaesu's manual is the authority;
if yours differs, follow Yaesu's.

| chip | updater | how to enter update mode | after the write |
|---|---|---|---|
| TFT | `TFW.exe` | hold **[F(M-LIST)] + [BAND] + [MODE]** and press **[POWER]** | wait for the completion message; then switch off, disconnect USB, switch on |
| DSP | `FW-DSP.exe` | hold **[F(M-LIST)] + [MENU(SETUP)] + [BAND]** and press **[POWER]** | wait for "OK?"; then switch off, disconnect USB, turn the AF gain down, switch on |
| MAIN | `YFSW024.exe` | with the external supply **off**, hold **[TXW] + [SPLIT]** and switch the **external supply** on (do not use the POWER key); the display stays blank | wait for "OK?"; switch the supply off, disconnect USB, switch the supply on, then **reset: hold [F(M-LIST)] and press [POWER]** (this clears memories and settings) |

In every updater, choose the radio's **Enhanced** COM port (Device Manager shows its
number).

**Make sure you are in the right mode.** The three update modes look alike. In the TFT
mode, if `TFW` sits at "wait for update respose..." and **0 bps** with no progress, the
radio is in the wrong mode and nothing has been written. On the bench, the DSP update
mode shows the **VFO-A LED red** and the C4FM update mode shows it **green**. Switch off,
remove DC, and enter the mode again.

**Never interrupt a write.** If a write fails or stops part way, do not power-cycle in a
hurry. Follow [If something goes wrong](#if-something-goes-wrong).

## Step 5: check the radio

After each chip:

1. Switch on and check the radio starts normally, receives, and the display and touch
   keys respond.
2. Show the **version screen**: hold **[A=B] + [A/B]** and press **[POWER]**. The
   versions still read MAIN V02.07, DSP V01.12 and TFT V02.00. **This is expected:** the
   project's images keep the stock version numbers. To check that a MAIN image is the
   custom one, send the CAT command `YI;` from a terminal or logging program: the custom
   MAIN answers `YI01CATID001;`, a stock MAIN answers `?;`.
3. Spend ten minutes listening on a few bands and modes, with DNR off and on, and check
   the menus and the scope. The project's own checklist is
   [smoke-test](../bench/smoke-test.md).
4. After a **MAIN or DSP** change, make your first transmission **into the dummy load**
   at low power, and listen to your signal on a second receiver if you can.
5. Re-enter your saved memories and settings once everything works.

## Going back to stock

Going back is a normal Yaesu update with the **official** file for that chip: same
updater, same steps as [Step 4](#step-4-flash-one-chip-at-a-time), but browsing to the
official file in your `stock` folder instead of the custom one.

- Roll back in this order: **TFT, then DSP, then MAIN**. MAIN carries the update path
  for the other two, so it goes back last.
- If you used extended TX, **set menu 154 to OFF first**, before you change anything.
- After the MAIN rollback, do the reset (hold [F(M-LIST)], press [POWER]). It clears
  memories and settings, so save them first. Items 154 and up disappear from the menu.
- Check the version screen shows MAIN V02.07, DSP V01.12 and TFT V02.00, and that `YI;`
  now answers `?;`.

You can also roll back just one chip. The release-1 images each work with stock in the
other chips. For the final release, follow its notes: some products only work as a set.

## If something goes wrong

- **The updater cannot connect, or the radio does not enter update mode.** Nothing has
  been written yet. Check the Enhanced COM port number, the driver (unplug and replug
  the cable and look in Device Manager), .NET 3.5 for TFW, and try another USB port on
  the PC. Switch off, remove DC, and try once more.
- **A write fails or stops part way.** Follow Yaesu's advice once: disconnect DC,
  switch the supply off, close the updater, and start again from the beginning. If the
  second attempt also fails, flash the **official** file for that chip.
- **The TFW progress bar stops.** Do not switch off while TFW still shows a transfer in
  progress. If it is stalled for five minutes, close TFW, switch off with DC removed,
  and flash the **official** display file. Only the completion message counts as
  success.
- **The radio boots but misbehaves** (audio distorted, howls, no receive audio, strange
  display or menus): go back to stock for the chip you just changed.
- **The official file will not go back in either.** Stop. Do not try other key
  combinations or other tools: further attempts can make it worse. Write down everything
  you saw (the updater's last message, how far the progress bar got) and ask on the
  project's GitHub issues. Yaesu service can reprogram the radio; this project has no
  other recovery tool.

## FAQ

**Can I go back to stock?**
Yes. Flash Yaesu's official file for each chip with Yaesu's updater, as in
[Going back to stock](#going-back-to-stock). Keep the official files for this reason.

**Does it change how my radio transmits?**
None of the features is designed to change your transmitted signal. The new noise
reduction works on receive audio. The one feature that changes transmit is **extended
TX** (menu 154, final release), and it is **off unless you turn it on**; with it off,
the transmit limits are exactly stock. Every MAIN and DSP image is still checked into a
dummy load on the bench, and you should do the same before going on air.

**Will my settings survive?**
- **MAIN update or rollback:** no. The reset after a MAIN update clears all memories and
  settings. Save them first and restore them afterwards.
- **DSP or TFT update:** yes. They do not reset the radio, and your memories and settings
  are kept. Restart the radio before you flash.
- **New menu items** (154 and up) start at their defaults, which behave like stock:
  extended TX OFF, ORIGINAL scope layout, CLASSIC display style, AUTO noise reduction.

**Can I install only some of it?**
Yes, with release 1: each chip's bundle works with stock in the other chips. The final
release's images are designed to go in as a set; its notes will say so.

**Will my radio show a different firmware version?**
No. The images keep the stock version numbers. Use `YI;` (MAIN), or look for the new
features, to tell custom from stock.

**I cloned settings from another radio. Is that safe?**
Settings clones copy the menu block, including the extended-TX setting, without the
confirmation step. After cloning, check whether the `EXT TX` label is showing at the top
right of the screen. A menu reset turns it off ([SAFETY.md](../../SAFETY.md)).

**Do I need a Mac or Linux PC?**
No. Yaesu's updaters need Windows, and the `ft991a` tool runs on Windows too. You can
build on a Mac or Linux PC and copy the image to Windows for flashing if you prefer.

**Who do I ask for help?**
The project's GitHub issues. Not Yaesu: this firmware is not theirs.

## Glossary

| term | meaning |
|---|---|
| **MAIN** | the radio's main processor. It runs the front panel, menus, CAT, transmit limits, and the update path for the other two chips. Its firmware file ends in `.SFL`. |
| **DSP** | the digital signal processor. It produces receive and transmit audio, including noise reduction and the notch filter. Its file ends in `.dat`. |
| **TFT** | the colour touch display and its own processor: scope, waterfall, meter, touch keys. Its file ends in `.bin`. |
| **CAT** | Computer Aided Transceiver: the serial command set logging and digital-mode software use to control the radio (for example `FA;` to read the frequency). |
| **DNR** | Digital Noise Reduction: the radio's receive noise reducer, levels 1–15. |
| **LMS / NLMS** | Least Mean Squares: the adaptive filter behind the stock DNR. NLMS (normalised LMS) scales its learning rate by the signal's power, so it behaves the same on weak and strong signals. |
| **Wiener NR** | a noise reducer that works on the spectrum: it estimates the noise in each frequency band and turns each band down by how much noise it holds. Used for voice. |
| **DNF** | Digital Notch Filter: removes steady tones such as heterodynes. |
| **SHA-256** | a fingerprint of a file. Two files with the same SHA-256 are, for all practical purposes, identical. |
| **Bundle** | the release zip: patch sets, not firmware. |
| **Product** | one image the tool can build for one chip, such as `main-bundle`. |
| **Dummy load** | a resistor that absorbs transmit power without radiating it. |
