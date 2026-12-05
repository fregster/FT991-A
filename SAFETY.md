# Safety and legal

## Before flashing anything

1. **Keep the official stock files.** Restoring them with Yaesu's own updaters is the
   rollback path. Check that the stock files match the SHA-256 values in the README.
2. **Stable 13.8 V supply, no interruptions.** Never interrupt a firmware write.
3. **FT-991A only.** Do not flash these images onto the original FT-991.
4. **Flash one processor at a time** (MAIN or DSP), and test it before changing the other.
5. Run `ft991a verify` on every image before flashing. For MAIN and DSP it checks the
   file's checksum and that it re-encodes byte for byte. The TFT image has no checksum, so
   for the TFT `verify` checks only its size, its reset vectors and whether it is a pinned
   stock file; run `ft991a preflight` on a built TFT image as well. A build that has not
   passed the golden tests and the bench checklist in [docs/PROGRAM.md](docs/PROGRAM.md) is
   not a release.

## Stop and roll back if

- the audio is distorted, has tones or howls, or drops out;
- the display, menus or CAT behave strangely;
- the radio does not boot normally.

## Extended TX ranges (planned opt-in menu item)

The firmware already contains wider transmit-limit tables for some regions. The project
plans a menu item that **optionally** selects them. It differs from the third-party
always-on "TX unlock" in these ways:

- **Off by default.** With the item off, transmit limits are exactly stock.
- **Deliberate to enable.** It needs a confirmation step: one step clockwise on the menu
  item shows `SURE? TURN -`, and one step anticlockwise from there turns it on. The
  maintainer accepted these two steps as enough (2026-12-02). The armed `SURE? TURN -`
  state never persists: leaving edit mode, closing the menu or a power cycle returns it
  to off. The radio shows an indicator while extended TX is on. CAT can read the setting,
  so logging software can record it. CAT cannot turn it on.
- **No release without the indicator.** The indicator needs both the MAIN patch and the
  matching TFT image that draws it; neither is released without the other (maintainer,
  2026-12-02).
- **Settings clones carry it.** The setting lives in the menu settings block. Copying
  settings from another radio (Yaesu's settings clone) therefore also copies an "on"
  state, without the confirmation step on the receiving radio. The maintainer accepted
  this (2026-12-02): the on-screen indicator shows the state, and a menu reset turns it
  off. After cloning settings onto a radio, check the indicator.
- **It changes what the radio permits, not what the law permits.** Transmitting outside
  your licence privileges is illegal in most jurisdictions. Legitimate uses include MARS
  and CAP, and holders of other appropriate licences. Whether a given use is lawful is
  the operator's responsibility.
- The radio's filters and power amplifier are optimised for the amateur bands. Check
  spurious emissions on any frequency outside them before transmitting there.

## SWR PROTECT (menu item 163, default on)

MAIN builds that include `patches/swr-protect/` reduce transmit power into a bad match and
stop transmitting into a gross one ([ADR 0013](docs/adr/0013-swr-protect.md)).

- **It is a backstop, not the radio's protection.** It works from the same forward and
  reflected readings the stock SWR meter uses, about every 10 ms. It cannot see a fault
  faster than that, a fault the detector does not measure, or anything while the readings
  are invalid (very low output, about the first 30 ms after key-down, and while the internal
  tuner or ATAS tunes). A good match, the tuner and the radio's own hardware protection
  remain the protection; do not rely on SWR PROTECT to make a bad antenna safe.
- **What it does.** From about 2:1 it limits power so that about 12 W at most is
  reflected (about 48 W at 3:1), falling to 5 W from about 6:1; the HI-SWR indicator
  lights while it limits. Power returns to your setting at the next key-up. Above about
  9:1 for about 0.2 s it ends the transmission, clears a CAT `TX` request, and refuses to
  transmit until every transmit request (PTT inputs, MOX, CAT `TX`) is released.
- **What it never does.** It never raises power above your setting or any stock limit,
  never changes the stored power setting, and acts on no reading the stock code treats as
  invalid.
- **The thresholds are provisional** until the bench has confirmed the SWR scale (bench
  `swr-scale`, then `swr-protect`). No release carries it before its bench log passes.
- **Default on.** Every reset (menu reset, full reset, the reset after a firmware update)
  turns it on. **To turn it off** (for example to adjust an external tuner into a
  mismatch, at low power), set menu 163 to OFF; the radio then behaves exactly as stock.
  CAT can read the state (`YS;`) but cannot turn it off.
- **Settings clones carry it.** Copying settings from a radio with it OFF turns it OFF on
  the receiving radio. After cloning, check menu 163.
- With extended TX on (above), SWR PROTECT still applies and caps the same way.

## Scope: what this project will not do

- **No always-on transmit unlock.** Extended ranges only ever come from the opt-in menu
  item above.
- **No redistribution** of Yaesu firmware, Yaesu flashers or images that contain Yaesu
  code. Releases contain patch definitions and tools only. Users build images locally
  from their own stock files.
