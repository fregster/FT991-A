"""Every patch set is in its chip's final product, or excluded here with a reason.

The final products (``main-final``, ``dsp-final``, ``tft-final``) carry every merged feature.
A patch set that is left out must say why, so a new set cannot be forgotten silently.
"""

from enum import Enum
from pathlib import Path

import pytest

from ft991a import release

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "release").is_dir())
PRODUCTS = release.load_products((ROOT / "release" / "products.toml").read_text("utf-8"))
FINALS = ("main-final", "dsp-final", "tft-final")


class Why(Enum):
    """Why a patch set is not in a final product."""

    BENCH = "bench only: an overlay, canary or diagnostic image, never released"
    SUPERSEDED = "superseded: a later set in the final product does the same job"
    ALTERNATIVE = "an alternative to a set in the final product (built instead of it)"
    PENDING = "waiting for its own bench session; it joins the final product once that passes"


#: Patch sets left out of the final products, each with its reason.
EXCLUDED: dict[str, tuple[Why, str]] = {
    "patches/dnr-v2a/dnr-v2a.toml": (
        Why.SUPERSEDED,
        (
            "release 1's DNR (dsp-bundle); dnr-v2b-nlms takes the same call site and keeps "
            "v2a's stage-A path, with dnr-v2a-params for the table rows"
        ),
    ),
    "patches/dnr-v2b/dnr-v2b-noborrow.toml": (
        Why.SUPERSEDED,
        "dnr-v2b-nlms is the same no-borrow layout plus the NLMS DNR (same call site)",
    ),
    "patches/dnr-v2b/dnr-v2b.toml": (
        Why.ALTERNATIVE,
        "the borrow layout of dnr-v2b; the final uses the no-borrow layout of dnr-v2b-nlms",
    ),
    "patches/dnr-v2b/dnr-v2b-canary.toml": (Why.BENCH, "dnr-v2b bench session 2 canary"),
    "patches/main-loop-ext/main-loop-ext.toml": (
        Why.PENDING,
        "only swr-protect fills a slot so far; joins main-final with it (bench session SP)",
    ),
    "patches/swr-protect/swr-protect.toml": (
        Why.PENDING,
        "ADR 0013: into main-final once docs/bench/swr-protect.md passes (session SP)",
    ),
    "patches/fm-dnr/fm-dnr.toml": (
        Why.PENDING,
        "DNR in the FM modes; the stock-radio check and patched-image session come first",
    ),
    "patches/dsp-noop-hook/dsp-noop-hook.toml": (
        Why.BENCH,
        "diagnostic for the DNR call site; adds nothing for users",
    ),
    "patches/perf-lms/perf-lms-dnroff.toml": (
        Why.ALTERNATIVE,
        (
            "near-identical class, built instead of perf-lms; with NLMS, AUTO on CW and "
            "data no longer uses lms(), so the DNR-off saving is not needed (WS2 endorses "
            "perf-lms)"
        ),
    ),
    "patches/perf-tft-paint/perf-tft-paint.toml": (
        Why.SUPERSEDED,
        (
            "scope-layout-s2 sends both stock painter entries to WS8's own painter, so "
            "in tft-final these loops are never reached; it speeds up images without S2 "
            "(tft-bundle class). Coordinator question: ship it in such a bundle?"
        ),
    ),
    "patches/scope-frame/bench-defaults.toml": (Why.BENCH, "bench overlay for scope-frame"),
    "patches/scope-layout/bench-trace.toml": (
        Why.BENCH,
        "bench overlay, built instead of scope-layout",
    ),
    "patches/tft-waterfall/bench-averaged.toml": (Why.BENCH, "bench overlay for tft-waterfall"),
    "patches/tft-waterfall/bench-window.toml": (Why.BENCH, "bench overlay for tft-waterfall"),
}


def _patch_sets() -> set[str]:
    return {p.relative_to(ROOT).as_posix() for p in (ROOT / "patches").glob("*/*.toml")}


def _in_finals() -> set[str]:
    return {s for p in PRODUCTS if p.name in FINALS for s in p.patch_sets}


def test_every_patch_set_is_final_or_excluded() -> None:
    assert _patch_sets() - _in_finals() - EXCLUDED.keys() == set()


def test_no_excluded_set_is_in_a_final_product() -> None:
    assert _in_finals() & EXCLUDED.keys() == set()


def test_every_exclusion_names_an_existing_patch_set() -> None:
    assert EXCLUDED.keys() <= _patch_sets()


@pytest.mark.parametrize("path", sorted(EXCLUDED))
def test_every_exclusion_gives_a_reason(path: str) -> None:
    assert EXCLUDED[path][1].strip()


def test_finals_are_products() -> None:
    assert set(FINALS) <= {p.name for p in PRODUCTS}
