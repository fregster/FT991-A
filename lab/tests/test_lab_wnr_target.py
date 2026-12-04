"""WS10 D10.9 (a): the Wiener kernel with the DSP's division meets the accuracy rule."""

from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import wiener as w
from ft991a_lab import wnr_c, wnr_report, wnr_target


def test_target_kernel_chooses_its_division_model() -> None:
    k = wnr_c.TargetKernel(1, seed=len(wnr_c.SEEDS) - 1, ulp=-2, pow2_exact=True)
    assert k.init_status == k.config_status == 0
    assert k.latency() == w.MODES[1].latency
    assert wnr_c.TargetKernel(0, seed=len(wnr_c.SEEDS)).config_status == -1


def test_target_build_differs_from_the_host_build() -> None:
    x = wnr_report.agreement_signals(1.0)["white noise, full scale"]
    host = wnr_c.CKernel(0).process(x, 15)
    target = wnr_c.TargetKernel(0, seed=1).process(x, 15)
    assert host.tobytes() != target.tobytes()  # not bit-identical: RCPSP and Newton steps
    assert float(np.max(np.abs(host - target))) < 1e-5


def test_variant_names() -> None:
    assert wnr_target.Variant(0).name == "exact"
    assert wnr_target.Variant(4, -2).name == "hash -2 ulp"
    assert wnr_target.Variant(6, pow2_exact=True).name == "min, 2^k exact"
    assert not any(v.pow2_exact for v in (*wnr_target.VARIANTS, *wnr_target.PROBES))
    assert {v.seed for v in wnr_target.VARIANTS} == set(range(len(wnr_c.SEEDS)))


@pytest.mark.parametrize("mode", wnr_report.MODES)
def test_every_division_model_agrees_with_the_model(mode: int) -> None:
    """The rule's first half: the D5.4 signals, levels 1, 8, 15, every gated variant."""
    cfg = wnr_target.Config(modes=(mode,), probes=(), agree_s=3.0)
    found = wnr_target.agreements(cfg)
    assert {v for v, _ in found} == set(wnr_target.VARIANTS)
    for (v, _), results in found.items():
        assert len(results) == len(wnr_report.agreement_signals(0.1)) * len(cfg.levels)
        assert all(a.passes for a in results), (v.name, max(a.rms_db for a in results))


# Not shortened: the metric deltas are the assertion, and they are measured after the 4 s
# settle, so shorter signals would change them. About 25 s of CPU per mode (11 target
# variants x 6 scenarios x 3 levels through the C kernel, one ctypes call per 48-sample
# block), 34-40 s seen at load 20. 300 s allows a CI runner or a busy machine about 12x
# the unloaded time.
@pytest.mark.timeout(300)
@pytest.mark.parametrize("mode", wnr_report.MODES)
def test_quality_metrics_do_not_move(mode: int) -> None:
    """The rule's second half: the D5.3 metrics stay within measurement noise."""
    cfg = wnr_target.Config(modes=(mode,), probes=(), quality_s=6.0)
    for (v, _), deltas in wnr_target.quality_deltas(cfg).items():
        assert wnr_target.quality_passes(deltas), (v.name, deltas)


def test_quality_gate_rejects_a_large_change() -> None:
    worse = dict.fromkeys(wnr_target.QUALITY_TOLERANCE, 0.0)
    assert wnr_target.quality_passes(worse)
    worse["kurtosis_ratio"] = 0.05
    assert not wnr_target.quality_passes(worse)


def test_compare_sees_a_scaled_output() -> None:
    y = np.linspace(-1.0, 1.0, 480, dtype=np.float32)
    assert wnr_target.compare(y, y, same_latency=True).passes
    off = wnr_target.compare(y * np.float32(1.001), y, same_latency=True)
    assert not off.passes
    assert off.peak_ratio == pytest.approx(1e-3, rel=1e-3)


def test_report_marks_probes_as_not_gated(tmp_path: Path) -> None:
    small = wnr_target.Config(
        modes=(1,),
        variants=(wnr_target.Variant(0),),
        probes=(wnr_target.Variant(4, 4),),
        levels=(8,),
        agree_s=1.0,
        quality_s=4.5,
    )
    out = tmp_path / "r.md"
    assert wnr_target.main(["--out", str(out)], base=small) == 0
    text = out.read_text(encoding="utf-8")
    assert "| exact | 256 |" in text
    assert "not gated)" in text
