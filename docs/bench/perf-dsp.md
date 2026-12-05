# Bench procedure: DSP performance patch sets (perf-lms, perf-idle, perf-lms-dnroff)

| field | value |
|---|---|
| ID | perf-dsp |
| Version | 1 |
| Owner | WS10 D10.5 |
| Targets | DSP |
| Radio activity | flash, receive only |
| Needs first | `flash-dsp` (rollback drill with S), `smoke-test` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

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

**Signal generator protection.** An accidental transmit (PTT, VOX, a CAT `TX` or `MX`
command, or a data program keying the radio) puts up to 100 W into whatever is on the
antenna socket, which destroys most signal generators. Before connecting the generator:
set TX power to minimum (menu), turn VOX off, close any PC software that can key the radio,
and put a power attenuator or a TX-protected sampler rated for at least 100 W between the
radio and the generator's step attenuator.

**Transmit path.** The DSP also processes transmit audio, so the brief's TX/RX gate is
covered by running the separate `tx-sanity` procedure (into a dummy load) once with each
image that passes this one. That is a separate run with its own safety blocks; never
transmit during this procedure.

**Probing (optional steps only).** Steps 5.6 and 5.7 need probes inside the radio. Switch
off and disconnect the supply before a cover comes off or a probe is moved. Use an ESD
strap, high-impedance inputs only, and ground to chassis only. Skip those steps if you do
not want to open the radio; record them as "not run".

## 1. Purpose

Decide whether the WS10 DSP performance patch sets can be released. The gates come from
`docs/workstreams/WS10-performance.md`:

| label | patch set | deliverable | class | what changes |
|---|---|---|---|---|
| **L** | `patches/perf-lms/perf-lms.toml` | D10.1 | identical | `lms()` rewritten in place as a software-pipelined loop (179,870 → 26,795 cycles per block in the cycle model) |
| **I** | `patches/perf-idle/perf-idle.toml` | D10.2 | identical (output) | When the receive task 0x11804A84 finds no block waiting, the DSP executes IDLE, but only if the UART receive count (u16 0x1183336E) is 0, GIE is 1 and IER bits 1 (NMIE) and 5 (INT5) are set. It wakes on the next interrupt. |
| **D** | `patches/perf-lms/perf-lms-dnroff.toml` | D10.4 | **near-identical** | Same as L, but `lms()` is skipped while the DNR latch (u16 0x1182F5C4) is 0. Built **instead of** L, never with it. |
| **IL**, **ID** | I together with L, or I together with D | D10.1/2/4 | as above | the combinations that are expected to lower supply current |

What each run decides:

- **L and I: identical classes.** With the same input, the audio must be
  indistinguishable from stock S in every mode, at every DNR setting, through band
  changes. MAIN↔DSP messages must not be lost or retried more often than with S.
- **D: near-identical.** The only allowed difference is in the first 4 ms block after
  each DNR OFF→ON switch. There the output may differ by at most (k·1e-4)·20 at sample
  k (≤ 0.0047 × the LMS output, about −47 dB). That is expected to be inaudible.
- **Supply current** (steps 5.5): I and IL should draw less than S, by tens of mA at
  most (brief "Expected effect"). L alone should not change it, because the stock DSP
  busy-polls (NOTES §4.2).

**No new `.dat` record.** None of these sets adds a record or grows one. L and D rewrite
`lms()` in place (0x1180D900–0x1180D9FF). I patches the receive task and uses compiler
alignment padding inside `.text` that is never executed. Every image is the **same size
as stock (123,972 bytes)**, so the unverified question of whether the boot loader accepts
new or longer records (`analysis/dsp/NOTES.md` §7.3) does not arise here. A different
size is a stop condition.

**Not covered here.** The brief's *on-target shadow run* compares the stock and new
`lms()` bit for bit on copies of each block and pulses a GPIO on a mismatch. It needs a
separate test build, which does not exist yet: it would place a second copy of `lms()` and
a comparator in the L2 gap, and that range is already used by `dnr-v2a`. Until it exists,
bit-identity rests on the static proofs in the patch READMEs, and this procedure checks
for audible and functional sameness only. USB audio from a radio input is never
sample-identical between two runs (receiver noise), so recordings cannot prove
bit-identity.

## 2. Images under test

DSP only; MAIN and TFT stay stock. Build each image locally and check its SHA-256 before
flashing. Never commit images. `<stock>` is the official `AH067_V0112.dat`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock DSP V01.12 | official download | `56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5` |
| **L** | perf-lms (D10.1) | `uv run ft991a build <stock> patches/perf-lms/perf-lms.toml -o build-L` | `6c26f7ecb9bb4084fac10af953b5a7c5899422439bbeead16cbadca7b5f54a31` (123,972 bytes) |
| **I** | perf-idle (D10.2) | `uv run ft991a build <stock> patches/perf-idle/perf-idle.toml -o build-I` | `43fc4efb3f7a6d00d64343e189c21fa0d14315d8b2514d2490ac08644a34329c` (123,972 bytes) |
| **IL** | perf-idle + perf-lms | `uv run ft991a build <stock> patches/perf-idle/perf-idle.toml patches/perf-lms/perf-lms.toml -o build-IL` | `e5d7a36d04b57ba0fa39b9f595b29a0d11b658f7b788b26907edf79b055aef17` (123,972 bytes) |
| **D** | perf-lms-dnroff (D10.4) | `uv run ft991a build <stock> patches/perf-lms/perf-lms-dnroff.toml -o build-D` | `7c0039b1a23a67c125ca08ace365574561ef8bfd3d9186436e06c2a100d4e14a` (123,972 bytes) |
| **ID** | perf-idle + perf-lms-dnroff | `uv run ft991a build <stock> patches/perf-idle/perf-idle.toml patches/perf-lms/perf-lms-dnroff.toml -o build-ID` | `b3e2a431da566d44b410c791f86363e6c6f13fc6d70a320d445a25362f680049` (123,972 bytes) |

Compare each built image with the hash in its `manifest.json` **and** with this table (the
same values are pinned in the patch READMEs and golden tests). A mismatch is a stop
condition: do not flash it.

Updater: the official `FW-DSP.exe` 2.1.0.3, SHA-256
`07ca8d4d1627548dab2d66aa7f0e1f138a8dacdaac030fad42d8856a330c6a95`. Run it on your own
Windows PC.

Order: L first, then I, then IL, then D, then ID. Each image is a separate run of section
5, from 5.1, with a rollback check to S in between only if a stop condition was hit.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply, with an **ammeter in the supply lead** (or a supply
  with a current readout) that resolves 10 mA or better.
- The antenna socket goes to a signal generator through a step attenuator (see Signal
  generator protection), or to a 50 Ω termination.
- PC with the FT-991A USB driver, the USB audio codec and an audio recorder: 48 kHz,
  16-bit or better, mono, from the radio's USB audio output. Fix the PC input level once.
- Optional (steps 5.6, 5.7): a logic analyser with UART decoding (38400 baud 8N1) and an
  oscilloscope.
- Settings held fixed for every image. Note them in the log.

  | setting | value |
  |---|---|
  | mode, frequency | USB, 14.200 MHz (generator at 14.2010 MHz for a 1 kHz tone) |
  | IF width, shift | 2400 Hz, centre |
  | AGC | FAST |
  | RF gain, IPO, ATT | max, IPO on (AMP off), ATT off |
  | NB, DNF, NOTCH, CONTOUR, APF | all off |
  | AF gain (speaker) | low, fixed |
  | USB audio output level (menu) | fixed; record the menu value |
  | display brightness, scope | fixed; record them (they change supply current) |

- DNR control: from the front panel only (DNR key and the MULTI knob). Do not use CAT.
  This procedure needs no CAT at all.

## 4. Before you start

1. **Prove the rollback first.** Flash **S** with FW-DSP.exe (`flash-dsp`, stock to
   stock) and pass `smoke-test`. This shows the updater, cable and COM port work before
   any modified file goes in.
2. Check the SHA-256 of every image you will flash and of FW-DSP.exe against section 2,
   and check that each image is 123,972 bytes. Record both. A mismatch is a stop
   condition.
3. Set the radio up as in section 3. Let it receive for 10 minutes so the supply current
   settles.
4. With **S** in the radio, run steps 5.2–5.5 (and 5.6–5.7 if you probe) to make the
   reference recordings and readings (file names `S-…`).

## 5. Steps

For each image `<img>` in the order of section 2:

### 5.1 Flash and boot

1. Flash `<img>` (`flash-dsp`, section 5 of that procedure) and power-cycle.
   **Expect:** the radio starts normally, with a display and receive audio.
   **Record:** boots yes or no, any error shown.
2. Run `smoke-test`.
   **Expect:** it passes exactly as with S.
   **Record:** passed yes or no.

### 5.2 Receive audio against S

1. DNR off. Generator off, 50 Ω on the input. Record 10 s (`<img>-off-noise.wav`).
2. Generator on: a 1 kHz tone at −107 dBm. Record 10 s (`<img>-off-tone.wav`).
3. For DNR levels 1, 8 and 15: set the tone to about −120 dBm (just audible), DNR on, wait
   5 s, record 10 s (`<img>-L<nn>-weak.wav`).
   **Expect:** the same tone level (within 0.5 dB), noise floor and amount of noise
   reduction as S. No new tones, clicks, dropouts or buzz. A buzz or tick at a regular
   rate would point at I's sleep/wake timing.
   **Record:** tone and noise level, NR heard (0–5), and "same as S" yes or no, for each.
4. Modes and bands, DNR at level 8, a tone or band noise: listen 10 s each in LSB, CW,
   AM, FM and DATA-U on 14 MHz, then USB on 7 MHz, 50 MHz, 145 MHz and 435 MHz. Use the
   front panel to change mode and band.
   **Expect:** as with S in every mode and band. No silence or delay after a change.
   **Record:** "same as S" per mode and band.

### 5.3 DNR OFF→ON transitions (D and ID matter most)

1. Tone at −120 dBm, DNR level 8. While recording 60 s (`<img>-toggle.wav`), press the
   DNR key off and on 20 times, about every 1.5 s.
   **Expect:** S, L, I and IL behave identically: the same fade-in of about 0.8 s and no
   click at the switch. For D and ID the first 4 ms after each OFF→ON may differ from S
   by at most −47 dB relative to the LMS output. That should not be audible. Any audible
   click or thump that S does not have is a stop condition.
   **Record:** clicks heard (count), fade-in time, and "same as S" yes or no.
2. D and ID only: leave DNR off for 2 minutes (the LMS is frozen while off), then switch
   it on while recording (`<img>-long-off.wav`).
   **Expect:** the same fade-in as S. The state left over from the OFF period is reset
   after the first block in both versions.
   **Record:** "same as S" yes or no.

### 5.4 Long run

1. DNR on at level 8, a weak tone. Leave the radio receiving for 30 minutes, then listen
   and record 10 s (`<img>-long.wav`).
   **Expect:** no change in sound, no resets, no lock-up. For I, IL and ID this also
   checks that the DSP keeps waking from IDLE.
   **Record:** any reset, silence or change, and when it happened.

### 5.5 Supply current

1. 50 Ω on the input, generator off, AF gain low, USB in the same state as for S. DNR
   off. Wait 2 minutes, then read the supply current every 10 s for 60 s and average.
2. Repeat with DNR on at level 8.
   **Expect:** L ≈ S. I and IL lower than S, by up to tens of mA. D and ID lower than L
   and IL with DNR off only.
   **Record:** mean and range of the six readings, DNR off and on, and the difference
   from S.

### 5.6 MAIN↔DSP link: no lost bytes (optional, needs probes)

Probe MAIN SCI2 TxD (MAIN → DSP) and DSP UART0 TxD (the `06` replies). The board
locations are unverified; take them from the service manual. Decode at 38400 baud 8N1.

1. Capture 60 s while changing mode every 5 s (USB → CW → AM → FM → USB) and turning the
   MULTI knob through DNR levels 1–15 and back.
   **Expect:** every 3-byte message (`id, lo, hi`) is answered by one `06`. MAIN resends
   a message when no reply arrives in time (`analysis/main/dsp_link.md` §2), so a lost
   byte shows as **the same message sent twice**. The count of such repeats is the same
   as with S, which should be zero.
   **Record:** messages, `06` replies, repeats, and the reply latency (end of message →
   start of `06`: median and max). For I, IL and ID the max may grow by up to one INT5
   period (about 333 µs) and no more.

### 5.7 Block timing on the GPIO pin (optional, needs a probe)

The receive task 0x11804A84 sets GPIO bit 17 (register 0x01E26018) at the start of each
block's chain [verified write; the register is the OMAP-L13x-family GPIO SET_DATA01 by
TI's documentation, inferred]. Other code also writes this register (0x11803BA8,
0x11812A10), and where the bit is cleared is unverified. **Which board pin carries bit 17
is unverified.** If you can find it from the service manual, put the scope on it.

1. DNR on at level 8. Measure the period of the edges and, if the pin also returns low
   once per block, the high (or low) time.
   **Expect:** a 4 ms period with every image, without missing or doubled blocks. If the
   pulse width follows the chain run time, L, IL, D and ID shorten it with DNR on, and D
   and ID with DNR off. I alone does not change it.
   **Record:** period, width (min/max over 10 s), and whether any block is missing.

### 5.8 Transmit (separate procedure)

1. After 5.1–5.7 pass, run `tx-sanity` with the same image still flashed.
   **Expect:** as with S.
   **Record:** the `tx-sanity` log name.

## 6. Stop conditions

Stop testing the image and **roll back to S (section 7) immediately** if any of these
happen:

- A hash in section 2 does not match, a README has no pinned hash for the image, or the
  image is not 123,972 bytes.
- The updater reports an error, or the transfer stops part way. Follow the official
  guide's retry advice; if the retry fails, roll back.
- The radio does not start, or it starts with no receive audio, a frozen display or
  repeated resets.
- At any step the image sounds clearly different from S: louder or quieter by more than
  about 1 dB, distorted, clicks, ticks or buzz at a regular rate, missing audio, slow
  response after a mode or band change, or DNR that behaves differently. For D and ID the
  only allowed difference is the bounded one in 5.3, and it must not be audible.
- Audio stops and comes back only when you touch a control (a sign that the DSP is not
  waking from IDLE on its own).
- 5.6 shows more repeated messages than S, or a reply latency above S's maximum plus
  1 ms.
- The supply current rises compared with S, or the radio gets hot or smells.
- Anything makes you unsure whether the radio is safe. Stopping is always allowed.

When a stop condition is hit, record it with the step, image and file name. A stop on I
blocks IL and ID; a stop on L blocks IL; a stop on D blocks ID.

## 7. Rollback

1. Enter DSP write mode (hold [F(M-LIST)] + [MENU(SETUP)] + [BAND] while pressing
   [POWER]) and flash **S** (SHA-256 `56e94400…3dc2c5`) with FW-DSP.exe (`flash-dsp`,
   section 7).
2. Power-cycle, run `smoke-test`, then repeat 5.2 steps 1–2 and compare with the S
   recordings.
3. Record that the rollback succeeded.

DSP write mode is run by a boot loader that is resident in the radio and not in the
`.dat`. None of these images touches it (`analysis/dsp/NOTES.md` §7.1), so a bad
application image should not stop the rollback path. This is [inferred]: step 4.1 tests
the path with stock before any modified image goes in.

## 8. Results log

Copy `logs/TEMPLATE.md` to `docs/bench/logs/perf-dsp-<YYYY-MM-DD>.md`, fill in its
common header, and paste this below it, with one column per image you ran. Do not commit
the recordings or captures unless the maintainer decides to; list their names and SHA-256.

```
Rollback proven with S before testing (4.1): yes/no
Image and FW-DSP.exe SHA-256 checked, all images 123,972 bytes: yes/no
Settings as in section 3: yes/no (differences: …)

| step | S | L | I | IL | D | ID |
|---|---|---|---|---|---|---|
| 5.1 boots / smoke-test | — | | | | | |
| 5.2 DNR off: noise, tone level | | | | | | |
| 5.2 level 1 / 8 / 15 same as S | — | | | | | |
| 5.2 modes and bands same as S | — | | | | | |
| 5.3 toggles: clicks, fade-in s | | | | | | |
| 5.3 long OFF then ON (D, ID) | | — | — | — | | |
| 5.4 30 min | — | | | | | |
| 5.5 current DNR off (mA, mean) | | | | | | |
| 5.5 current DNR on (mA, mean) | | | | | | |
| 5.6 messages / repeats / max reply µs | | | | | | |
| 5.7 period / width / missing blocks | | | | | | |
| 5.8 tx-sanity log | — | | | | | |

Stop condition hit (where): none / …
Rollback to S at the end: done / result:
Recordings and captures (file, SHA-256):
Notes:
```
