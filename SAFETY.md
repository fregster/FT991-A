# Safety and legal

## Before flashing anything

1. **Keep the official stock files.** Restoring them with Yaesu's own updaters is the
   rollback path. Check that the stock files match the SHA-256 values in the README.
2. **Stable 13.8 V supply, no interruptions.** Never interrupt a firmware write.
3. **FT-991A only.** Do not flash these images onto the original FT-991.
4. **Flash one processor at a time** (MAIN or DSP), and test it before changing the other.
5. Run `ft991a verify` on every image before flashing. A build that has not passed the
   golden tests and the bench checklist in [docs/PROGRAM.md](docs/PROGRAM.md) is not a release.

## Stop and roll back if

- the audio is distorted, has tones or howls, or drops out;
- the display, menus or CAT behave strangely;
- the radio does not boot normally.

## Scope: what this project will not do

- **No transmit band-limit changes.** Transmitting outside your licence privileges is
  illegal in most jurisdictions. The project's tooling can recognise a third-party
  "TX unlock" image, but it never builds or distributes one.
- **No redistribution** of Yaesu firmware, Yaesu flashers or images that contain Yaesu
  code. Releases contain patch definitions and tools only. Users build images locally
  from their own stock files.
