from pathlib import Path

import lab_quick
import numpy as np
import pytest

from ft991a_lab import nlms_release as nr
from ft991a_lab import nlms_release_eval as rel
from ft991a_lab import nlms_release_tune as tune
from ft991a_lab import nlms_tune as nt


def test_frozen_candidates_change_only_the_release() -> None:
    names = [v.name for v in tune.CANDIDATES]
    assert names == ["fr 0.025", "fr 0.05", "U 2", "U 4", "U 8", "U 16"]
    for v in tune.CANDIDATES:
        assert v.references == nr.refined("x").references
        assert (v.release_s is None) != (v.ceiling == 0)


def test_tuning_events_differ_from_the_held_out_ones() -> None:
    t, h = tune.tuning_events(4.0), rel.held_out(4.0)
    assert t.impulsive_seed != h.impulsive_seed
    assert t.carrier_hz != h.carrier_hz
    assert t.classes[0].name == h.classes[0].name
    assert not np.array_equal(t.classes[0].clean, h.classes[0].clean)
    assert t.classes[0].name == nt.tuning_scenarios(4.0)[0].name


def test_score_order() -> None:
    good = tune.Score(
        stable=True,
        events_ok=True,
        worst_burst_s=0.1,
        worst_drop_s=0.0,
        new_fails=0,
        fails=20,
        change_db=0.3,
    )
    closer = tune.Score(
        stable=True,
        events_ok=True,
        worst_burst_s=0.4,
        worst_drop_s=0.0,
        new_fails=0,
        fails=20,
        change_db=0.1,
    )
    bad = tune.Score(
        stable=True,
        events_ok=False,
        worst_burst_s=0.0,
        worst_drop_s=0.0,
        new_fails=0,
        fails=0,
        change_db=0.0,
    )
    assert sorted([bad, good, closer], key=tune.Score.key) == [closer, good, bad]


def test_main_writes_the_tuning_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rel, "EVENT_S", (0.2, 0.3))
    quick = lab_quick.settle(monkeypatch)
    cfg = tune.Config(
        candidates=(nr.refined("fr", release_s=0.025), nr.refined("u", ceiling=4)),
        tune_s=quick,
        event_s=quick,
        stress_s=0.3,
        dbfs=(-25.0,),
        levels=(8,),
        event_levels=(8,),
        stress_levels=(1,),
        workers=1,
    )
    out = tmp_path / "t.md"
    assert tune.main(["--out", str(out), "--workers", "1"], base=cfg) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D11.1c release mechanism: tuning results")
    assert "| fr | stable |" in text
    assert "Chosen: `" in text
    assert "## Events on 'voice + white 5 dB'" in text
