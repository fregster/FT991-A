r"""Host model of WS8's TFT waterfall patch (``patches/tft-waterfall/``).

It mirrors, step for step, what the patched TFT computes, so the mapping can be tested and
shown on a PC:

* :func:`palette` turns a ramp from ``ramps.json`` into the 64 RGB565 words the patch writes;
* :func:`colour_index` is the window the patched waterfall painter applies to the 10-bit
  detector value ``w`` (D8.4): ``clamp(((w - 4 ref) * (16 + k)) >> 8, 0, 63)``, where ``ref``
  (in 8-bit counts) and ``k`` are the settings bytes 0 and 1 (``k = 0`` and ``ref = 0`` is
  the full range). :func:`colour_index_d83` is D8.3's 8-bit mapping, kept to show that the
  full-range output did not change, and :func:`colours_used` counts what 10 bits gain;
* :func:`trace_step` is the per-point spectrum trace filter (averaged or peak-hold) in 8.8
  fixed point, as the hand-written routine does it;
* :func:`refresh` is what happens at point 0 of every sweep: settings bytes 0-2 are taken
  from the scope record bytes 16-18 (frame 0x21 bytes 0x62-0x64) unless byte 3 locks them.

Usage::

    # print the [[patch]] entries for the eight palettes
    uv run python tools/display/waterfall.py palettes patches/tft-waterfall/ramps.json
    # print the colour index for every detector value with a window, and the colours used
    uv run python tools/display/waterfall.py window --ref 40 --range 32
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Sequence

STEPS: Final = 64
#: Detector levels: the stock waterfall used the top 8 bits, D8.4 uses all 10.
LEVELS_8, LEVELS_10 = 256, 1024
#: Where the patch puts the palettes, in menu 118 order, 0x80 bytes apart.
PALETTE_BASE: Final = 0x0C001400
#: Menu 118 order (also the order of ``ramps.json``).
MENU_ORDER: Final = ("blue", "gray", "green", "orange", "purple", "red", "sky-blue", "multi")
#: Trace modes (byte 2 of the settings block at 0x0C001800: byte 0 ref, byte 1 k, byte 2
#: trace mode, byte 3 build-time lock). 0 and values above 2 draw the raw sample (stock).
RAW, AVERAGED, PEAK_HOLD = 0, 1, 2
#: Where frame 0x21 bytes 0x62-0x64 sit in the TFT's 19-byte scope record (frame byte 0x52 is
#: record byte 0).
RECORD_SETTINGS: Final = slice(16, 19)
#: Peak-hold decay per sweep, 8.8 fixed point (4 detector counts).
PEAK_DECAY: Final = 0x400
EVIDENCE: Final = (
    "analysis/tft/display_options.md#13-waterfall-and-trace-patch-sites-tft-v02-00-verified"
)

Point = tuple[float, tuple[int, int, int]]


def load_ramps(path: Path) -> dict[str, list[Point]]:
    """Read ``ramps.json``: name -> control points ``(position, (r, g, b))``."""
    table = json.loads(path.read_text(encoding="utf-8"))["ramps"]
    return {
        name: [(float(p), (int(r), int(g), int(b))) for p, r, g, b in points]
        for name, points in table.items()
    }


def rgb565(rgb: tuple[float, float, float]) -> int:
    """Round an sRGB colour (0..255 per channel) to an RGB565 word."""
    red, green, blue = (round(c) for c in rgb)
    return (round(red * 31 / 255) << 11) | (round(green * 63 / 255) << 5) | round(blue * 31 / 255)


def palette(points: Sequence[Point], steps: int = STEPS) -> list[int]:
    """The ramp at ``steps`` evenly spaced positions, as RGB565 words (weakest first)."""
    words = []
    for step in range(steps):
        t = step / (steps - 1)
        upper = next(i for i, (pos, _) in enumerate(points) if pos >= t or i == len(points) - 1)
        (p0, c0), (p1, c1) = points[max(upper - 1, 0)], points[upper]
        f = 0.0 if p1 == p0 else (t - p0) / (p1 - p0)
        mixed = (
            c0[0] + (c1[0] - c0[0]) * f,
            c0[1] + (c1[1] - c0[1]) * f,
            c0[2] + (c1[2] - c0[2]) * f,
        )
        words.append(rgb565(mixed))
    return words


def colour_index(w: int, ref: int = 0, k: int = 0) -> int:
    """The palette index the patched waterfall painter uses for the 10-bit sample ``w``."""
    return min(max(((w - 4 * ref) * (16 + k)) >> 8, 0), STEPS - 1)


def colour_index_d83(v: int, ref: int = 0, k: int = 0) -> int:
    """D8.3's index for the 8-bit sample ``v`` (its own ``k`` encoding: ``64 + k``)."""
    return min(max(((v - ref) * (64 + k)) >> 8, 0), STEPS - 1)


def window(ref: int, span: int) -> tuple[int, int]:
    """Settings bytes ``(ref, k)`` that spread ``ref .. ref + span`` over the 64 colours.

    ``ref`` and ``span`` are in 8-bit detector counts. The narrowest window, 16 counts, is
    64 levels of the 10-bit sample: one colour per level.
    """
    if not 0 <= ref <= 255 or not 16 <= span <= 256:  # noqa: PLR2004 - what fits the bytes
        msg = f"ref {ref} and span {span} need 0 <= ref <= 255 and 16 <= span <= 256"
        raise ValueError(msg)
    k = round(4096 / span) - 16
    return ref, k


def colours_used(ref: int, k: int, *, bits: int) -> int:
    """How many of the 64 colours a window can show from ``bits``-bit samples (8 or 10).

    8 bits is what the window would get from the stock top-8-bit sample (``w = 4 v``).
    """
    if bits == 10:  # noqa: PLR2004 - the two sample widths
        return len({colour_index(w, ref, k) for w in range(LEVELS_10)})
    return len({colour_index(4 * v, ref, k) for v in range(LEVELS_8)})


def trace_step(mode: int, acc: int, v: int) -> tuple[int, int]:
    """One sweep's update of a point's 8.8 accumulator; returns ``(acc, value drawn)``."""
    if mode == AVERAGED:
        acc += ((v << 8) - acc) >> 2
    elif mode == PEAK_HOLD:
        acc = max(acc - PEAK_DECAY, v << 8)
    else:
        return acc, v
    return acc, acc >> 8


def refresh(settings: bytes, record: bytes) -> bytes:
    """Settings after the sweep-start refresh: record bytes 16-18 unless byte 3 is non-zero."""
    if settings[3]:
        return settings
    return record[RECORD_SETTINGS] + settings[3:]


def palette_entries(ramps: dict[str, list[Point]]) -> str:
    """The TOML ``[[patch]]`` entries for the eight palettes, as in the patch set."""
    blocks = []
    stock = bytes(2 * STEPS)  # the slots are zero fill in stock V02-00
    digest = hashlib.sha256(stock).hexdigest()
    for slot, name in enumerate(MENU_ORDER):
        words = ", ".join(f"0x{w:04X}" for w in palette(ramps[name]))
        blocks.append(
            "[[patch]]\n"
            f"address = 0x{PALETTE_BASE + 0x80 * slot:08X}  # {name}\n"
            f'expected_sha256 = "{digest}"  # the {len(stock)} stock bytes this replaces\n'
            f"replacement = {{ u16_be = [{words}] }}\n"
            f'reason = "64-step waterfall palette for menu 118 value {slot} ({name})."\n'
            f'evidence = "{EVIDENCE}"\n'
        )
    return "\n".join(blocks)


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    entries = commands.add_parser("palettes", help="print the palette [[patch]] entries")
    entries.add_argument("ramps", type=Path)
    show = commands.add_parser("window", help="print the colour index for v = 0..255")
    show.add_argument("--ref", type=int, default=0)
    show.add_argument("--range", type=int, default=256, dest="span")
    args = parser.parse_args(argv)
    if args.command == "palettes":
        print(palette_entries(load_ramps(args.ramps)))
        return 0
    ref, k = window(args.ref, args.span)
    print(f"settings bytes: ref = {ref}, k = {k}")
    print(
        f"colours used: {colours_used(ref, k, bits=10)} from 10-bit samples, "
        f"{colours_used(ref, k, bits=8)} from 8-bit samples"
    )
    for v in range(0, 256, 8):
        print(
            f"v {v:3d}..{v + 7:3d}: "
            + " ".join(f"{colour_index(4 * x, ref, k):2d}" for x in range(v, v + 8))
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
