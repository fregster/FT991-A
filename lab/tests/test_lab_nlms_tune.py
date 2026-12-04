import math
from dataclasses import replace
from pathlib import Path

import lab_quick
import numpy as np
import pytest

from ft991a_lab import dnr_eval, nlms, nlms_tune
from ft991a_lab import nlms_eval as ev


def _q(gain: float, kurt: float = 1.0) -> dnr_eval.Quality:
    return dnr_eval.Quality(gain, 0.0, 0.0, kurt, float("nan"))


def test_tuning_signals_differ_from_the_held_out_set() -> None:
    tune = nlms_tune.tuning_scenarios(1.0)
    held = dnr_eval.scenarios(1.0)
    assert [s.name for s in tune[:4]] == [s.name for s in held[:4]]
    assert [s.name for s in tune[4:]] == list(nlms_tune.TONES)
    for t, h in zip(tune, held, strict=True):
        assert not np.array_equal(t.noise, h.noise) or not np.array_equal(t.clean, h.clean)
    stress = nlms_tune.tuning_stress(1.0)
    assert len(stress) == 4
    for x in stress.values():
        assert float(np.max(np.abs(x))) == pytest.approx(1.0)
    assert not set(nlms_tune.TUNE_DBFS) & set(ev.FULL.gate_dbfs)


def test_bound_and_reference_table() -> None:
    c = nlms_tune.Candidate(0.25, 16, -34.0)
    assert c.variant().smoothing_s == 0.25
    assert c.variant().cap == 16
    assert c.within_bound(3)
    assert not nlms_tune.Candidate(0.25, 16, -30.0).within_bound(8)
    edge = nlms_tune.max_reference(8, 16)
    assert nlms_tune.Candidate(0.25, 16, edge - 0.01).within_bound(8)
    table = nlms_tune.reference_table({3: -40.0, 12: -28.0}, 4)
    assert len(table) == nlms.MAX_LEVEL
    assert table[0] == table[2] == -40.0
    assert table[14] == -28.0
    assert table[6] == pytest.approx(-40.0 + 12.0 * 4 / 9, abs=0.01)
    capped = nlms_tune.reference_table({1: -10.0}, 16)
    v = nlms.NlmsVariant("t", nlms_tune.BASE.base, -34.0, references=capped, cap=16)
    assert v.worst_step() <= nlms.WORST_STEP


def test_outcome_scores_only_gated_cells() -> None:
    cells = [
        ("voice + white 5 dB", _q(5.0), _q(4.0)),
        ("voice + white 5 dB", _q(1.0), _q(4.0)),
        ("voice + white 5 dB", _q(1.0), _q(-30.0)),
        (nlms_tune.TONES[0], _q(-9.0), _q(4.0)),
    ]
    o = nlms_tune.outcome(cells, 2, stable=True)
    assert o == nlms_tune.Outcome(stable=True, fails=1, margin=-3.0)
    assert nlms_tune.outcome(cells[2:], 2, stable=False) == nlms_tune.Outcome(
        stable=False, fails=0, margin=math.inf
    )
    assert o.key() == (False, 1, 3.0)


def test_selection_helpers() -> None:
    a = nlms_tune.Candidate(0.1, 4, -34.0)
    b = nlms_tune.Candidate(0.1, 4, -40.0)
    found = {
        (a, 3): nlms_tune.Outcome(stable=True, fails=2, margin=0.0),
        (b, 3): nlms_tune.Outcome(stable=True, fails=2, margin=0.0),
    }
    assert nlms_tune._best(found, [b, a], 3) == (a, found[a, 3])  # noqa: SLF001
    assert nlms_tune._best(found, [a, b], 8) is None  # noqa: SLF001
    row = nlms_tune.Stage1Row(
        0.1,
        4,
        ((a, nlms_tune.Outcome(stable=False, fails=1, margin=math.inf)), None, (b, found[b, 3])),
    )
    assert row.key() == (2, 3, -0.0)
    assert nlms_tune._fmt(None) == "none admissible"  # noqa: SLF001
    shaky = nlms_tune.Outcome(stable=False, fails=1, margin=2.0)
    assert nlms_tune._fmt((a, shaky)).endswith("UNSTABLE")  # noqa: SLF001


TINY = nlms_tune.Config(
    tune_s=4.5,
    stress_s=0.3,
    dbfs=(-30.0,),
    taus=(0.25,),
    caps=(16,),
    stage1_levels=(3,),
    stage1_refs=(-40.0, -10.0),
    stage2_levels=(3,),
    stage2_refs=(-40.0, -10.0),
    workers=1,
)


def test_main_writes_the_tuning_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    quick = lab_quick.settle(monkeypatch)
    out = tmp_path / "t.md"
    cfg = replace(TINY, tune_s=quick)
    assert nlms_tune.main(["--out", str(out), "--workers", "1"], base=cfg) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D11.1b NLMS energy-pass tuning")
    assert "Chosen: tau = 0.25 s, C = 16." in text
    assert "| -10 | bound |" in text
    assert "smoothing_s=0.25" in text


def test_gate_regions() -> None:
    tone = ev.TONE_SCENARIOS[0]
    assert ev.region("voice + white 5 dB", -50.0) == "voice <= -30 dBFS"
    assert ev.region("voice + white 5 dB", -20.0) == "voice -20 dBFS"
    assert ev.region("voice + white 5 dB", -10.0) == "voice >= -10 dBFS"
    assert ev.region(tone, -30.0) == "tones <= -30 dBFS"
    assert ev.region(tone, -20.0) == "tones >= -20 dBFS"
    assert ev.region("x", -3.0, tones=("x",)) == "tones >= -20 dBFS"
    assert {ev.region(s, db) for s in (tone, "v") for db in (-50.0, -20.0, -3.0)} == set(ev.REGIONS)
    assert ev.verdict("x", 1, _q(0.0), _q(9.0), tones=("x",)) == "exempt"
