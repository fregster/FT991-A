"""WS8 D8.1 mock-up: our own waterfall colour ramps, quantised to RGB565, on synthetic data.

Nothing here is taken from Yaesu or any other software. The ramps are defined below as a few
hand-picked control points and interpolated linearly in sRGB; they are *inspired by* the
general idea of perceptual maps (monotonic lightness, no green "hump"), not copied from any
published colour-map table.

What it does:
  * builds each ramp at N steps (default 64), quantises to RGB565 (the TFT frame-buffer format),
    and reports how many distinct RGB565 colours survive (RGB565 has only 32/64/32 levels);
  * renders a 299-px-wide synthetic waterfall (the TFT buffer width) with three mappings:
      A  stock-like: 29 steps, linear in detector counts (round(v*29/255)-1, as the TFT does);
      B  64 steps, linear;
      C  64 steps with a reference level and range ("contrast") window;
    and writes a PNG (pure Python, no numpy/PIL) to the path given, scaled up 2x for viewing;
  * optionally prints the RGB565 words of a ramp (big-endian, as the TFT stores palettes).

The synthetic detector value is an 8-bit "log-amp" reading: noise floor plus a few carriers,
one drifting, one keyed (CW-like) and one wide (SSB-like). No firmware is read.

Usage:
  python3 -I palette_mockup.py OUT.png [--steps 64] [--dump RAMPNAME]
Do not commit the PNG unless it is tiny and clearly ours.
"""

from __future__ import annotations

import math
import random
import struct
import sys
import zlib

# --- our ramps: (position 0..1, (r, g, b) 0..255). Low signal first, strong signal last. -------
RAMPS: dict[str, list[tuple[float, tuple[int, int, int]]]] = {
    # dark navy -> violet -> red-orange -> pale yellow; monotonic lightness ("ember")
    "ember": [
        (0.00, (4, 4, 20)),
        (0.25, (60, 16, 100)),
        (0.50, (170, 40, 90)),
        (0.75, (245, 120, 30)),
        (1.00, (255, 250, 180)),
    ],
    # deep blue -> teal -> green -> yellow; monotonic lightness ("tide")
    "tide": [
        (0.00, (10, 8, 50)),
        (0.30, (30, 70, 140)),
        (0.55, (20, 150, 140)),
        (0.80, (120, 210, 80)),
        (1.00, (250, 240, 60)),
    ],
    # black -> white grey ramp, the baseline for comparing quantisation
    "mono": [(0.0, (0, 0, 0)), (1.0, (255, 255, 255))],
    # stock-like look for comparison only: black -> blue -> white (our own control points)
    "classic": [(0.0, (0, 0, 0)), (0.5, (0, 40, 230)), (1.0, (255, 255, 255))],
}

WIDTH = 299  # TFT scope buffer width in pixels
ROWS = 60  # rows of history to render per panel


def lerp_ramp(points: list[tuple[float, tuple[int, int, int]]], t: float) -> tuple[int, int, int]:
    """Interpolate the ramp at t in [0, 1]."""
    t = min(max(t, 0.0), 1.0)
    for (p0, c0), (p1, c1) in zip(points, points[1:], strict=False):
        if t <= p1:
            f = 0.0 if p1 == p0 else (t - p0) / (p1 - p0)
            return tuple(round(a + (b - a) * f) for a, b in zip(c0, c1, strict=True))  # type: ignore[return-value]
    return points[-1][1]


def to565(rgb: tuple[int, int, int]) -> int:
    r, g, b = rgb
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def from565(w: int) -> tuple[int, int, int]:
    r, g, b = (w >> 11) & 31, (w >> 5) & 63, w & 31
    return (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)


def build(name: str, steps: int) -> list[int]:
    pts = RAMPS[name]
    return [to565(lerp_ramp(pts, i / (steps - 1))) for i in range(steps)]


# --- synthetic detector data ------------------------------------------------------------------
def synth_row(row: int, rng: random.Random) -> list[int]:
    out = []
    for x in range(WIDTH):
        v = 40 + rng.gauss(0, 6)  # noise floor, about 40/255
        for cx, amp, w in ((60, 120, 1.5), (150 + 20 * math.sin(row / 15), 90, 1.2), (240, 60, 12)):
            v += amp * math.exp(-(((x - cx) / w) ** 2))
        if (row // 3) % 2 == 0:  # keyed carrier
            v += 70 * math.exp(-(((x - 110) / 1.3) ** 2))
        v += 25 * math.exp(-(((x - 200) / 2.0) ** 2))  # weak carrier just above the floor
        out.append(max(0, min(255, round(v))))
    return out


def map_stock(v: int) -> float:
    """TFT stock mapping: idx = clamp(round(29*v/255) - 1, 0, 28), 29 levels."""
    idx = min(max(round(29 * v / 255) - 1, 0), 28)
    return idx / 28


def map_linear(v: int) -> float:
    return v / 255


def map_window(v: int, ref: int = 30, rng_: int = 140) -> float:
    """Reference level and range window ("contrast"): ref -> darkest, ref+range -> brightest."""
    return (v - ref) / rng_


def render(path: str, steps: int) -> None:
    rng = random.Random(991)
    data = [synth_row(r, rng) for r in range(ROWS)]
    panels = [
        (build("classic", 29), map_stock),
        (build("ember", steps), map_linear),
        (build("ember", steps), map_window),
        (build("tide", steps), map_window),
    ]
    gap = 4
    width = WIDTH
    height = len(panels) * (ROWS + gap)
    pix = [[(40, 40, 40)] * width for _ in range(height)]
    for p, (pal, fn) in enumerate(panels):
        n = len(pal)
        for r, row in enumerate(data):
            y = p * (ROWS + gap) + r
            for x, v in enumerate(row):
                t = min(max(fn(v), 0.0), 1.0)
                pix[y][x] = from565(pal[round(t * (n - 1))])
    write_png(path, pix, scale=2)


def write_png(path: str, pix: list[list[tuple[int, int, int]]], scale: int = 1) -> None:
    h, w = len(pix), len(pix[0])
    raw = bytearray()
    for row in pix:
        line = bytearray([0])
        for c in row:
            line += bytes(c) * scale
        raw += bytes(line) * scale

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    ihdr = struct.pack(">IIBBBBB", w * scale, h * scale, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    steps = int(argv[argv.index("--steps") + 1]) if "--steps" in argv else 64
    for name in RAMPS:
        for n in (29, 64, 128, 256):
            pal = build(name, n)
            print(f"{name:8s} {n:3d} steps -> {len(set(pal)):3d} distinct RGB565 colours")
    if "--dump" in argv:
        pal = build(argv[argv.index("--dump") + 1], steps)
        print(" ".join(f"{w:04x}" for w in pal))
    render(argv[0], steps)
    print(f"wrote {argv[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
