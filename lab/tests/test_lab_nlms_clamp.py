from dataclasses import fields

import numpy as np

from ft991a_lab import dnr_clamp, dnr_eval, nlms
from ft991a_lab import nlms_clamp as nc


def _noisy(duration_s: float = 0.5, dbfs: float = -30.0) -> np.ndarray:
    return dnr_eval.scenarios(duration_s)[0].mix(dbfs)[2]


def test_variant_names_and_tables() -> None:
    plain = nc.variant()
    assert plain.name == "nlms-refined C=none"
    assert nc.variant(1.0).name == "nlms-refined C=1"
    v = nc.variant(0.5, 4.0)
    assert v.name == "nlms-refined leak/4 C=0.5"
    for f in fields(nlms.NLMS_REFINED):
        if f.name != "name":
            assert getattr(v, f.name) == getattr(nlms.NLMS_REFINED, f.name)
    assert v.clamp == 0.5
    assert plain.tables().leak == nlms.NLMS_REFINED.tables().leak
    base = nlms.NLMS_REFINED.tables().leak
    assert v.tables().leak == tuple(dnr_clamp.weaker(a, 4.0) for a in base)
    assert v.tables().step == nlms.NLMS_REFINED.tables().step
    assert v.scale(12) == nlms.NLMS_REFINED.scale(12)


def test_no_clamp_and_unused_clamp_are_bit_identical() -> None:
    x = _noisy()
    ref = nlms.NlmsDnr(nlms.NLMS_REFINED).process(x, 10)
    for v in (nc.variant(), nc.variant(1.0)):
        m = nc.ClampNlmsDnr(v)
        assert np.array_equal(m.process(x, 10), ref)
        assert m.clamp_hits == 0
        assert 0.0 < m.peak < 1.0
    plain = nc.ClampNlmsDnr(nlms.NLMS_REFINED)
    assert plain.clamp is None
    assert np.array_equal(plain.process(x, 10), ref)


def test_clamp_bounds_every_weight() -> None:
    x = _noisy()
    m = nc.ClampNlmsDnr(nc.variant(0.05))
    out = m.process(x, 10)
    assert m.clamp_hits > 0
    assert m.peak > 0.05
    assert float(np.max(np.abs(m.weights))) <= np.float32(0.05)
    assert not np.array_equal(out, nlms.NlmsDnr(nlms.NLMS_REFINED).process(x, 10))


def test_weaker_leak_changes_output() -> None:
    x = _noisy()
    a = nc.ClampNlmsDnr(nc.variant(None, 4.0)).process(x, 10)
    assert not np.array_equal(a, nlms.NlmsDnr(nlms.NLMS_REFINED).process(x, 10))
