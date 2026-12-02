"""The host model of the TFT waterfall patch (``tools/display/waterfall.py``).

It checks that the palettes in ``patches/tft-waterfall/tft-waterfall.toml`` are exactly our
ramps from ``ramps.json``, and shows the mapping the hand-written SH-2A code implements: the
window on 10-bit samples (D8.4), the clamp, and the averaged and peak-hold trace. The D8.4
gates are here: the full-range output is D8.3's, and narrow windows use more colours.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from ft991a.patchset import PatchSet

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools").is_dir())
SET_DIR = REPO_ROOT / "patches" / "tft-waterfall"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ft991a_waterfall", REPO_ROOT / "tools" / "display" / "waterfall.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


wf = _load()
RAMPS = wf.load_ramps(SET_DIR / "ramps.json")


def test_ramps_cover_every_menu_value() -> None:
    assert tuple(RAMPS) == wf.MENU_ORDER
    for points in RAMPS.values():
        assert points[0][0] == 0.0
        assert points[-1][0] == 1.0
        assert [p for p, _ in points] == sorted(p for p, _ in points)


def test_palettes_start_black_and_get_lighter() -> None:
    for name, points in RAMPS.items():
        words = wf.palette(points)
        assert len(words) == wf.STEPS
        assert words[0] == 0x0000, name  # the weakest signal is black
        assert len(set(words)) >= 48, name  # RGB565 keeps most of the 64 steps distinct
    grey = wf.palette(RAMPS["gray"])
    assert grey[-1] == 0xFFFF
    assert grey == sorted(grey)


def test_rgb565_rounding() -> None:
    assert wf.rgb565((255, 255, 255)) == 0xFFFF
    assert wf.rgb565((255, 0, 0)) == 0xF800
    assert wf.rgb565((0, 255, 0)) == 0x07E0
    assert wf.rgb565((0, 0, 255)) == 0x001F
    assert wf.rgb565((4.2, 0, 0)) == 0x0000
    assert wf.rgb565((8.3, 4.1, 8.3)) == 0x0821  # rounds each channel to its 5/6/5 bits


def test_the_patch_set_holds_exactly_our_palettes_at_the_menu_slots() -> None:
    patch_set = PatchSet.from_bytes((SET_DIR / "tft-waterfall.toml").read_bytes())
    by_address = {e.address: e for e in patch_set.entries}
    for slot, name in enumerate(wf.MENU_ORDER):
        entry = by_address[wf.PALETTE_BASE + 0x80 * slot]
        words = wf.palette(RAMPS[name])
        assert entry.replacement == b"".join(w.to_bytes(2, "big") for w in words)
        assert entry.holds(bytes(0x80))  # stock zero fill, given by its SHA-256
    literals = by_address[0x0C015FD8].replacement
    slots = [
        (int.from_bytes(literals[i : i + 4], "big") - wf.PALETTE_BASE) // 0x80
        for i in range(0, 32, 4)
    ]
    assert slots == [1, 2, 3, 4, 5, 6, 7, 0]  # menu values 1-7, then 0 / default
    text = (SET_DIR / "tft-waterfall.toml").read_text(encoding="utf-8")
    assert wf.palette_entries(RAMPS) in text


def test_full_range_window_is_v_over_4() -> None:
    assert [wf.colour_index(w) for w in range(1024)] == [w >> 4 for w in range(1024)]
    assert [wf.colour_index_d83(v) for v in range(256)] == [v >> 2 for v in range(256)]


def test_full_range_output_is_d83_for_every_reference_level() -> None:
    """D8.4 golden gate: with k = 0 the 10-bit window draws exactly what D8.3 drew."""
    for ref in range(256):
        assert [wf.colour_index(w, ref) for w in range(1024)] == [
            wf.colour_index_d83(w >> 2, ref) for w in range(1024)
        ], ref


def test_a_window_spreads_ref_to_ref_plus_range_over_64_colours() -> None:
    ref, k = wf.window(32, 128)
    assert (ref, k) == (32, 16)
    indices = [wf.colour_index(4 * v, ref, k) for v in range(256)]
    assert indices[:33] == [0] * 33  # at and below the reference level: black
    assert indices[159] == 63
    assert indices[160:] == [63] * 96  # above the window: the strongest colour
    assert indices == sorted(indices)
    assert len(set(indices)) == 64
    assert wf.window(0, 256) == (0, 0)
    assert wf.window(0, 16) == (0, 240)  # the narrowest window: one colour per 10-bit level


def test_ten_bit_samples_fill_narrow_windows() -> None:
    """D8.4 gain: below 64 counts, 8-bit samples band; 10-bit samples use all 64 colours."""
    used = {span: wf.colours_used(*wf.window(32, span), bits=10) for span in (128, 64, 32, 16)}
    assert used == {128: 64, 64: 64, 32: 64, 16: 64}
    used = {span: wf.colours_used(*wf.window(32, span), bits=8) for span in (128, 64, 32, 16)}
    assert used == {128: 64, 64: 64, 32: 33, 16: 17}
    ref, k = wf.window(32, 16)
    band = [wf.colour_index(4 * 40 + f, ref, k) for f in range(4)]
    assert band == [32, 33, 34, 35]  # one 8-bit count is four colours, not one band


@pytest.mark.parametrize(("ref", "span"), [(-1, 128), (256, 128), (0, 15), (0, 257)])
def test_window_refuses_values_outside_the_settings_bytes(ref: int, span: int) -> None:
    with pytest.raises(ValueError, match=r"need 0 <= ref <= 255 and 16 <= span <= 256$"):
        wf.window(ref, span)


def test_averaged_trace_converges_and_smooths() -> None:
    acc, drawn = 0, []
    for _ in range(20):
        acc, value = wf.trace_step(wf.AVERAGED, acc, 200)
        drawn.append(value)
    assert drawn[0] == 50  # a quarter of the step on the first sweep
    assert drawn == sorted(drawn)
    assert drawn[-1] >= 199
    acc, value = wf.trace_step(wf.AVERAGED, 200 << 8, 0)
    assert value == 150


def test_peak_hold_trace_holds_then_decays_4_counts_per_sweep() -> None:
    acc, value = wf.trace_step(wf.PEAK_HOLD, 0, 180)
    assert value == 180
    for sweep in range(1, 5):
        acc, value = wf.trace_step(wf.PEAK_HOLD, acc, 20)
        assert value == 180 - 4 * sweep
    acc, value = wf.trace_step(wf.PEAK_HOLD, acc, 250)
    assert (acc, value) == (250 << 8, 250)
    assert wf.trace_step(wf.PEAK_HOLD, 0, 0) == (0, 0)  # never below zero


@pytest.mark.parametrize("mode", [0, 3, 255])
def test_mode_0_and_unknown_modes_draw_the_raw_sample(mode: int) -> None:
    assert wf.trace_step(mode, 0x1234, 77) == (0x1234, 77)
    assert wf.RAW == 0


def test_sweep_start_takes_ref_k_and_mode_from_frame_0x21() -> None:
    record = bytes(16) + bytes([32, 16, wf.PEAK_HOLD])  # frame bytes 0x62, 0x63, 0x64
    assert wf.refresh(bytes(4), record) == bytes([32, 16, wf.PEAK_HOLD, 0])
    assert wf.refresh(bytes([32, 16, 2, 0]), bytes(19)) == bytes(4)  # stock MAIN: stock look
    locked = bytes([32, 16, wf.AVERAGED, 1])
    assert wf.refresh(locked, record) == locked  # a bench overlay keeps its build-time values


def test_command_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert wf.main(["palettes", str(SET_DIR / "ramps.json")]) == 0
    assert capsys.readouterr().out == wf.palette_entries(RAMPS) + "\n"
    assert wf.main(["window", "--ref", "32", "--range", "128"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "settings bytes: ref = 32, k = 16"
    assert out[1] == "colours used: 64 from 10-bit samples, 64 from 8-bit samples"
    assert out[-1].startswith("v 248..255: 63 63")
