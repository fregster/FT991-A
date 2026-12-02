"""Shared fixtures and test configuration.

Unit tests use only synthetic data so they run anywhere (including public CI). Tests
marked ``firmware`` use real stock files found under ``$FT991A_FIRMWARE_DIR`` (default:
the repository root). They skip when those files are absent, unless
``FT991A_REQUIRE_FIRMWARE=1``, in which case a missing file is a failure (used by the
CI golden job, so a broken checkout can never pass as "skipped").

``HYPOTHESIS_PROFILE=ci`` runs more, derandomised examples.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from hypothesis import settings

from ft991a import known_files

if TYPE_CHECKING:
    from collections.abc import Callable

REPO_ROOT = Path(__file__).resolve().parent.parent

settings.register_profile("dev", max_examples=100)
settings.register_profile("ci", max_examples=1000, derandomize=True, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))


def _find_by_hash(sha: str) -> bytes | None:
    root = Path(os.environ.get("FT991A_FIRMWARE_DIR", REPO_ROOT))
    for pattern in ("*.SFL", "*.sfl", "*.dat", "*.bin"):
        for path in root.rglob(pattern):
            raw = path.read_bytes()
            if known_files.sha256(raw) == sha:
                return raw
    return None


@pytest.fixture(scope="session")
def firmware_file() -> Callable[[str, str], bytes]:
    """Return a loader that yields the bytes of a pinned file, or skips the test."""

    def load(name: str, version: str) -> bytes:
        known = next(k for k in known_files.KNOWN_FILES if k.name == name and k.version == version)
        raw = _find_by_hash(known.sha256)
        if raw is None:
            reason = f"{name} {version} not found under FT991A_FIRMWARE_DIR"
            # CI's private firmware repository holds official files only: third-party
            # files are never stored there, so their tests skip even when files are required.
            if (
                os.environ.get("FT991A_REQUIRE_FIRMWARE") == "1"
                and known.origin is not known_files.Origin.THIRD_PARTY
            ):
                pytest.fail(reason)
            pytest.skip(reason)
        return raw

    return load
