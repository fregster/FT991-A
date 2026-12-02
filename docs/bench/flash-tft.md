# Bench procedure: flash the TFT display and roll back

| field | value |
|---|---|
| ID | flash-tft |
| Version | 2 |
| Owner | WS9 D9.1 |
| Targets | TFT |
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

Specific to the TFT (from `analysis/tft/display_options.md` §6 and `analysis/tft/NOTES.md`
§1):

- **Never touch the TFT loader.** The code that receives a TFT update is a loader in the
  TFT's own flash, outside the `.bin` [inferred, strong]. If it is erased, only a hardware
  programmer or debug access can recover the display [unverified]. The TFT application
  contains a NOR-flash driver (0x0C002A84–0x0C002F33, `analysis/tft/display_options.md`
  §12) that nothing calls. **A TFT image that calls that driver, or writes anywhere in
  0x00000000–0x03FFFFFF or 0x20000000–0x23FFFFFF, must never be flashed.** Section 4
  step 3 checks what can be checked statically; review by hand covers the rest.
- **No integrity check protects you.** The TFT image has no CRC, signature, size or
  version check; TFW reads the file whole, sends it with an 8-bit sum per frame and never
  reads it back [verified]. Whether the loader checks anything is unknown [unverified]. A
  wrong file is written as-is.
- **The TFT update goes through MAIN.** MAIN detects the key combination and becomes a
  serial bridge to the TFT [verified]. **Keep MAIN stock** while testing TFT images.
- **Power loss during the write** leaves the display in an unknown state [unverified].
  Never interrupt it.
- **Silent stalls.** TFW stops without an error if the radio answers 0xFF, and can leave
  the end of the file unsent if a "resume" reply arrives during the data phase [verified
  in the decompiled TFW source]. Only "TFT firmware update complete" (or the wording your
  TFW version shows for completion) counts as success.

## 1. Purpose

Put a TFT (display) image on the radio with the official updater TFW, and return the radio
to stock TFT V02.00 the same way. Run with the stock image it is the **rollback drill**
every TFT feature procedure needs first; run with a modified image it is the flash step of
that feature procedure (WS8).

## 2. Images under test

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S-TFT** | TFT | stock V02.00, `TFT_AH067M_V02-00.bin` | official Yaesu download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |
| **X-TFT** | TFT | the image under test | as the feature procedure says | the feature procedure's section 2 |

Updater: `TFW.exe` (shipped with V02.00), SHA-256
`56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a`.

X-TFT must be built with `uv run ft991a build <S-TFT> <patch sets…> -o build-X`. A
modified TFT image may be flashed only when **both** hold:

- `ft991a preflight` passes on it (section 4 step 3), and
- the maintainer has given a written go-ahead in the feature procedure, with the pre-flight
  report attached.

The tool does not replace that go-ahead.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply.
- Windows 10 or 11 PC with Yaesu's FT-991A virtual COM port driver and **.NET Framework
  3.5** installed. Sleep and USB selective suspend off.
- USB A-B cable, plugged directly into the PC (no hub).
- Nothing else connected except DC and USB. Antenna socket: a 50 Ω termination or
  nothing.
- The radio's Enhanced COM port number (Device Manager). TFW runs the link at 115200 baud.

## 4. Before you start

1. Read "How to Update the TFT Firmware" in the official update guide
   (`FT-991A_Firmware_Ver_Up_Manual_ENG_2405-C.pdf`, pages 7–8).
2. **Hash checks.** Check the SHA-256 of `TFW.exe`, S-TFT and (if used) X-TFT against
   section 2. Record them.
3. **Pre-flight static checks (X-TFT only).** Run

   ```
   uv run ft991a preflight build-X/TFT_AH067M_V02-00.bin --stock <S-TFT> \
       --manifest build-X/manifest.json <patch sets…>
   ```

   with the same patch sets the image was built from. It prints a Markdown report; paste it
   into the results log. Exit status 0 means every check passed, 1 that one failed, 2 that
   the inputs could not be read. Any `FAIL`, or a run that did not finish, means X-TFT is
   not flashed. The checks are:
   - G1–G3: S-TFT is the pinned, verified Yaesu file the patch sets name; rebuilding it
     with the patch sets gives X-TFT byte for byte; the manifest names X-TFT, S-TFT and the
     patch sets;
   - G4: every changed byte lies inside the ranges the patch sets declare;
   - T1: same size as stock, 0x2A0010 bytes (2,752,528). The tool has no override: an image
     of another size fails;
   - T2, T3: reset PC 0x0C000800 and SP 0xFFF80400 as stock, and no byte changed in them or
     in the flash driver 0x0C002A84–0x0C002F33;
   - T4: no new aligned word, `mov.l` literal or `bra`/`bsr`/`bt`/`bf` (with or without
     `/s`) that points into the driver, anywhere in the image;
   - T5: no new `mov.l` literal with a value in 0x20000000–0x23FFFFFF;
   - T6 (`WARN`, not `FAIL`): every new `mov.l` literal with a value in
     0x00000000–0x03FFFFFF, listed with its address. Small constants are literals in this
     range all over the code, and a NOR flash ignores plain writes
     (`analysis/tft/display_options.md` §12), so these do not block flashing. **Review each
     listed literal by hand** and record in the results log what it is (for example "palette
     data that decodes as `mov.l`"). An unexplained literal is a stop condition. `mov.l`
     sites inside image pixel data or image headers are not listed: they are artwork, not
     code;
   - T7, for patch sets with `[[repack]]` or `[[image]]` records (`patches/README.md`):
     every repacked image decodes to its stock pixels, every derived image decodes to what
     the build derives from S-TFT and its table entry is set, and every reference into freed
     space lands on a derived image's cell or header. Without such records T7 passes with
     "no [[image]], [[generated]] or [[repack]] records".

   "New" means not in S-TFT at the same address with the same value. The checks cannot see
   addresses computed at run time, so the patch set's hand review still stands. Record who
   ran the checks.
4. **Prove the rollback with stock first.** If this PC, cable and radio have not yet done
   a stock-to-stock TFT reflash in this session, do section 5 with **S-TFT** now, then run
   `smoke-test`. Only after that passes may X-TFT be flashed.
5. Show the version screen (hold [A=B] and [A/B], press [POWER]) and record it. MAIN must
   be V02.07 and DSP V01.12 (stock). If not, stop: one CPU at a time.
6. Write down the escalation path in section 7.4 before you start, so that it is at hand.

## 5. Steps

5.1. Switch the radio off. Disconnect DC and every other cable from the radio.

5.2. Connect the USB cable between the radio and the PC. Connect DC and switch the
   external supply on.

5.3. Hold [F(M-LIST)], [BAND] and [MODE] and press [POWER].
   **Expect:** the TFT is not used in this mode; the front panel shows the indication the
   official guide gives for TFT update mode (its page 7). Check it is the TFT mode and
   not another update mode: on the bench the DSP write mode shows the VFO-A LED red and
   the C4FM update mode shows it green. In the wrong mode TFW sits at
   "wait for update respose..." and 0 bps with no progress, and nothing is written. Switch
   off with DC removed and repeat 5.1–5.3. Also put `TFW.exe` and the `.bin` in the same
   short local folder (not a cloud-synced one), as the official guide asks.
   **Record:** update mode entered yes/no.

5.4. Start `TFW.exe`. On the COM Port Select screen choose the **Enhanced** COM port.
   Click "File Select" and choose the image (S-TFT or X-TFT). Check the folder and hash
   once more. Click "Update".
   **Expect:** a progress bar that moves steadily to the end, then the completion message.
   **Record:** image label, every message, duration. Note if the progress bar stopped
   moving for more than 30 s.

5.5. Click "OK". Hold [POWER] to switch the radio off. Click "End". Disconnect the USB
   cable.

5.6. Switch on normally.
   **Expect:** the normal start screen, then the normal display. Touch keys respond.
   **Record:** display normal yes/no; anything unusual.

5.7. Show the version screen.
   **Expect:** TFT shows V02.00 (a modified image keeps it unless the patch set changes the
   version), MAIN V02.07, DSP V01.12.
   **Record:** all versions.

5.8. Run `smoke-test`, including its scope checks.

## 6. Stop conditions

Stop and go to section 7 if any of these happen:

- A hash does not match section 2, or (X-TFT) any pre-flight check in section 4 step 3
  fails or was not run, or a literal T6 lists is not explained. (Do not flash; no rollback
  needed.)
- The radio does not enter TFT update mode. Switch off and repeat 5.1–5.3 once; if it
  still fails, stop. Nothing was written.
- TFW shows an error, ends **without** the completion message, or the progress bar stalls
  for more than 60 s. Do not switch off while TFW still shows a transfer in progress; if
  it stays stalled for 5 minutes, close TFW, then follow the official advice once
  (disconnect DC, switch the supply off, close TFW, repeat from 5.1 with **S-TFT**).
- After 5.6: blank, frozen or garbled display, touch keys that do not respond, repeated
  resets.
- The version screen shows a changed MAIN or DSP version.
- `smoke-test` fails (scope, menus or touch).
- The radio gets hot, smells or draws unusual current.

On a stop, record it. Do not flash anything other than S-TFT until the cause is understood.

## 7. Rollback

7.1. Switch off with DC removed (pull the DC cable or switch the supply off). Then do
   section 5 with **S-TFT** (hash checked again).

7.2. Check the version screen: MAIN V02.07, DSP V01.12, TFT V02.00.

7.3. Run `smoke-test`. Record "rollback to S-TFT: done, smoke-test passed".

7.4. **Escalation if the TFT will not take S-TFT.** Because MAIN is stock, the update mode
   should still be reachable even if the display is dead [inferred]. Check the COM port,
   driver, .NET 3.5, cable and another USB port, then retry once. If S-TFT still cannot be
   written, stop. The loader may be damaged, and further attempts can make it worse. Record
   everything (including TFW's last message and how far the progress bar got) and contact
   the maintainer group. Recovery then needs Yaesu service or hardware-level access to the
   TFT flash; this project has no tool for it.

## 8. Results log

Copy `logs/TEMPLATE.md` to `logs/flash-tft-<YYYY-MM-DD>.md`, fill in the common header,
and add:

```
| image | SHA-256 checked | pre-flight checks (X-TFT) | update mode | TFW result | display normal | versions after (MAIN/DSP/TFT) | smoke-test | stop condition (step) |
|---|---|---|---|---|---|---|---|---|
| S-TFT (rollback drill) | | — | | | | | | |
| X-TFT | | | | | | | | |
| S-TFT (rollback) | | — | | | | | | |

TFW messages (as shown), progress-bar stalls:
Duration of each write:
Pre-flight report (X-TFT): paste the `ft991a preflight` output, and who ran it
T6 literals reviewed (X-TFT): each address, what it is
```
