from pathlib import Path

from ft991a_lab import wnr_report as r

TINY = r.Config(
    modes=(0, 2),
    agree_levels=(15,),
    agree_s=1.0,
    quality_levels=(5,),
    quality_s=4.5,
    workers=1,
)


def test_agreement_gate() -> None:
    good = r.Agreement(peak_ratio=1e-7, rms_db=-130.0, same_latency=True)
    assert good.passes
    assert not r.Agreement(peak_ratio=1e-3, rms_db=-130.0, same_latency=True).passes
    assert not r.Agreement(peak_ratio=1e-7, rms_db=-60.0, same_latency=True).passes
    assert not r.Agreement(peak_ratio=1e-7, rms_db=-130.0, same_latency=False).passes


def test_main_writes_report(tmp_path: Path) -> None:
    out = tmp_path / "r.md"
    assert r.main(["--out", str(out), "--workers", "1"], base=TINY) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D5.4 C Wiener NR kernel")
    assert "| 256 | 256 | 5 | 240 (20.0 ms)" in text
    assert "## Memory (all modes in one build)" in text
    assert "| 512 -> 256 |" in text
    assert "| pass |" in text
    assert "## Frame 256 against 512 (quality)" in text
