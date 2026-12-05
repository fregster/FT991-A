import numpy as np
import pytest

from ft991a_lab import BLOCK_SIZE, dnr_eval, nlms, signals
from ft991a_lab import dnr_lms as d
from ft991a_lab import nlms_release as nr


def _f32(x: np.ndarray) -> np.ndarray:
    return np.asarray(x, dtype=np.float32)


def test_variant_checks_and_constants() -> None:
    with pytest.raises(ValueError, match="needs smoothing_s"):
        nr.ReleaseVariant("x", d.STOCK, -30.0, release_s=0.05)
    with pytest.raises(ValueError, match="needs smoothing_s"):
        nr.ReleaseVariant("x", d.STOCK, -30.0, ceiling=4)
    with pytest.raises(ValueError, match="power of two"):
        nr.refined("x", ceiling=3)
    with pytest.raises(ValueError, match="references"):
        nr.ReleaseVariant("x", d.STOCK, -30.0, references=(1.0,))
    plain = nr.refined("plain")
    assert plain.release() == plain.smoothing() == nlms.NLMS_REFINED.smoothing()
    fast = nr.refined("fast", release_s=0.05)
    ar, br = fast.release()
    assert ar == np.float32(np.exp(-1.0 / 600.0))
    assert br == np.float32(1.0 - ar)
    r = nlms.NLMS_REFINED
    for v in (plain, fast, nr.refined("u", ceiling=8)):
        assert (v.references, v.smoothing_s, v.cap, v.floor) == (
            r.references,
            r.smoothing_s,
            r.cap,
            r.floor,
        )
        assert v.base is r.base
        assert v.worst_step() == r.worst_step()


def test_no_mechanism_is_bit_identical_to_nlms_refined() -> None:
    x = dnr_eval.at_dbfs(signals.white_noise(0.4, seed=3), -30.0)
    want = nlms.NlmsDnr(nlms.NLMS_REFINED).process(x, 8)
    assert np.array_equal(nr.ReleaseDnr(nr.refined("plain")).process(x, 8), want)
    raw = nr.ReleaseVariant("raw", d.FTDX10_TABLES_UNSCALED, -34.0)
    assert np.array_equal(
        nr.ReleaseDnr(raw).process(x, 8), nlms.NlmsDnr(nlms.NLMS_FTDX10).process(x, 8)
    )


def _reference(m: nr.ReleaseDnr, v: nr.ReleaseVariant) -> tuple[np.ndarray, np.float32]:
    """The documented operation order, written out independently."""
    a, b = v.smoothing()
    ar, br = v.release()
    cinv = np.float32(1.0 / v.cap)
    ps = m.power
    out = []
    for n in range(BLOCK_SIZE):
        p = nlms.energy(m.line[n : n + d.TAPS])
        if v.release_s is not None and p < ps:
            t1, t2 = np.float32(ar * ps), np.float32(br * p)
        else:
            t1, t2 = np.float32(a * ps), np.float32(b * p)
        ps = np.float32(t1 + t2)
        if v.ceiling:
            u = np.float32(p * np.float32(v.ceiling))
            ps = min(ps, u)
        q = np.float32(p * cinv)
        pe = max(ps, q)
        out.append(np.float32(np.float32(1.0) / np.float32(pe + v.floor)))
    return _f32(np.array(out)), ps


@pytest.mark.parametrize(
    "variant",
    [nr.refined("fr", release_s=0.025), nr.refined("u", ceiling=4), nr.refined("plain")],
)
def test_energy_pass_follows_the_documented_order(variant: nr.ReleaseVariant) -> None:
    rng = np.random.default_rng(7)
    # A loud first half and a quiet second half, so ps both rises and falls (and the
    # ceiling engages) inside one block.
    line = rng.standard_normal(d.TAPS + BLOCK_SIZE)
    line[: d.TAPS // 2] *= 30.0
    for start in (np.float32(0.0), np.float32(400.0)):
        m = nr.ReleaseDnr(variant)
        m.line[:] = _f32(line)
        m.power = start
        want, ps = _reference(m, variant)
        got = m.reciprocals()
        assert np.array_equal(got, want)
        assert m.power == ps


def test_release_mechanisms_pull_ps_down_after_a_burst() -> None:
    quiet = dnr_eval.at_dbfs(signals.white_noise(0.4, seed=4), -30.0)
    x = quiet.copy()
    x[: len(x) // 2] *= 30.0
    ps = {}
    for v in (nr.refined("plain"), nr.refined("fr", release_s=0.025), nr.refined("u", ceiling=4)):
        m = nr.ReleaseDnr(v)
        m.process(x, 8)
        ps[v.name] = float(m.power)
    p_now = float(nlms.energy(m.line[BLOCK_SIZE - 1 : BLOCK_SIZE - 1 + d.TAPS]))
    assert ps["u"] <= 4.0 * p_now * 1.01
    assert ps["fr"] < ps["plain"] / 10.0
    assert ps["u"] < ps["plain"] / 10.0


def test_chosen_variant() -> None:
    v = nr.NLMS_REFINED_CEIL
    assert v.name == "nlms-refined-ceil"
    assert (v.ceiling, v.release_s) == (8, None)
    assert nr.ReleaseDnr(v).ceiling == np.float32(8.0)
