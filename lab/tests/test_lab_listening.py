import csv
import wave
from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import listening as li


def _read(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, 12_000)
        return np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float64)


def test_render_writes_matched_blind_pairs(tmp_path: Path) -> None:
    items = li.render(tmp_path, duration_s=6.0, seed=1, settle_s=1.0)
    assert [it.index for it in items] == list(range(1, 7))
    assert {it.wiener_is for it in items} == {"A", "B"}  # seed 1 draws both
    for it in items:
        noisy, a, b = (_read(tmp_path / f"{it.index:02d}-{s}.wav") for s in ("noisy", "A", "B"))
        assert len(noisy) == len(a) == len(b)
        assert np.max(np.abs(np.concatenate((noisy, a, b)))) <= 0.5 * 32767 + 1
        rms = [float(np.sqrt(np.mean(x * x))) for x in (noisy, a, b)]
        assert max(rms) / min(rms) < 1.02  # loudness matched
    with (tmp_path / "key.csv").open(encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["item", "scenario", "wiener", "stage_a"]
    assert all({r[2], r[3]} == {"A", "B"} for r in rows[1:])


def test_main(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert li.main(["--out", str(tmp_path / "set"), "--seconds", "5.5", "--seed", "3"]) == 0
    assert "wrote 18 WAV files" in capsys.readouterr().out
