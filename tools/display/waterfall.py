r"""Host model of WS8's TFT waterfall patch (``patches/tft-waterfall/``).

It mirrors, step for step, what the patched TFT computes, so the mapping can be tested and
shown on a PC:

* :func:`palette` turns a ramp from ``ramps.json`` into the 64 RGB565 words the patch writes;
* :func:`colour_index` is the window the patched waterfall painter applies to the 8-bit
  detector value ``v``: ``clamp(((v - ref) * (64 + k)) >> 8, 0, 63)``, where ``ref`` and
  ``k`` are the settings bytes 0 and 1 (``k = 0`` and ``ref = 0`` is the full range);
* :func:`trace_step` is the per-point spectrum trace filter (averaged or peak-hold) in 8.8
  fixed point, as the hand-written routine does it.

Usage::

    # print the [[patch]] entries for the eight palettes
    uv run python tools/display/waterfall.py palettes patches/tft-waterfall/ramps.json
    # print the colour index for every detector value with a window
    uv run python tools/display/waterfall.py window --ref 40 --range 128
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Sequence

STEPS: Final = 64
#: Where the patch puts the palettes, in menu 118 order, 0x80 bytes apart.
PALETTE_BASE: Final = 0x0C001400
#: Menu 118 order (also the order of ``ramps.json``).
MENU_ORDER: Final = ("blue", "gray", "green", "orange", "purple", "red", "sky-blue", "multi")
#: Settings block: byte 0 ref, byte 1 k, byte 2 trace mode, byte 3 reserved.
SETTINGS: Final = 0x0C001800
#: Trace modes (settings byte 2).
AVERAGED, PEAK_HOLD = 0, 1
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


def colour_index(v: int, ref: int = 0, k: int = 0) -> int:
    """The palette index the patched waterfall painter uses for detector value ``v``."""
    return min(max(((v - ref) * (64 + k)) >> 8, 0), STEPS - 1)


def window(ref: int, span: int) -> tuple[int, int]:
    """Settings bytes ``(ref, k)`` that spread ``ref .. ref + span`` over the 64 colours."""
    if not 0 <= ref <= 255 or not 52 <= span <= 256:  # noqa: PLR2004 - what fits the bytes
        msg = f"ref {ref} and span {span} need 0 <= ref <= 255 and 52 <= span <= 256"
        raise ValueError(msg)
    k = round(16384 / span) - 64
    return ref, k


def trace_step(mode: int, acc: int, v: int) -> tuple[int, int]:
    """One sweep's update of a point's 8.8 accumulator; returns ``(acc, value drawn)``."""
    if mode == AVERAGED:
        acc += ((v << 8) - acc) >> 2
    elif mode == PEAK_HOLD:
        acc = max(acc - PEAK_DECAY, v << 8)
    else:
        return acc, v
    return acc, acc >> 8


def palette_entries(ramps: dict[str, list[Point]]) -> str:
    """The TOML ``[[patch]]`` entries for the eight palettes, as in the patch set."""
    blocks = []
    for slot, name in enumerate(MENU_ORDER):
        words = ", ".join(f"0x{w:04X}" for w in palette(ramps[name]))
        blocks.append(
            "[[patch]]\n"
            f"address = 0x{PALETTE_BASE + 0x80 * slot:08X}  # {name}\n"
            f'expected = "{"00" * 2 * STEPS}"\n'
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
    for v in range(0, 256, 8):
        print(
            f"v {v:3d}..{v + 7:3d}: "
            + " ".join(f"{colour_index(x, ref, k):2d}" for x in range(v, v + 8))
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
