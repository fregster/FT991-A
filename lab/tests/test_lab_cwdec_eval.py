from dataclasses import replace
from pathlib import Path

import pytest

from ft991a_lab import cw_metrics as m
from ft991a_lab import cw_signals as s
from ft991a_lab import cwdec, cwdec_cost, cwdec_gates
from ft991a_lab import cwdec_eval as e


def tiny_set() -> list[s.Scenario]:
    """A few short scenarios that reach every table of the report."""
    out = [
        s.Scenario(f"machine {w} WPM, +6 dB", "machine", 1, s.Sending(w), n_chars=4, snr_db=6.0)
        for w in s.MACHINE_WPM
    ]
    out += [
        s.Scenario("BW 100 Hz, 20 WPM, +20 dB", "bw", 2, n_chars=4, snr_db=20.0),
        s.Scenario("BW 100 Hz, 20 WPM, -9 dB", "bw", 3, n_chars=4, snr_db=-9.0),
        s.Scenario(
            "Farnsworth 25/12 WPM, +20 dB",
            "farnsworth",
            4,
            s.Sending(25, farnsworth_wpm=12),
            n_chars=4,
            snr_db=20.0,
        ),
        s.Scenario("hand 20 WPM, +20 dB", "hand", 5, s.HAND, n_chars=4, snr_db=20.0),
        s.Scenario("poor fist 20 WPM, +20 dB", "hand-poor", 6, s.HAND_POOR, n_chars=4),
        s.Scenario("level +0 dB", "level", 7, n_chars=4, snr_db=6.0),
        s.Scenario("level +20 dB", "level", 8, n_chars=4, snr_db=6.0, level_db=20.0),
        s.Scenario("noise only, BW 50 Hz", "noise", 9, bw_hz=50.0, snr_db=0.0, duration_s=3.0),
        s.Scenario("carrier only", "carrier", 10, snr_db=20.0, duration_s=11.0),
    ]
    return out


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[e.Run]:
    monkeypatch.setattr(s, "development_set", tiny_set)
    return e.evaluate_set("development")


def test_runs_are_scored(runs: list[e.Run]) -> None:
    by_cell = e.by_cell(runs)
    machine = by_cell["machine 20 WPM, +6 dB"][0]
    assert machine.chars.length == len(m.normalise(machine.reference))
    assert e.cell_cer([machine]) == pytest.approx(machine.chars.errors / machine.chars.length)
    assert e.cell_wer([machine]) >= 0.0
    noise = by_cell["noise only, BW 50 Hz"]
    assert noise[0].reference == ()
    assert e.cell_false_per_min(noise) == 0.0
    assert noise[0].false_chars == 0


def test_decoder_config_follows_the_cell() -> None:
    base = cwdec.Config()
    noise = s.Scenario("n", "noise", 1, bw_hz=25.0)
    assert e.decoder_config(noise, base).bw_hz == 25.0
    assert e.decoder_config(replace(noise, kind="machine"), base).bw_hz == 100.0


def test_held_out_is_locked_while_proposed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cwdec_gates, "STATUS", "PROPOSED")
    with pytest.raises(e.HeldOutLockedError, match="locked"):
        e.evaluate_set("held-out")
    monkeypatch.setattr(cwdec_gates, "STATUS", "SET")
    assert e.scenarios("held-out") == s.heldout_set()
    with pytest.raises(ValueError, match="unknown set"):
        e.scenarios("training")


def test_gate_values(runs: list[e.Run]) -> None:
    for gate in cwdec_gates.GATES:
        value, where = e.gate_value(gate, runs)
        assert isinstance(value, float)
        assert where
    assert e.gate_value(cwdec_gates.GATES[-1], runs)[0] == cwdec_cost.state_bytes()
    nothing = cwdec_gates.Gate("X", "none", "cer", 0.0, ("qsb",))
    assert e.gate_value(nothing, runs)[1] == "no cells"
    bad = cwdec_gates.Gate("X", "none", "loudness", 0.0, ("machine",))
    with pytest.raises(ValueError, match="unknown metric"):
        e.gate_value(bad, runs)
    wpm_filter = cwdec_gates.Gate("X", "w", "cer", 0.0, ("machine",), 6.0, (15,))
    assert list(e.selected(wpm_filter, runs)) == ["machine 15 WPM, +6 dB"]
    strict = cwdec_gates.Gate("X", "s", "cer", 0.0, ("machine",), 10.0)
    assert e.gate_value(strict, runs)[1] == "no cells"


def test_undecoded_runs_count_as_worst(runs: list[e.Run]) -> None:
    r = replace(runs[0], acquisition=None, latencies=())
    assert e.acquisition_chars(r) == float("inf")
    assert e.latency_excess_ms(r) == float("inf")


def test_snr_at_half_cer() -> None:
    assert e.snr_at_half_cer([(0.0, 0.1), (3.0, 0.0)]) == 0.0
    assert e.snr_at_half_cer([(0.0, 0.9), (3.0, 0.1)]) == pytest.approx(1.5)
    assert e.snr_at_half_cer([(0.0, 0.9), (3.0, 0.8)]) is None


def test_report_and_main(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(s, "development_set", tiny_set)
    out = tmp_path / "r.md"
    assert e.main(["--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "## Gates" in text
    assert "preview for development" in text
    assert "| 100 Hz |" in text
    assert "never" in text
    assert "total state" in text
    monkeypatch.setattr(cwdec_gates, "STATUS", "SET")
    monkeypatch.setattr(s, "heldout_set", tiny_set)
    assert "this is the verdict" in e.report("held-out")
