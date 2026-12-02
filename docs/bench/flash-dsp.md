# Bench procedure: flash DSP and roll back

| field | value |
|---|---|
| ID | flash-dsp |
| Version | 2 |
| Owner | WS9 D9.1 |
| Targets | DSP |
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

Specific to the DSP:

- **The DSP update goes through MAIN.** DSP write mode is entered by a key combination that
  the MAIN application detects; MAIN then becomes a transparent pipe between the USB
  Enhanced COM port and the DSP's UART boot loader (`analysis/main/dsp_link.md` §1:
  bridge verified, boot-loader role inferred). **Keep MAIN stock** while testing DSP
  images, so that the rollback path is the one proven in section 4.
- The DSP boot loader is resident in the radio and is not in the `.dat`
  (`analysis/dsp/NOTES.md` §7.1). Our patches do not touch it, so a bad DSP application
  image should not block the rollback [inferred; not proven on a radio until section 4
  step 3 has been done].
- FW-DSP does not check the `.dat` header checksum; whatever checks it is in the radio
  [unverified] (`analysis/dsp/NOTES.md` §6). `ft991a verify` is the only integrity check
  you get before the write, so never skip it.
- The DSP produces the receive and transmit audio. A bad DSP image can produce loud audio,
  howls or a distorted transmit signal: keep the speaker volume low for the first power-on,
  and do not transmit until `tx-sanity` has been run.

## 1. Purpose

Put a DSP image on the radio with the official updater FW-DSP, and return the radio to
stock DSP V01.12 the same way. Run with the stock image it is the **rollback drill** that
every DSP feature procedure needs first; run with a modified image it is the flash step of
that feature procedure (for example `dnr-v2a`).

## 2. Images under test

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S-DSP** | DSP | stock V01.12, `AH067_V0112.dat` | official Yaesu download | `56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5` |
| **X-DSP** | DSP | the image under test | `uv run ft991a build <S-DSP> <patch sets…> -o build-X`, as the feature procedure says | the feature procedure's section 2, and `build-X/manifest.json` → `output.sha256` |

Updater: `FW-DSP.exe` 2.1.0.3 (shipped with V01.12), SHA-256
`07ca8d4d1627548dab2d66aa7f0e1f138a8dacdaac030fad42d8856a330c6a95`.

Keep stock and built images in **different folders**; both are named `AH067_V0112.dat`.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply.
- Windows 10 or 11 PC with Yaesu's FT-991A virtual COM port driver installed before the
  cable is first connected. Sleep and USB selective suspend off.
- USB A-B cable, plugged directly into the PC (no hub).
- Nothing else connected to the radio except DC and USB. Antenna socket: a 50 Ω
  termination or nothing.
- The radio's Enhanced COM port number (Device Manager).

## 4. Before you start

1. Read "How to Update the DSP Firmware" in the official update guide
   (`FT-991A_Firmware_Ver_Up_Manual_ENG_2405-C.pdf`, pages 5–6).
2. **Hash checks.** Check the SHA-256 of `FW-DSP.exe`, S-DSP and (if used) X-DSP against
   section 2. Run `uv run ft991a verify <file>` on S-DSP and X-DSP; both must pass.
   Record the hashes.
   **X-DSP pre-flight:** run `uv run ft991a preflight build-X/AH067_V0112.dat --stock
   <S-DSP> --manifest build-X/manifest.json <patch sets…>` with the patch sets X-DSP was
   built from, and paste its report into the results log. Any `FAIL` (exit status 1), or a
   run that did not finish, means X-DSP is not flashed. It checks that S-DSP is the pinned
   Yaesu file, that X-DSP is the byte-for-byte rebuild named in the manifest, that every
   changed byte is inside a declared region, that the container is valid (size, checksum,
   sections inside L2 without overlaps, at most 256 KiB), that the entry point is
   unchanged, and that every stock section is kept in order (growing only into declared
   regions).
3. **Prove the rollback with stock first.** If this PC, cable and radio have not yet done
   a stock-to-stock DSP reflash in this session, do section 5 with **S-DSP** now, then
   run `smoke-test`. Only after that passes may X-DSP be flashed.
4. Show the version screen (hold [A=B] and [A/B], press [POWER]) and record it. MAIN must
   be V02.07 and TFT V02.00 (stock). If not, stop: one CPU at a time.

## 5. Steps

5.1. Switch the radio off. Disconnect DC and every other cable from the radio.

5.2. Connect the USB cable between the radio and the PC.

5.3. Connect DC and switch the external supply on. Hold [F(M-LIST)], [MENU(SETUP)] and
   [BAND] and press [POWER].
   **Expect:** the LED indication the official guide shows for DSP write mode.
   **Record:** write mode entered yes/no.

5.4. Start `FW-DSP.exe`. Click "Configure" and choose the **Enhanced** COM port. Click
   "Browse" and choose the image (S-DSP or X-DSP). Check the folder and the hash once
   more. Click "WRITE".
   **Expect:** a progress indication, then "OK?" when the write has finished.
   **Record:** image label, messages, duration.

5.5. Click "OK". Hold [POWER] to switch the radio off. Click "End". Disconnect the USB
   cable.

5.6. Turn the AF gain down. Switch on normally.
   **Expect:** normal start-up, display, receive noise from the speaker at low volume.
   **Record:** boots yes/no; anything unusual.

5.7. Show the version screen.
   **Expect:** DSP shows V01.12 (a modified image keeps the stock version unless its patch
   set changes it), MAIN V02.07, TFT V02.00.
   **Record:** all versions.

5.8. Run `smoke-test`.

## 6. Stop conditions

Stop and go to section 7 if any of these happen:

- A hash does not match section 2, `ft991a verify` fails, or (X image) `ft991a preflight`
  fails or was not run. (Do not flash; no rollback needed.)
- The radio does not enter DSP write mode (no LED indication). Switch off and repeat 5.1–5.3
  once; if it still fails, stop. Nothing was written. A MAIN that does not enter DSP write
  mode is a MAIN problem: check MAIN is stock.
- FW-DSP reports an error, does not reach "OK?", or the transfer stops part way. Follow
  the official advice once: disconnect DC, switch the supply off, close FW-DSP and repeat
  from 5.1. If the second attempt fails, go to section 7 with S-DSP.
- After 5.6: no start-up, repeated resets, frozen display, **no receive audio**, a howl,
  tone or loud distortion, or audio that is clearly louder or quieter than before.
- The version screen shows a changed MAIN or TFT version.
- `smoke-test` fails.
- The radio gets hot, smells or draws unusual current.

On a stop, record it. Do not flash anything other than S-DSP until the cause is understood.

## 7. Rollback

7.1. Do section 5 with **S-DSP** (hash checked again).

7.2. Check the version screen: MAIN V02.07, DSP V01.12, TFT V02.00.

7.3. Run `smoke-test`. Record "rollback to S-DSP: done, smoke-test passed".

7.4. **If DSP write mode cannot be entered or FW-DSP cannot connect** after a modified DSP
   image, the MAIN bridge should still work, because MAIN is stock. Check the COM port,
   driver and cable; try another USB port. If it still fails, stop. Record everything and
   contact the maintainer group. Do not reflash MAIN to "fix" a DSP problem without
   understanding it first.

## 8. Results log

Copy `logs/TEMPLATE.md` to `logs/flash-dsp-<YYYY-MM-DD>.md`, fill in the common header,
and add:

```
| image | SHA-256 checked | verify passed | write mode | FW-DSP result | boots | RX audio normal | versions after (MAIN/DSP/TFT) | smoke-test | stop condition (step) |
|---|---|---|---|---|---|---|---|---|---|
| S-DSP (rollback drill) | | | | | | | | | |
| X-DSP | | | | | | | | | |
| S-DSP (rollback) | | | | | | | | | |

FW-DSP messages (as shown):
Duration of each write:
Pre-flight report (X-DSP): paste the `ft991a preflight` output, and who ran it
```
