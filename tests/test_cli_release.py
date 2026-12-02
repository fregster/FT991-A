import json
import zipfile
from pathlib import Path

import pytest

from builders import make_dat, patch_set_toml
from ft991a import __version__, cli, known_files, release
from ft991a.build import apply_patch_sets
from ft991a.dsp_fw import L2_START
from ft991a.known_files import Kind, KnownFile, Origin
from ft991a.patchset import PatchSet

BASE = make_dat(L2_START, [(L2_START, bytes(range(64)))])
BASE_SHA = known_files.sha256(BASE)
SET = patch_set_toml(
    base=BASE_SHA,
    name="demo",
    regions=[(L2_START, 64)],
    entries=[(L2_START + 4, "04050607", "deadbeef")],
)


@pytest.fixture
def output(monkeypatch: pytest.MonkeyPatch) -> str:
    known = KnownFile(
        BASE_SHA, Kind.DSP, Origin.YAESU, "AH067_TEST.dat", "V9", "x", provenance_verified=True
    )
    monkeypatch.setattr(known_files, "_BY_HASH", {BASE_SHA: known})
    return known_files.sha256(apply_patch_sets(BASE, [PatchSet.from_bytes(SET)]).image)


def make_root(root: Path, output: str, *, passed: bool = True) -> Path:
    files = {
        "patches/demo/demo.toml": SET.decode(),
        "patches/demo/README.md": "# Demo\n",
        "notes/N.md": "# Verified section\n\nverified\n",
        "docs/bench/demo-proc.md": "# Bench procedure: demo\n",
        "docs/bench/logs/demo-proc-2026-12-24.md": f"Result: {'PASS' if passed else 'FAIL'}\n",
        "SAFETY.md": "# Safety\n",
        "docs/release/README.md": "# Using a release\n",
        "release/products.toml": f"""format = 1
[[product]]
name = "demo"
version = "1.0.0"
description = "Demo."
target = "dsp"
patch_sets = ["patches/demo/demo.toml"]
output_sha256 = "{output}"
bench = ["demo-proc"]
""",
    }
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    return root


def options(root: Path) -> list[str]:
    return ["--products", str(root / "release/products.toml"), "--root", str(root)]


def test_check_ready(tmp_path: Path, output: str, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_root(tmp_path, output)
    assert cli.main(["release", "check", *options(root)]) == 0
    assert capsys.readouterr().out == "demo 1.0.0 (dsp): ready\n"


def test_check_blocked(tmp_path: Path, output: str, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_root(tmp_path, output, passed=False)
    assert cli.main(["release", "check", "demo", *options(root)]) == 1
    assert capsys.readouterr().out == (
        "product demo: no bench log of demo-proc with Result: PASS\ndemo 1.0.0 (dsp): blocked\n"
    )


def test_check_unknown_product(
    tmp_path: Path, output: str, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_root(tmp_path, output)
    assert cli.main(["release", "check", "ghost", *options(root)]) == 2
    assert "no such products: ['ghost']" in capsys.readouterr().err


def test_bundle_refuses_a_blocked_release(
    tmp_path: Path, output: str, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_root(tmp_path, output, passed=False)
    out = tmp_path / "dist"
    assert cli.main(["release", "bundle", *options(root), "-o", str(out)]) == 1
    assert "not releasable; nothing written" in capsys.readouterr().err
    assert not out.exists()


def test_bundle_refuses_unverified_evidence(
    tmp_path: Path, output: str, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_root(tmp_path, output)
    (root / "notes/N.md").unlink()
    out = tmp_path / "dist"
    assert cli.main(["release", "bundle", *options(root), "-o", str(out)]) == 2
    assert "notes/N.md" in capsys.readouterr().err
    assert not out.exists()


def test_bundle_then_build(tmp_path: Path, output: str, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_root(tmp_path, output)
    dist = tmp_path / "dist"
    args = ["release", "bundle", *options(root), "--version", "2.0.0", "-o", str(dist)]
    assert cli.main(args) == 0
    zipped = dist / "ft991a-patches-2.0.0.zip"
    assert f"wrote {zipped} sha256 {known_files.sha256(zipped.read_bytes())}" in (
        capsys.readouterr().out
    )
    with zipfile.ZipFile(zipped) as archive:
        assert archive.namelist() == [
            "SAFETY.md",
            "docs/release/README.md",
            "patches/demo/README.md",
            "patches/demo/demo.toml",
            release.MANIFEST_NAME,
        ]
        manifest = json.loads(archive.read(release.MANIFEST_NAME))
    assert manifest["version"] == "2.0.0"
    assert manifest["products"][0]["output_sha256"] == output

    stock = tmp_path / "stock.dat"
    stock.write_bytes(BASE)
    out = tmp_path / "out"
    assert (
        cli.main(["release", "build", str(zipped), "demo", "--stock", str(stock), "-o", str(out)])
        == 0
    )
    printed = capsys.readouterr().out
    assert f"wrote {out / 'AH067_TEST.dat'} sha256 {output}\n" in printed
    assert "demo: the SHA-256 matches the release." in printed
    assert known_files.sha256((out / "AH067_TEST.dat").read_bytes()) == output
    assert json.loads((out / "manifest.json").read_text())["output"]["sha256"] == output

    stock.write_bytes(b"not stock")
    assert cli.main(["release", "build", str(zipped), "demo", "--stock", str(stock)]) == 2
    assert "product demo needs" in capsys.readouterr().err


def test_bundle_defaults(tmp_path: Path, output: str, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_root(tmp_path, output)
    monkeypatch.chdir(root)
    assert cli.main(["release", "bundle"]) == 0
    assert (root / "dist" / f"ft991a-patches-{__version__}.zip").is_file()
    assert cli.main(["release", "check"]) == 0


def test_bundle_skips_a_missing_readme(tmp_path: Path, output: str) -> None:
    root = make_root(tmp_path, output)
    (root / "patches/demo/README.md").unlink()
    assert cli.main(["release", "bundle", *options(root), "-o", str(tmp_path / "d")]) == 0
    (zipped,) = (tmp_path / "d").glob("*.zip")
    with zipfile.ZipFile(zipped) as archive:
        assert "patches/demo/README.md" not in archive.namelist()


def test_release_build_default_out(
    tmp_path: Path, output: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_root(tmp_path, output)
    assert cli.main(["release", "bundle", *options(root), "-o", str(tmp_path / "d")]) == 0
    (zipped,) = (tmp_path / "d").glob("*.zip")
    stock = tmp_path / "stock.dat"
    stock.write_bytes(BASE)
    monkeypatch.chdir(tmp_path)
    assert cli.main(["release", "build", str(zipped), "demo", "--stock", str(stock)]) == 0
    assert (tmp_path / "build" / "AH067_TEST.dat").is_file()


def test_release_needs_a_step() -> None:
    with pytest.raises(SystemExit):
        cli.main(["release"])


def test_bundle_ready_only(tmp_path: Path, output: str, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_root(tmp_path, output, passed=False)
    out = tmp_path / "dist"
    args = ["release", "bundle", *options(root), "--ready", "--version", "0.1.0", "-o", str(out)]
    assert cli.main(args) == 0
    assert "bundling the ready products: none\n" in capsys.readouterr().out
    with zipfile.ZipFile(out / "ft991a-patches-0.1.0.zip") as archive:
        assert archive.namelist() == ["SAFETY.md", "docs/release/README.md", release.MANIFEST_NAME]
        assert json.loads(archive.read(release.MANIFEST_NAME))["products"] == []
    make_root(tmp_path, output)
    assert cli.main(args) == 0
    assert "bundling the ready products: demo\n" in capsys.readouterr().out
    with zipfile.ZipFile(out / "ft991a-patches-0.1.0.zip") as archive:
        assert "patches/demo/demo.toml" in archive.namelist()
