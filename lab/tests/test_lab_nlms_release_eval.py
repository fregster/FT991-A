from dataclasses import replace
from pathlib import Path

import lab_quick
import numpy as np
import pytest

from ft991a_lab import SAMPLE_RATE_HZ, dnr_eval, metrics, nlms
from ft991a_lab import dnr_cp_eval as cp
from ft991a_lab import dnr_lms as d
from ft991a_lab import nlms_release as nr
from ft991a_lab import nlms_release_eval as rel

FS = SAMPLE_RATE_HZ


def test_models_build_the_right_dnr() -> None:
    assert isinstance(rel.Model(nr.refined("x", ceiling=4)).make(), nr.ReleaseDnr)
    assert type(rel.REFINED.make()) is nlms.NlmsDnr
    assert type(rel.STAGE_A.make()) is d.LmsDnr


def test_rtty_is_two_tone_fsk_at_unit_rms() -> None:
    x = rel.rtty(1.0, seed=1)
    assert len(x) == FS
    assert float(np.sqrt(np.mean(x * x))) == pytest.approx(1.0)
    spectrum = np.abs(np.fft.rfft(x))
    freqs = np.fft.rfftfreq(len(x), 1.0 / FS)
    top = freqs[np.argsort(spectrum)[-40:]]
    near = np.min(np.abs(top[:, None] - np.asarray(rel.RTTY_HZ)[None, :]), axis=1)
    assert np.all(near < 100.0)


def test_held_out_burst_is_d56s() -> None:
    sources = rel.held_out(4.0)
    assert [s.name for s in sources.classes] == [
        "voice + white 5 dB",
        "CW 700 Hz + white 0 dB",
        "RTTY + white 0 dB",
    ]
    assert rel.EVENT_S == cp.BURST_S
    for kind in rel.BURSTS:
        got = rel.event_pair(sources.classes[0], kind, sources, 4.0)
        want = cp.burst_signal(4.0, kind)
        assert np.allclose(got[0], want[0], rtol=1e-12, atol=1e-15)
        assert np.allclose(got[1], want[1], rtol=1e-12, atol=1e-15)


def test_noise_drop_pair() -> None:
    sources = rel.held_out(4.0)
    scen = sources.classes[0]
    x, ref = rel.event_pair(scen, "drop -20", sources, 4.0)
    b = round(rel.EVENT_S[1] * FS)
    assert np.array_equal(x[b:], ref[b:])
    clean, noise, noisy = scen.mix(rel.EVENT_DBFS)
    assert np.allclose(x[:b], noisy[:b])
    assert np.allclose(ref - clean, 0.1 * noise)


def test_recovery_measure() -> None:
    block = metrics.STABILITY_BLOCK
    n = 5 * FS
    x = np.ones(n)
    ref = np.ones(n)
    out = ref.copy()
    r = rel.recovery(out, ref, x)
    assert r.peak_gain_db == pytest.approx(0.0, abs=1e-9)
    assert r.recovery_s == 0.0
    end = -(-round(rel.EVENT_S[1] * FS) // block) * block
    out[end + 2 * block : end + 3 * block] = 0.1
    out[round(rel.EVENT_S[0] * FS)] = 30.0
    r = rel.recovery(out, ref, x)
    assert r.recovery_s == pytest.approx(3 * block / FS)
    assert r.peak_gain_db == pytest.approx(10.0 * np.log10((900.0 + 479.0) / 480.0))


def test_gate_cells() -> None:
    def rc(rec: float, peak: float = 0.0) -> rel.Recovery:
        return rel.Recovery(peak, rec)

    assert rel.burst_ok(rc(0.2), rc(0.4), rc(3.0))
    assert not rel.burst_ok(rc(0.6), rc(1.0), rc(3.0))
    assert not rel.burst_ok(rc(0.3), rc(0.2), rc(3.0))
    assert not rel.burst_ok(rc(0.2, 0.6), rc(0.4), rc(3.0, 0.0))
    assert rel.burst_ok(rc(0.2, 0.4), rc(0.4), rc(3.0, 0.0))
    assert rel.drop_ok(rc(0.08), rc(0.04))
    assert not rel.drop_ok(rc(0.12), rc(0.04))
    assert not rel.drop_ok(rc(0.6), rc(0.6))
    assert rel.fmt_recovery(rc(0.25, -0.04)) == "-0.0 / 0.25"


def _tiny(variant: nr.ReleaseVariant, quick: float) -> rel.Config:
    return rel.Config(
        variant,
        event_s=quick,
        stability_s=0.3,
        levels=(1,),
        bisect_steps=1,
        sweep_levels=(8,),
        sweep_dbfs=(-30.0, -10.0),
        quality_s=quick,
        gate_levels=(8,),
        gate_dbfs=(-30.0,),
        workers=1,
    )


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> float:
    monkeypatch.setattr(rel, "EVENT_S", (0.2, 0.3))
    return lab_quick.settle(monkeypatch)


def test_report_end_to_end(tmp_path: Path, quick: float) -> None:
    out = tmp_path / "r.md"
    cfg = _tiny(nr.refined("same"), quick)
    assert rel.main(["--out", str(out), "--workers", "1"], base=cfg) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D11.1c NLMS burst recovery")
    assert "Candidate: `same`" in text
    for section in ("## 1.", "### RTTY + white 0 dB", "## 2.", "## 3.", "## 4."):
        assert section in text
    # Identical to nlms-refined: no new FAIL and nothing listed as changed.
    assert "New FAIL cells (FAIL for the candidate, not for `nlms-refined`): none." in text
    assert "| 4. D11.1 gate: <= 32 FAIL, no new FAIL | pass |" in text


def test_gate_section_flags_a_worse_candidate(quick: float) -> None:
    bad = replace(nr.refined("bad", ceiling=4), references=(-70.0,) * nlms.MAX_LEVEL)
    verdicts = rel.Verdicts()
    lines = rel.gate_section(_tiny(bad, quick), verdicts)
    text = "\n".join(lines)
    assert "FAIL for the candidate, not for `nlms-refined`): none." not in text
    assert not verdicts.items["4. D11.1 gate: <= 32 FAIL, no new FAIL"]
    summary = rel.Verdicts({"a": True, "b": False})
    assert not all(summary.items.values())


def test_overall_fail_line(quick: float, monkeypatch: pytest.MonkeyPatch) -> None:
    def failing(_cfg: rel.Config, verdicts: rel.Verdicts) -> list[str]:
        verdicts.items["x"] = False
        return []

    monkeypatch.setattr(rel, "event_section", failing)
    monkeypatch.setattr(rel, "keep_section", failing)
    monkeypatch.setattr(rel, "gate_section", failing)
    text = rel.report(_tiny(nr.refined("same"), quick))
    assert "Overall: **FAIL**." in text


def test_wavs(tmp_path: Path, quick: float) -> None:
    cfg = _tiny(nr.refined("cand", ceiling=4), quick)
    assert rel.main(["--wav", str(tmp_path)], base=cfg) == 0
    names = sorted(p.name for p in tmp_path.iterdir())
    assert len(names) == 12
    assert "impulsive-L08-0-input.wav" in names
    assert "drop-20-L08-3-cand.wav" in names
    assert dnr_eval.REFERENCE_DBFS == rel.EVENT_DBFS


def test_full_config_is_the_chosen_variant() -> None:
    assert rel.FULL.variant is nr.NLMS_REFINED_CEIL
    assert rel.FULL.candidate.name == "nlms-refined-ceil"
