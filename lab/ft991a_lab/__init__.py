"""WS5 DSP algorithm lab: host reference models, test signals, metrics and reports.

This package is a development tool. It is not part of the published ``ft991a`` package
and may use numpy (see ``docs/adr/0004-dsp-lab-outside-src.md``). Models here are the
specification that the C99 kernels in ``dsp/kernels/`` are tested against.
"""

from __future__ import annotations

from typing import Final

SAMPLE_RATE_HZ: Final = 12_000
"""FT-991A audio-chain processing rate (``analysis/dsp/NOTES.md`` §9: inferred, strong)."""

BLOCK_SIZE: Final = 48
"""Samples per audio-chain block, 4 ms at 12 kHz (``analysis/dsp/NOTES.md`` §8.1: verified)."""
