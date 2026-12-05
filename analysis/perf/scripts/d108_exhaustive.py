"""WS10 D10.8: exhaustive differential emulation of the scope column loops (lab script).

Runs the loop region of each stock painter and of ``patches/perf-tft-paint/`` in our SH-2A
interpreter for every (sprite, level) pair the stock prefix can produce (seven sprites x
levels 0..N-1, see tests/golden/test_perf_tft_paint.py), every x from -2 to 298 and an
even and an odd point index, and compares every byte written and the callee-saved state.

    uv run python -I analysis/perf/scripts/d108_exhaustive.py <TFT_AH067M_V02-00.bin> [jobs]

The stock file is checked by SHA-256 and only read; nothing derived from it is written.
"""

from __future__ import annotations

import hashlib
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests" / "golden"))

STOCK_SHA = "7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4"
_IMAGES: tuple[bytes, bytes] | None = None


def _init(stock_path: str) -> None:
    global _IMAGES  # noqa: PLW0603 - one pair of images per worker
    from ft991a.build import apply_patch_sets  # noqa: PLC0415
    from ft991a.patchset import PatchSet  # noqa: PLC0415

    stock = Path(stock_path).read_bytes()
    if hashlib.sha256(stock).hexdigest() != STOCK_SHA:
        raise SystemExit("not TFT V02-00")
    patch = ROOT / "patches" / "perf-tft-paint" / "perf-tft-paint.toml"
    ours = apply_patch_sets(stock, [PatchSet.from_bytes(patch.read_bytes())]).image
    _IMAGES = (stock, ours)


def _chunk(job: tuple[str, int, int]) -> tuple[int, int, int, list[tuple]]:
    import test_perf_tft_paint as t  # noqa: PLC0415

    assert _IMAGES is not None
    stock, ours = _IMAGES
    name, sprite, level = job
    cases = steps_stock = steps_ours = 0
    bad = []
    for column in range(-2, 299):
        for index in (2, 1):
            case = (name, sprite, level, index, column)
            want, got = t.loops(stock, *case), t.loops(ours, *case)
            cases += 1
            steps_stock += want[2]
            steps_ours += got[2]
            if want[:2] != got[:2]:
                bad.append(case)
    return cases, steps_stock, steps_ours, bad


def main() -> int:
    import test_perf_tft_paint as t  # noqa: PLC0415

    jobs = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    work = [
        (name, sprite, level)
        for name, (_, _, _, rows, _, _, sprites) in t.PAINTERS.items()
        for sprite in sprites
        for level in range(rows)
    ]
    total = [0, 0, 0]
    failures: list[tuple] = []
    with ProcessPoolExecutor(jobs, initializer=_init, initargs=(sys.argv[1],)) as pool:
        for cases, s, o, bad in pool.map(_chunk, work):
            total[0] += cases
            total[1] += s
            total[2] += o
            failures += bad
    print(f"cases {total[0]}, mismatches {len(failures)}")
    print(f"steps: stock {total[1]}, ours {total[2]}")
    for case in failures[:20]:
        print("MISMATCH", case)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
