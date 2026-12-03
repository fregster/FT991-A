# Bench procedures

Written procedures for the human maintainer, who is the only person who flashes or
operates the radio. Agents write them and never run them (CLAUDE.md rules 2 and 3). The
format is in [`TEMPLATE.md`](TEMPLATE.md); results go in [`logs/`](logs/). The order to
run them in, session by session, is [`PLAN.md`](PLAN.md); a new procedure must be
scheduled there too (`tests/test_bench_plan.py`).

## Base procedures (WS9)

| ID | What it does | Radio activity |
|---|---|---|
| [`flash-main`](flash-main.md) | Flash MAIN with YFSW024 and roll back to stock V02.07 | flash |
| [`flash-dsp`](flash-dsp.md) | Flash DSP with FW-DSP and roll back to stock V01.12 | flash |
| [`flash-tft`](flash-tft.md) | Flash the TFT display with TFW and roll back to stock V02.00 | flash |
| [`smoke-test`](smoke-test.md) | Ten-minute check after any flash: boot, versions, receive, display, menus, CAT | receive only |
| [`tx-sanity`](tx-sanity.md) | Power, ALC and spectral purity unchanged from stock, into a dummy load | transmit into a dummy load |
| [`cat-conformance`](cat-conformance.md) | CAT conformance suite: the stock regression recording, an image's recording, and the diff | receive only |

## Feature procedures

| ID | Owner | What it decides |
|---|---|---|
| [`dnr-v2a`](dnr-v2a.md) | WS4 D4.3 | Whether DNR v2 stage A can be released |
| [`scope-layout`](scope-layout.md) | WS8 scope layouts S1 | Whether catching scope taps inside the TFT is harmless (no visible change) |
| [`scope-spans`](scope-spans.md) | WS8 D8.3 | Whether the 5/10/20 kHz scope spans can be released |
| [`scope-frame`](scope-frame.md) | WS8 D8.3 | Whether MAIN can drive the TFT waterfall window and trace through frame 0x21 (first MAIN code in unused flash) |
| [`tft-waterfall`](tft-waterfall.md) | WS8 D8.3 | Whether the 64-step waterfall and averaged/peak-hold trace can be released |
| [`dsp-noop-hook`](dsp-noop-hook.md) | WS6 D6.3 | Whether our compiled C runs in the DSP audio chain identically to stock (before any real kernel) |
| [`dnr-v2b`](dnr-v2b.md) | WS6 stage B | Phase 1: whether DNR v2b (our C at the DNR and DNF call sites; WS5's DNF) is safe with MAIN stock. Runs only after `dsp-noop-hook` passes |
| [`cat-build-id`](cat-build-id.md) | WS7 D7.2 | Whether new MAIN code in unused flash is programmed and runs: vendor CAT `YI` answers, stock answers unchanged |
| [`tx-status-bit`](tx-status-bit.md) | WS8 D8.3 | Whether the MAIN TX flag in status frame byte 2 can be released (frame 0x20 keeps flowing in TX) |
| [`po-in-tx`](po-in-tx.md) | WS8 §7.8 N3 | Whether MAIN can carry PO in TX in the unread frequency nibbles with no visible change on the stock TFT. Runs after `tx-status-bit` |
| [`new-layout`](new-layout.md) | WS8 New layout §7.8 (PR 2, draft) | Whether the New-layout meter hook keeps CLASSIC stock, draws the arcs and split needles with 159 = NEW, and hands back to the stock meter cleanly |
| [`ext-tx`](ext-tx.md) | WS7 D7.5 | Whether the MAIN side of opt-in extended TX (menu item 154) behaves as `SAFETY.md` requires |
| [`tile-keys`](tile-keys.md) | WS8 D8.3 | Whether touch codes 5–9 toggle ATT, IPO, TUNER, SPLIT and VOX on a tap, and a hold on the TUNER tile never tunes (waits for a TFT that sends the codes) |
| [`ext-tx-label`](ext-tx-label.md) | WS8, issue #53 | Whether the TFT's `EXT TX` label shows on every page while item 154 is ON (extended TX is released only with it) |
| [`menu-dsp`](menu-dsp.md) | WS9, for WS7 #84 | Whether WS7's MAIN image M (menu items 160–162) is safe with the stock DSP: the MAIN half of DNR v2b phase 2 |
| [`bundle-main`](bundle-main.md) | WS9 D9.4 | Whether the release-1 MAIN bundle (scope spans, vendor `YI`, empty menu extension) can be released |
| [`bundle-main-dnr`](bundle-main-dnr.md) | WS9 D9.4 | Whether the release-2 MAIN bundle (release 1 plus menu items 160–162) can be released |
| [`bundle-dsp`](bundle-dsp.md) | WS9 D9.4 | Whether the release-1 DSP bundle (DNR v2a) can be released under the MAIN bundle |
| [`bundle-dsp-wiener`](bundle-dsp-wiener.md) | WS9 D9.4 | Whether the release-2 DSP bundle (DNR v2b, Wiener) can be released under the release-2 MAIN bundle |
| [`bundle-tft`](bundle-tft.md) | WS9 D9.4 | Whether the TFT release bundle can be released, with all three release-1 bundles in the radio |
| [`perf-dsp`](perf-dsp.md) | WS10 D10.5 | Whether the DSP performance sets (perf-lms, perf-idle, perf-lms-dnroff) sound like stock, lose no link bytes, and lower supply current |
| [`perf-main-pass-time`](perf-main-pass-time.md) | WS10 D10.5 | How long a MAIN super-loop pass takes (passive link timing, no flash, no CAT), and whether MAIN or TFT pass-time work is worth doing |

## How a bench session runs

```
flash-<cpu> with STOCK (proves the rollback path) ──► smoke-test
        │
        ▼
flash-<cpu> with the image under test ──► smoke-test ──► feature procedure
        │                                    (and tx-sanity if MAIN or DSP changed)
        ▼
flash-<cpu> with STOCK (rollback) ──► smoke-test ──► log committed
```

- One CPU changes per session. The other two stay stock.
- Any stop condition ends the run for that image: roll back first, then work out why.
- **MAIN is the recovery path for the others.** DSP and TFT updates go through a bridge in
  the MAIN application (`analysis/main/dsp_link.md` §1, `analysis/tft/display_options.md`
  §6.1), so keep MAIN stock while testing DSP or TFT images, and keep DSP and TFT stock
  while testing MAIN images.

## USB and COM ports

The FT-991A has a Silicon Labs CP2105 dual USB-to-UART bridge, so the PC sees two serial
ports.

| port | used for |
|---|---|
| **Enhanced** COM port | CAT (MAIN's CAT port 1) and every firmware update |
| **Standard** COM port | PTT and keying by RTS/DTR, as set in the menu |

| OS | what to expect |
|---|---|
| Windows | Install Yaesu's virtual COM port driver **before** plugging in the cable. Device Manager shows "Silicon Labs Dual CP2105 USB to UART Bridge: Enhanced COM Port (COMn)" and "… Standard COM Port (COMm)". The updaters run only on Windows; TFW also needs .NET Framework 3.5. Disable USB selective suspend (Power Options) for flashing. |
| macOS | Recent macOS has a built-in CP210x driver; the ports appear as `/dev/cu.SLAB_USBtoUART*` or `/dev/cu.usbserial-*`. Which one is Enhanced is not fixed by name: identify it with a read-only `ID;` (answer `ID0670;`). Use the `cu.` device, not `tty.`. CAT only; no updaters. |
| Linux | The `cp210x` kernel driver gives `/dev/ttyUSB<n>` and `/dev/ttyUSB<n+1>`; the Enhanced port is usually the first one [unverified]. Identify it with `ID;` as on macOS. Your user needs to be in the `dialout` (or `uucp`) group. CAT only; no updaters. |

Opening a serial port can raise RTS and DTR. If the radio's menu routes PTT to RTS or DTR
(menu 060, 071, 076, 096, 108, 047), opening the **Standard** port can key the transmitter.
Do CAT work on the Enhanced port only, and close other programs that hold either port.
