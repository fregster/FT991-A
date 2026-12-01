"""Shared fixtures: synthetic firmware builders and locators for the real stock files.

Unit tests use only synthetic data so they run anywhere (including public CI). Tests
marked ``firmware`` use real stock files found under ``$FT991A_FIRMWARE_DIR`` (default:
the repository root) and are skipped when those files are absent.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from ft991a import known_files

if TYPE_CHECKING:
    from collections.abc import Callable

REPO_ROOT = Path(__file__).resolve().parent.parent


def _find_by_hash(sha: str) -> bytes | None:
    root = Path(os.environ.get("FT991A_FIRMWARE_DIR", REPO_ROOT))
    for pattern in ("*.SFL", "*.sfl", "*.dat"):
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
            pytest.skip(f"{name} {version} not found under FT991A_FIRMWARE_DIR")
        return raw

    return load
