# Bench procedure: smoke test after any flash

| field | value |
|---|---|
| ID | smoke-test |
| Version | 1 |
| Owner | WS9 D9.1 |
| Targets | none |
| Radio activity | receive only |
| Needs first | the flash procedure that just ran (`flash-main`, `flash-dsp` or `flash-tft`) |
| Status | draft |

## Safety

**General.** Agents wrote this procedure; only the human maintainer runs it. Use a stable
13.8 V supply that can deliver at least 25 A. Stop at once if the radio gets hot, smells,
draws unusual current or behaves in a way you do not understand; stopping is always
allowed. Keep the official stock files and updaters, with their hashes checked, on the PC
before you start.

**Receive only.** Do not transmit at any point in this procedure. Turn VOX off, set TX
power to minimum, and close every PC program that can key the radio (logging, digital
modes, CAT tools) except the one the procedure names.

**Signal generator protection.** An accidental transmit (PTT, VOX, a CAT `TX` or `MX`
command, or a data program keying the radio) puts up to 100 W into whatever is on the
antenna socket, which destroys most signal generators. Before connecting the generator:
set TX power to minimum (menu), turn VOX off, close any PC software that can key the radio,
and put a power attenuator or a TX-protected sampler rated for at least 100 W between the
radio and the generator's step attenuator.

## 1. Purpose

A ten-minute check, run straight after **every** flash (stock or modified, any CPU) and
after every rollback, that the radio boots, receives, displays, responds to its controls
and answers CAT normally. Passing it is the condition for going on to a feature procedure
or `tx-sanity`. It is not a feature test: it catches gross breakage early.

## 2. Images under test

none. The smoke test checks whatever is on the radio now; the log records the versions
and the hashes of the files last flashed, from the flash procedure's log.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply.
- A receive signal: either a receive antenna (HF, and VHF/UHF if you have one) or a signal
  generator behind the protection described in the Safety section. With a generator, use
  a 1 kHz-offset carrier at about −73 dBm (S9) on 14.200 MHz.
- PC with the FT-991A USB driver, for the CAT check (5.7). Only the **Enhanced** COM port
  is used.
- A notebook (or the log file) for the record.

## 4. Before you start

1. Make sure the flash procedure that just ran finished its steps up to "run
   `smoke-test`", with no stop condition.
2. Set AF gain low before switching on.

## 5. Steps

5.1. **Boot.** Switch on normally.
   **Expect:** normal start-up screen and normal display within a few seconds; no
   repeated resets.
   **Record:** boots yes/no, time to a normal display.

5.2. **Versions.** Switch off; hold [A=B] and [A/B] and press [POWER].
   **Expect:** the versions the flash procedure expects (stock: MAIN V02.07, DSP V01.12,
   TFT V02.00).
   **Record:** MAIN, DSP, TFT and C4FM versions as shown.

5.3. **Receive, HF.** Switch on normally. 14.200 MHz USB (or a busy HF band), IPO, AGC
   FAST, DNR/NB/DNF/NOTCH/CONTOUR off.
   **Expect:** band noise or the test signal at normal level from the speaker; the S-meter
   moves with signals; tuning the main dial changes frequency smoothly.
   **Record:** audio normal yes/no; S-meter reading on the test signal.
   Repeat briefly in LSB, CW, AM (an MW broadcast station if you have an antenna) and FM.

5.4. **Receive, VHF/UHF** (if you have an antenna or the generator covers it): 145 MHz FM
   and 435 MHz FM, squelch opens on a signal and closes without one.
   **Record:** yes/no/not tested.

5.5. **DSP functions.** On the HF signal, switch each on and off once: DNR (level 1, then
   15), NB, DNF, manual NOTCH, CONTOUR, IF WIDTH (narrowest and widest), IF SHIFT.
   **Expect:** each audibly does its job and goes back to normal when switched off; no
   howl, ringing that grows, sustained tone or loud distortion.
   **Record:** pass/fail per function.

5.6. **Display, touch and menus.**
   - Every touch key on the main screen responds.
   - Scope: visible and sweeping in spectrum mode and in waterfall mode, at the narrowest
     and widest span; the trace follows the main dial.
   - Enter the setup menu, scroll through it, change one harmless item (for example 008
     DIMMER TFT), leave the menu, check the change took effect, then set it back.
   **Expect:** no frozen or garbled display, no missing graphics, no reboot.
   **Record:** pass/fail per item.

5.7. **CAT, read-only.** On the Enhanced COM port (38400 baud unless menu 031 says
   otherwise; 8 data bits, no parity, 2 stop bits. The CAT manual does not state the
   framing; 2 stop bits from the PC also suit a receiver that expects 1), send only these
   read commands, one at a time:
   `ID;` `FA;` `MD0;` `IF;` `AG0;` `SM0;`.
   Use WS9's conformance suite in its default read-only mode when it is available (see
   `src/ft991a/cat/`), or a serial terminal.
   **Expect:** `ID0670;`; `FA` with the displayed VFO-A frequency in 9 digits; `MD0` with
   the current mode; `IF` with 25 characters between `IF` and `;`; `AG0` and `SM0` with
   three digits each. No `?;` answers. **Never send a set command in the smoke test.**
   **Record:** each answer as received.

5.8. **Settings persist.** Change the DNR level and the AGC setting, switch off, wait
   10 s, switch on.
   **Expect:** both settings kept. Set them back.
   **Record:** persisted yes/no.

5.9. **Ten minutes running.** Leave the radio receiving with the scope sweeping for ten
   minutes.
   **Expect:** no reset, no frozen display, no change in audio.
   **Record:** pass/fail.

## 6. Stop conditions

Stop, record the step, and roll back the CPU that was last flashed (section 7) if any of
these happen:

- The radio does not boot, resets on its own, or needs more than one try to start.
- A version on the version screen is not what the flash procedure expects.
- Receive audio is missing, distorted, has a tone or howl, drops out, or is clearly louder
  or quieter than before the flash.
- Any DSP function in 5.5 causes a growing howl, sustained tone or loud distortion, or
  does not return to normal when switched off.
- The display freezes, is garbled, misses graphics, or a touch key or the menu does not
  respond.
- A CAT read gets `?;`, no answer within 1 s, or an answer of the wrong length.
- A setting does not persist across the power cycle.
- The radio gets hot, smells or draws unusual current.

## 7. Rollback

The smoke test flashes nothing. On a stop, roll back the CPU that was last flashed with
its flash procedure's section 7 (`flash-main`, `flash-dsp` or `flash-tft`), then run this
smoke test again on the stock image.

## 8. Results log

The smoke test is logged inside the log of the flash procedure that ran it (one block per
run), or on its own as `logs/smoke-test-<YYYY-MM-DD>.md` with the common header from
`logs/TEMPLATE.md`:

```
After: <flash procedure and image label>
| step | result | notes |
|---|---|---|
| 5.1 boot | | |
| 5.2 versions (MAIN/DSP/TFT/C4FM) | | |
| 5.3 receive HF (USB/LSB/CW/AM/FM) | | |
| 5.4 receive VHF/UHF | | |
| 5.5 DSP functions (DNR/NB/DNF/NOTCH/CONTOUR/WIDTH/SHIFT) | | |
| 5.6 display, touch, scope, menu | | |
| 5.7 CAT answers (ID/FA/MD0/IF/AG0/SM0) | | |
| 5.8 settings persist | | |
| 5.9 ten minutes running | | |
Result: PASS / FAIL (stop condition: …)
```
