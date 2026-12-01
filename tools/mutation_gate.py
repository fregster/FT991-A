"""Fail unless the mutation score (non-surviving mutants / all mutants) meets the threshold.

Run after ``mutmut run``. Killed, timed-out and suspicious (slow) mutants count as
detected; survivors and mutants with no covering test count against the score. Any
mutant left "not checked" (for example because test collection failed in ``mutants/``)
fails the gate outright: an unrun mutation suite must never pass as 100 %. The
threshold lives in ``pyproject.toml`` (``[tool.ft991a.mutation] min_score``): raise it as
tests improve, and never lower it without a reviewed reason.
"""

from __future__ import annotations

import argparse
import collections
import subprocess
import sys
import tomllib
from pathlib import Path

UNDETECTED = frozenset({"survived", "no tests"})
NOT_CHECKED = "not checked"
PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


def configured_min_score() -> float:
    """The ratcheted threshold from ``pyproject.toml``."""
    with PYPROJECT.open("rb") as handle:
        return float(tomllib.load(handle)["tool"]["ft991a"]["mutation"]["min_score"])


def main() -> int:
    """Read ``mutmut results`` and compare the score with the configured minimum."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--min-score", type=float, default=None, help="override the pyproject.toml threshold"
    )
    args = parser.parse_args()
    min_score = configured_min_score() if args.min_score is None else args.min_score

    output = subprocess.run(
        ["mutmut", "results", "--all", "true"],  # noqa: S607 - resolved from the uv venv
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    statuses = collections.Counter(
        line.rsplit(": ", 1)[1].strip() for line in output.splitlines() if ": " in line
    )
    total = sum(statuses.values())
    if total == 0:
        print("no mutants found: did `mutmut run` succeed?", file=sys.stderr)
        return 1
    if statuses[NOT_CHECKED]:
        print(
            f"{statuses[NOT_CHECKED]} of {total} mutants were not checked: did the test suite "
            "fail to collect in mutants/? Run `mutmut run` without redirecting its output.",
            file=sys.stderr,
        )
        return 1
    undetected = sum(statuses[s] for s in UNDETECTED)
    score = 100 * (total - undetected) / total
    print(f"mutation score {score:.2f}% ({total - undetected}/{total}) {dict(statuses)}")
    if score < min_score:
        print(f"below the required {min_score:.2f}%", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
