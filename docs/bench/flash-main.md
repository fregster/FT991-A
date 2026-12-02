# Bench procedure: flash MAIN and roll back

| field | value |
|---|---|
| ID | flash-main |
| Version | 2 |
| Owner | WS9 D9.1 |
| Targets | MAIN |
| Radio activity | flash |
| Needs first | none |
| Status | draft |

## Safety

**General.** Agents wrote this procedure; only the human maintainer runs it. Use a stable
13.8 V supply that can deliver at least 25 A. Stop at once if the radio gets hot, smells,
draws unusual current or behaves in a way you do not understand; stopping is always
allowed. Keep the official stock files and updaters, with their hashes checked, on the PC
before you start.

**Flashing.** Flash one CPU at a time, with the official Yaesu updater, on a Windows PC
with the FT-991A USB driver installed. Check the image and updater hashes first (section
2). Disable PC sleep and USB selective suspend, and do not touch the cable or the supply
while a write is running. If a write fails or stops part way, do not power-cycle in a
hurry: follow the procedure's stop conditions and section 7. A MAIN reset after a MAIN
update clears all memories and settings: save them before you start.

**Receive only.** Do not transmit at any point in this procedure. Turn VOX off, set TX
power to minimum, and close every PC program that can key the radio (logging, digital
modes, CAT tools) except the one the procedure names.

Specific to MAIN:

- **MAIN is the riskiest CPU to change.** MAIN runs the front panel, CAT, the transmit
  limits and both update bridges: the DSP and TFT update modes are entered through code in
  the MAIN application (`analysis/main/dsp_link.md` §1, `analysis/tft/display_options.md`
  §6.1). A MAIN image that boots badly can therefore also block the DSP and TFT recovery
  paths. Keep DSP and TFT stock while testing a MAIN image.
- MAIN's own update mode is entered with keys held while the **external supply** is
  switched on (step 5.3), not with the POWER key. The `.SFL` covers the whole
  0x00000–0x5FFFF application area including the vector table
  (`analysis/main/NOTES.md` §2), so the code that receives the update is not part of the
  image; it is the H8SX's own boot mode or a resident loader [unverified]. The rollback path
  is therefore expected to survive a bad application image, but **this is unverified until
  section 4 step 4 has been done on this radio.**
- Never flash an image that `ft991a verify` rejects, and never flash a MAIN file from a
  third party that is not pinned in `src/ft991a/known_files.py`.

## 1. Purpose

Put a MAIN image on the radio with the official updater YFSW024, and return the radio to
stock MAIN V02.07 the same way. Run with the stock image it is the **rollback drill** that
every MAIN feature procedure needs first; run with a modified image it is the flash step
of that feature procedure.

## 2. Images under test

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S-MAIN** | MAIN | stock V02.07, `AH067_V0207.SFL` | official Yaesu download (FT-991A product page, Files tab) | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **X-MAIN** | MAIN | the image under test | `uv run ft991a build <S-MAIN> <patch sets…> -o build-X`, as the feature procedure says | the feature procedure's section 2, and `build-X/manifest.json` → `output.sha256` |

Updater: `YFSW024.exe` (shipped with V02.07), SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`.

The updater expects the file name `AH067_V0207.SFL`; `ft991a build` writes the image
under that name. Keep stock and built images in **different folders**, and check the hash
of the file in the folder you browse to, every time.

## 3. Equipment and setup

- FT-991A, stable 13.8 V supply with a switch you can reach (the update mode is entered by
  switching the supply on).
- Windows 10 or 11 PC with Yaesu's FT-991A virtual COM port driver (CP210x) installed
  **before** the cable is first connected. Sleep and USB selective suspend off.
- USB A-B cable, plugged directly into the PC (no hub).
- Nothing else connected to the radio: the official guide removes all cables except DC
  and USB. Antenna socket: a 50 Ω termination or nothing.
- The radio's Enhanced COM port number (Device Manager).

## 4. Before you start

1. Read "How to Update the MAIN Firmware" in the official update guide
   (`FT-991A_Firmware_Ver_Up_Manual_ENG_2405-C.pdf`, pages 3–4).
2. **Save the radio's memories and settings.** The reset in step 5.6 clears them all.
   Note them by hand or with your usual programming software. (WS9's CAT client can record
   the memory-channel answers for reference, read-only; it does not write them back.)
3. **Hash checks.** Check the SHA-256 of `YFSW024.exe`, S-MAIN and (if used) X-MAIN
   against section 2. Run `uv run ft991a verify <file>` on S-MAIN and X-MAIN; both must
   pass. Record all three hashes.
   **X-MAIN pre-flight:** run `uv run ft991a preflight build-X/AH067_V0207.SFL --stock
   <S-MAIN> --manifest build-X/manifest.json <patch sets…>` with the patch sets X-MAIN was
   built from, and paste its report into the results log. Any `FAIL` (exit status 1), or a
   run that did not finish, means X-MAIN is not flashed. It checks that S-MAIN is the pinned
   Yaesu file, that X-MAIN is the byte-for-byte rebuild named in the manifest, that every
   changed byte is inside a declared region, that X-MAIN decodes with valid checksums,
   that its preamble and every stock record are kept, that any added record is inside the
   CHECK SUM range, and that the reset vectors are unchanged.
4. **Prove the rollback with stock first.** If this PC, cable and radio have not yet done
   a stock-to-stock MAIN reflash in this session, do section 5 with **S-MAIN** now, then
   run `smoke-test`. Only after that passes may X-MAIN be flashed.
5. Record the firmware versions shown by the radio before you start: hold [A=B] and [A/B]
   and press [POWER]; the version screen shows MAIN, DSP, TFT and C4FM versions. Check DSP
   is V01.12 and TFT is V02.00 (stock). If not, stop: one CPU at a time.

## 5. Steps

5.1. Switch the radio off. Disconnect DC and every other cable from the radio.
   **Record:** time.

5.2. Connect the USB cable between the radio and the PC.

5.3. With the **external supply off**, connect the DC cable. Hold [TXW] and [SPLIT] and
   switch the **external supply** on. Do not touch the radio's POWER key.
   **Expect:** the display stays blank (program mode).
   **Record:** program mode entered yes/no.

5.4. Start `YFSW024.exe`. Click "Configure" and choose the **Enhanced** COM port. Click
   "Browse" and choose the image (S-MAIN or X-MAIN). Check the folder and the hash once
   more. Click "WRITE".
   **Expect:** a progress indication, then "OK?" when the write has finished. Do not touch
   anything while it runs.
   **Record:** the image label, the checksum figure the updater shows if it shows one,
   any message, and the duration.

5.5. Click "OK". Switch the external supply off. Disconnect the USB cable. Switch the
   external supply on.

5.6. **Reset:** hold [F(M-LIST)] and press [POWER]. **Expect:** the radio starts normally
   with the display, after a reset. Then hold [POWER] to switch it off.
   **Record:** boots yes/no; anything unusual on screen.

5.7. Switch on normally. Show the version screen (hold [A=B] and [A/B], press [POWER]).
   **Expect:** MAIN shows the version of the image you flashed (V02.07 for stock; a
   modified image keeps V02.07 unless its patch set changes the version string), DSP
   V01.12, TFT V02.00.
   **Record:** all versions.

5.8. Run `smoke-test`. Re-enter your saved settings only after it passes.

## 6. Stop conditions

Stop and go to section 7 (or, if the updater cannot connect at all, to 7.4) if any of
these happen:

- A hash does not match section 2, `ft991a verify` fails, or (X image) `ft991a preflight`
  fails or was not run. (Do not flash. This is a stop before anything changed; no
  rollback is needed.)
- The display is not blank after step 5.3 (the radio did not enter program mode). Switch
  the supply off and repeat 5.1–5.3 once; if it still fails, stop. Nothing was written.
- YFSW024 reports an error, does not reach "OK?", or the transfer stops part way.
  Follow the official advice once: disconnect DC, switch the supply off, close YFSW024
  and repeat from 5.1. If the second attempt fails, go to section 7 with S-MAIN.
- After 5.6 the radio does not start, resets repeatedly, shows a frozen or blank display,
  or has no front-panel response.
- The version screen does not show the expected MAIN version, or shows DSP or TFT
  versions that changed.
- `smoke-test` fails.
- The radio gets hot, smells or draws unusual current.

On a stop, record it (step, message, what you saw). Do not flash anything other than
S-MAIN until the cause is understood.

## 7. Rollback

7.1. Do section 5 with **S-MAIN** (hash checked again).

7.2. Do the reset (5.6) and check the version screen shows MAIN V02.07, DSP V01.12 and TFT
   V02.00.

7.3. Run `smoke-test`. Restore your saved memories and settings. Record "rollback to
   S-MAIN: done, smoke-test passed".

7.4. **If the radio will not enter program mode or YFSW024 cannot connect**, check the
   Enhanced COM port number, the driver (unplug and replug the USB cable, check Device
   Manager), and try another USB port on the PC. If it still fails, stop: do not try
   other key combinations or tools. Record everything you saw and contact the maintainer
   group before going further. Yaesu service can reprogram MAIN; this project has no
   other recovery path for MAIN, and none is planned.

## 8. Results log

Copy `logs/TEMPLATE.md` to `logs/flash-main-<YYYY-MM-DD>.md`, fill in the common header,
and add:

```
| image | SHA-256 checked | verify passed | program mode | YFSW024 result | boots after reset | versions after (MAIN/DSP/TFT) | smoke-test | stop condition (step) |
|---|---|---|---|---|---|---|---|---|
| S-MAIN (rollback drill) | | | | | | | | |
| X-MAIN | | | | | | | | |
| S-MAIN (rollback) | | | | | | | | |

YFSW024 messages (as shown):
Duration of each write:
Memories saved before and restored after: yes/no
Pre-flight report (X-MAIN): paste the `ft991a preflight` output, and who ran it
```
