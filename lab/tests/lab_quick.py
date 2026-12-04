"""Short signals for the lab's end-to-end report tests."""

import pytest

from ft991a_lab import dnf_eval, dnr_eval

#: Settle time and signal length for the end-to-end report tests. The reports measure
#: after ``dnr_eval.SETTLE_S`` (4 s), which forced signals of 4.5 s or more, and the
#: sample-by-sample models made each report test take up to two minutes on a loaded
#: machine (timeouts in pre-commit). These tests check the report's shape, not its
#: numbers, so 0.125 s of settling and 0.5 s signals are enough: about 6x faster.
QUICK_SETTLE_S = 0.125
QUICK_SIGNAL_S = 0.5


def settle(monkeypatch: pytest.MonkeyPatch) -> float:
    """Shorten the settle time (and the DNF tone hop, which must fall inside the signal);
    return the signal length to use."""
    monkeypatch.setattr(dnr_eval, "SETTLE_S", QUICK_SETTLE_S)
    monkeypatch.setattr(dnf_eval, "HOP_AT_S", QUICK_SIGNAL_S / 2)
    return QUICK_SIGNAL_S
