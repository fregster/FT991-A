import numpy as np
import pytest

from ft991a_lab import both as b
from ft991a_lab import dnr_eval, metrics, nlms, signals
from ft991a_lab import dnr_lms as d
from ft991a_lab import wiener as w


def _x(seconds: float = 1.0, seed: int = 3) -> np.ndarray:
    return dnr_eval.at_dbfs(signals.white_noise(seconds, seed=seed), -30.0)


def test_design_names_latency_and_inputs() -> None:
    series = b.Design(b.Topology.LMS_WIENER, d.STAGE_A)
    assert series.name == "lms>wiener/512"
    assert series.latency == w.LATENCY + b.LMS_DELAY
    assert series.lms_feeds_on_input
    back = b.Design(b.Topology.WIENER_LMS, d.STAGE_A, 256)
    assert back.latency == w.layout(256).latency + b.LMS_DELAY
    assert not back.lms_feeds_on_input
    par = b.Design(b.Topology.PARALLEL, d.STAGE_A, 256, 0.25)
    assert par.name == "parallel(0.25)/256"
    assert par.latency == 240
    tonal = b.Design(b.Topology.TONAL, nlms.NLMS_FTDX10)
    assert tonal.name == "tonal/512"
    assert tonal.latency == w.LATENCY


def test_make_lms_picks_the_code_path() -> None:
    assert isinstance(b.make_lms(nlms.NLMS_FTDX10), nlms.NlmsDnr)
    plain = b.make_lms(d.STAGE_A)
    assert type(plain) is d.LmsDnr


def test_delay_line() -> None:
    line = b.Delay(5)
    first = line.process_block(np.arange(1, 4, dtype=np.float32))
    second = line.process_block(np.arange(4, 7, dtype=np.float32))
    assert first.tolist() == [0.0, 0.0, 0.0]
    assert second.tolist() == [0.0, 0.0, 1.0]


def test_protect_mask_marks_a_peak_and_its_guard_only() -> None:
    flat = np.ones(64, dtype=np.float32)
    band = np.ones(64, dtype=bool)
    assert not b.protect_mask(flat, band).any()
    peaked = flat.copy()
    peaked[30] = 50.0
    mask = b.protect_mask(peaked, band)
    assert np.flatnonzero(mask).tolist() == [29, 30, 31]
    outside = band.copy()
    outside[30] = False
    assert not b.protect_mask(peaked, outside).any()
    edge = flat.copy()
    edge[0] = 50.0
    assert np.flatnonzero(b.protect_mask(edge, band)).tolist() == [0, 1]
    pink = (1.0 / np.arange(1, 65)).astype(np.float32)
    assert not b.protect_mask(pink, band).any()


def test_tonal_wiener_protects_a_steady_tone() -> None:
    fs = dnr_eval.FS
    n = np.arange(fs * 2)
    tone = (0.05 * np.sin(2 * np.pi * 1000.0 * n / fs)).astype(np.float32)
    noise = _x(2.0).astype(np.float32)
    plain = w.WienerNr()
    tonal = b.TonalWiener()
    x = tone + noise
    for k in range(len(x) // 48):
        span = slice(48 * k, 48 * (k + 1))
        plain.process_block(x[span], 15)
        tonal.process_pair(x[span], tone[span], 15)
    hz = np.fft.rfftfreq(w.FRAME, 1.0 / fs)
    k1 = int(np.argmin(np.abs(hz - 1000.0)))
    assert tonal.protected[k1]
    assert tonal.last_gain[k1] == 1.0
    assert plain.last_gain[k1] < 0.5
    assert tonal.protected.sum() <= 5
    assert not tonal.protected[~tonal.band].any()


def test_tonal_wiener_bypass_ignores_the_detector() -> None:
    tonal = b.TonalWiener()
    block = np.ones(48, dtype=np.float32)
    assert np.array_equal(tonal.process_pair(block, block, 0), block)
    assert len(tonal.det_pending) == 0


@pytest.mark.parametrize("topology", list(b.Topology))
def test_precomputed_lms_output_changes_nothing(topology: b.Topology) -> None:
    design = b.Design(topology, d.STAGE_A, 256)
    x = _x(0.6)
    live = b.BothNr(design).process(x, 8)
    if design.lms_feeds_on_input:
        pre = b.make_lms(d.STAGE_A).process(x, 8)
        assert np.array_equal(b.BothNr(design).process(x, 8, pre), live)
    assert live.dtype == np.float32
    assert len(live) == len(x) // 48 * 48


def test_series_are_the_compositions() -> None:
    x = _x(0.6)
    lms_first = b.BothNr(b.Design(b.Topology.LMS_WIENER, d.STAGE_A)).process(x, 5)
    want = w.WienerNr().process(d.LmsDnr(d.STAGE_A).process(x, 5), 5)
    assert np.array_equal(lms_first, want)
    wiener_first = b.BothNr(b.Design(b.Topology.WIENER_LMS, d.STAGE_A)).process(x, 5)
    want = d.LmsDnr(d.STAGE_A).process(w.WienerNr().process(x, 5), 5)
    assert np.array_equal(wiener_first, want)


def test_parallel_end_weights_are_the_aligned_parents() -> None:
    x = _x(0.6)
    lms = d.LmsDnr(d.STAGE_A).process(x, 5)
    shift = w.LATENCY - b.LMS_DELAY
    only_lms = b.BothNr(b.Design(b.Topology.PARALLEL, d.STAGE_A, 512, 1.0)).process(x, 5)
    assert np.array_equal(only_lms[shift:], lms[:-shift])
    assert not only_lms[:shift].any()
    only_wiener = b.BothNr(b.Design(b.Topology.PARALLEL, d.STAGE_A, 512, 0.0)).process(x, 5)
    assert np.array_equal(only_wiener, w.WienerNr().process(x, 5))


@pytest.mark.parametrize("parent", [d.STAGE_A, nlms.NLMS_FTDX10])
def test_lms_delay_matches_both_parents(parent: b.LmsParent) -> None:
    clean, _, noisy = dnr_eval.scenarios(6.0)[0].mix()
    out = b.make_lms(parent).process(noisy, 1).astype(np.float64)
    tail = slice(48_000, len(out))
    assert metrics.align(clean[tail], out[tail], 100).delay == b.LMS_DELAY


def test_cost_and_state() -> None:
    c = b.CostInputs(wiener_frame=100_000, lms_block=20_000, fft=10_000)
    tonal = b.Design(b.Topology.TONAL, d.STAGE_A)
    assert b.added_cycles(tonal, c) == {
        "over_wiener": 20_000 + 10_000 + 30 * w.BINS,
        "over_lms": 100_000 + 10_000 + 30 * w.BINS,
    }
    par = b.Design(b.Topology.PARALLEL, d.STAGE_A)
    assert b.added_cycles(par, c)["over_lms"] == 100_000 + 144
    series = b.Design(b.Topology.LMS_WIENER, d.STAGE_A)
    assert b.added_cycles(series, c) == {"over_wiener": 20_000, "over_lms": 100_000}
    assert b.added_bytes(series) == 0
    assert b.added_bytes(par) == 4 * (w.LATENCY - b.LMS_DELAY)
    assert b.added_bytes(tonal) == 4 * (512 + 256 + 257)
    assert b.BLOCK_BUDGET == 1_474_560


def test_detector_label_and_design_name() -> None:
    assert b.DEFAULT_DETECTOR.label == "10dB,0.25s,±8"
    custom = b.Detector(6.0, 0.1, 4)
    design = b.Design(b.Topology.TONAL, nlms.NLMS_FTDX10, detector=custom)
    assert design.name == "tonal[6dB,0.1s,±4]/512"
    assert b.Design(b.Topology.PARALLEL, d.STAGE_A, detector=custom).name == "parallel(0.5)/512"


def test_protect_mask_follows_the_detector() -> None:
    power = np.ones(64, dtype=np.float32)
    power[30] = 9.0
    band = np.ones(64, dtype=bool)
    assert not b.protect_mask(power, band).any()
    assert b.protect_mask(power, band, b.Detector(peak_db=8.0))[30]
    wide = power.copy()
    wide[40] = 100.0
    narrow = b.protect_mask(wide, band, b.Detector(peak_db=8.0, neighbours=4))
    assert narrow[30]
    broad = b.protect_mask(wide, band, b.Detector(peak_db=8.0, neighbours=16))
    assert not broad[30]


def test_tonal_history_and_whole_signal_helper() -> None:
    x = _x(0.6)
    lms = b.make_lms(nlms.NLMS_FTDX10).process(x, 12)
    tw = b.TonalWiener(w.DEFAULT, b.Detector(8.0, 0.1, 4), record=True)
    out = tw.process_signals(x, lms, 12)
    assert tw.history is not None
    assert len(tw.history) == len(x) // w.HOP
    design = b.Design(b.Topology.TONAL, nlms.NLMS_FTDX10, detector=b.Detector(8.0, 0.1, 4))
    assert np.array_equal(out, b.BothNr(design).process(x, 12, lms))
    assert b.TonalWiener().history is None
