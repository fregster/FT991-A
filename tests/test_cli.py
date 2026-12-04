import hashlib
import json
import runpy
import sys
from pathlib import Path

import pytest

from builders import make_dat, make_sfl, make_tft, patch_set_toml
from ft991a import __version__, cli, known_files, sfl2
from ft991a.dsp_fw import L2_END, L2_START
from ft991a.main_fw import IMAGE_SIZE, MainFirmware


@pytest.fixture
def sfl_path(tmp_path: Path) -> Path:
    path = tmp_path / "main.sfl"
    path.write_bytes(make_sfl([(0x10, b"\x01\x02\x03")]))
    return path


@pytest.fixture
def dat_path(tmp_path: Path) -> Path:
    path = tmp_path / "dsp.dat"
    path.write_bytes(make_dat(L2_START + 4, [(L2_START + 4, b"\xaa\xbb")]))
    return path


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_identify_unknown_and_known(
    sfl_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["identify", str(sfl_path)]) == 1
    pinned = known_files.KNOWN_FILES[0]
    digest = hashlib.sha256(sfl_path.read_bytes()).hexdigest()
    monkeypatch.setattr(known_files, "_BY_HASH", {digest: pinned})
    assert cli.main(["identify", str(sfl_path)]) == 0
    out = capsys.readouterr().out
    assert "unknown" in out
    assert f": yaesu FT-991A main {pinned.name} {pinned.version} - " in out


def test_verify_main_and_dsp(
    sfl_path: Path, dat_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["verify", str(sfl_path), str(dat_path)]) == 0
    out = capsys.readouterr().out
    assert "MAIN ok" in out
    assert "DSP ok" in out
    assert out.count("roundtrip True") == 2
    assert f"0x{L2_START + 4:08X}..0x{L2_START + 6:08X}" in out


def test_verify_reports_roundtrip_failure(sfl_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(MainFirmware, "to_bytes", lambda _self: b"different")
    assert cli.main(["verify", str(sfl_path)]) == 1


def test_verify_a_newer_sfl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    header = b"".join(b"*".ljust(62) + b"\r\n" for _ in range(8))
    path = tmp_path / "FTX-1_MAIN.SFL"
    raw = sfl2.encode(sfl2.Sfl2File(header, "MC", b"S0\r\n"), sfl2.SALTS[1])
    path.write_bytes(raw)
    assert cli.main(["verify", str(path)]) == 0
    value = sfl2.parse_id_line(raw)[2]
    assert capsys.readouterr().out == (
        f"{path}: FTX-1 MC ok (newer .SFL), CRC {value:08X}, 4 payload bytes, roundtrip True\n"
    )
    monkeypatch.setattr(sfl2, "encode", lambda _file, _salt: b"")
    assert cli.main(["verify", str(path)]) == 1
    path.write_bytes(raw[:-1] + b"\x00")
    assert cli.main(["verify", str(path)]) == 2
    assert "no known salt gives the stored CRC" in capsys.readouterr().err


def test_verify_a_tft_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = make_tft([])
    path = tmp_path / "TFT.bin"
    path.write_bytes(raw)
    assert cli.main(["verify", str(path)]) == 0
    assert capsys.readouterr().out == (
        f"{path}: TFT ok, {len(raw)} bytes, PC 0x0C000800 SP 0xFFF80400 (stock vectors), no "
        "checksum to verify (the image has none), not a pinned file (a built image: check it "
        "with `ft991a preflight` and its manifest)\n"
    )
    pinned = next(k for k in known_files.KNOWN_FILES if k.kind is known_files.Kind.DISPLAY)
    monkeypatch.setattr(known_files, "_BY_HASH", {known_files.sha256(raw): pinned})
    assert cli.main(["verify", str(path)]) == 0
    assert capsys.readouterr().out.endswith(f", pinned {pinned.name} {pinned.version}\n")
    path.write_bytes(raw[:4] + b"\x00" * 4 + raw[8:])  # SP changed
    assert cli.main(["verify", str(path)]) == 1
    assert "(NOT the stock vectors)" in capsys.readouterr().out
    path.write_bytes(raw[:6])
    assert cli.main(["verify", str(path)]) == 2
    assert "a TFT image is a multiple of 4 bytes" in capsys.readouterr().err


def test_extract_main_and_dsp(sfl_path: Path, dat_path: Path, tmp_path: Path) -> None:
    main_out, dsp_out = tmp_path / "main.img", tmp_path / "dsp.img"
    assert cli.main(["extract", str(sfl_path), str(main_out)]) == 0
    assert cli.main(["extract", str(dat_path), str(dsp_out)]) == 0
    main_img, dsp_img = main_out.read_bytes(), dsp_out.read_bytes()
    assert len(main_img) == IMAGE_SIZE
    assert main_img[0x10:0x13] == b"\x01\x02\x03"
    assert len(dsp_img) == L2_END - L2_START
    assert dsp_img[4:6] == b"\xaa\xbb"


def test_errors_exit_with_status_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    corrupt = tmp_path / "bad.dat"
    corrupt.write_bytes(b"\x00" * 32)
    assert cli.main(["verify", str(corrupt)]) == 2
    assert cli.main(["verify", str(tmp_path / "missing.sfl")]) == 2
    assert capsys.readouterr().err.count("error:") == 2


VERIFIED_NOTE = "# Notes\n\n## Verified section\n\n[verified]\n\n## Guess [inferred]\n"


@pytest.fixture
def build_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """A pinned synthetic DSP base and a patch set whose evidence resolves under tmp_path."""
    base = tmp_path / "AH067.dat"
    base.write_bytes(make_dat(L2_START, [(L2_START, bytes(range(16)))]))
    digest = known_files.sha256(base.read_bytes())
    known = known_files.KnownFile(
        digest,
        known_files.Kind.DSP,
        known_files.Origin.YAESU,
        "OUT.dat",
        "V1",
        "test",
        provenance_verified=True,
    )
    monkeypatch.setattr(known_files, "_BY_HASH", {digest: known})
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "N.md").write_text(VERIFIED_NOTE, encoding="utf-8")
    patch_set = tmp_path / "set.toml"
    patch_set.write_bytes(
        patch_set_toml(base=digest, regions=[(L2_START, 16)], entries=[(L2_START + 1, "01", "ff")])
    )
    return base, patch_set


def test_build_writes_image_and_manifest(
    build_inputs: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base, patch_set = build_inputs
    out = tmp_path / "out" / "nested"
    args = ["build", str(base), str(patch_set), "-o", str(out), "--root", str(tmp_path)]
    assert cli.main(args) == 0
    image = (out / "OUT.dat").read_bytes()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["output"]["sha256"] == known_files.sha256(image)
    assert image[0x0C + 8 + 1] == 0xFF
    printed = capsys.readouterr().out
    assert f"wrote {out / 'OUT.dat'} sha256 {known_files.sha256(image)}" in printed
    assert "never commit built images" in printed
    assert cli.main(args) == 0
    assert (out / "OUT.dat").read_bytes() == image


def test_build_defaults_to_build_dir_and_cwd_root(
    build_inputs: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    base, patch_set = build_inputs
    monkeypatch.chdir(tmp_path)
    assert cli.main(["build", str(base), str(patch_set)]) == 0
    assert (tmp_path / "build" / "manifest.json").is_file()
    assert f"wrote {Path('build') / 'manifest.json'} (local" in capsys.readouterr().out


def test_build_errors_name_the_patch_set_file(
    build_inputs: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base, patch_set = build_inputs
    patch_set.write_bytes(patch_set.read_bytes().replace(b"format = 1", b"format = 9"))
    assert cli.main(["build", str(base), str(patch_set), "--root", str(tmp_path)]) == 2
    assert f"error: {patch_set}: format must be 1" in capsys.readouterr().err


def test_a_command_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 2
    assert "required: command" in capsys.readouterr().err


def test_help_texts(capsys: pytest.CaptureFixture[str]) -> None:
    parser = cli.build_parser()
    assert parser.prog == "ft991a"
    assert parser.description == cli.__doc__
    top = " ".join(parser.format_help().split())
    assert top.startswith("usage: ft991a ")
    assert (
        " identify identify files by pinned SHA-256"
        " verify validate structure and checksums, and check byte-exact re-encoding"
        " extract write the flat memory image (MAIN: 512 KiB flash; DSP: 256 KiB L2)"
        " build apply patch sets to a pinned stock file; write the image and manifest.json"
        " symbols check a symbol table's hashes against its stock image"
        " preflight check a built image before it is flashed; print a Markdown report for the"
        " bench log"
        " images list the TFT image table: index, type, size and the data's SHA-256"
        " layout print the address and sha256 each [[image]] and [[generated]] record needs"
        " (first fit in freed space)"
        " release check, bundle or build released products (docs/release/README.md)"
        " options:"
    ) in top
    with pytest.raises(SystemExit):
        cli.main(["build", "--help"])
    sub = " ".join(capsys.readouterr().out.split())
    assert sub.startswith(
        "usage: ft991a build [-h] [-o OUT] [--root ROOT] base patch_set [patch_set ...]"
    )
    assert " base the stock file the patch sets name " in sub
    assert " --out OUT output directory (default: build) " in sub  # 3.12 also prints "-o OUT"
    assert sub.endswith(
        " repository root that evidence links and fonts resolve against (default: .)"
    )


def test_build_refuses_unresolved_evidence(
    build_inputs: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base, patch_set = build_inputs
    patch_set.write_bytes(patch_set.read_bytes().replace(b"#verified-section", b"#guess-inferred"))
    out = tmp_path / "out"
    assert (
        cli.main(["build", str(base), str(patch_set), "-o", str(out), "--root", str(tmp_path)]) == 2
    )
    assert "not tagged verified" in capsys.readouterr().err
    assert not out.exists()


def test_build_refusal_exits_2(
    build_inputs: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base, patch_set = build_inputs
    patch_set.write_bytes(patch_set.read_bytes().replace(b'expected = "01"', b'expected = "02"'))
    out = tmp_path / "out"
    assert (
        cli.main(["build", str(base), str(patch_set), "-o", str(out), "--root", str(tmp_path)]) == 2
    )
    assert "not the expected 02" in capsys.readouterr().err
    assert not out.exists()


def test_preflight_passes_fails_and_errors(
    build_inputs: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base, patch_set = build_inputs
    out = tmp_path / "out"
    assert (
        cli.main(["build", str(base), str(patch_set), "-o", str(out), "--root", str(tmp_path)]) == 0
    )
    capsys.readouterr()
    image, manifest = out / "OUT.dat", out / "manifest.json"
    args = ["preflight", str(image), "--stock", str(base), "--manifest", str(manifest)]
    assert cli.main([*args, str(patch_set)]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("## ft991a preflight: PASS\n")
    assert f"| image | `OUT.dat` `{known_files.sha256(image.read_bytes())}` |" in printed
    assert f"| stock | `AH067.dat` `{known_files.sha256(base.read_bytes())}` |" in printed
    assert str(tmp_path) not in printed
    assert printed.endswith("1 of 1 bytes changed\n")

    manifest.write_text("{}", encoding="utf-8")
    assert cli.main([*args, str(patch_set)]) == 1
    assert capsys.readouterr().out.startswith("## ft991a preflight: FAIL\n")

    assert cli.main([*args, str(tmp_path / "missing.toml")]) == 2
    assert "missing.toml" in capsys.readouterr().err


def test_preflight_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(["preflight", "--help"])
    sub = " ".join(capsys.readouterr().out.split())
    assert sub.startswith(
        "usage: ft991a preflight [-h] --stock STOCK --manifest MANIFEST [--root ROOT] image"
    )
    assert "Exit status: 0 every check passed (warnings allowed), 1 a check failed, 2 the" in sub
    assert " image the built image to be flashed " in sub
    assert " --stock STOCK the stock file the patch sets name " in sub
    assert " --manifest MANIFEST the manifest.json written with the image " in sub
    assert sub.endswith(
        " --root ROOT repository root that evidence links and fonts resolve against (default: .)"
    )


def test_python_dash_m_runs_the_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["python -m ft991a", "--version"])
    with pytest.raises(SystemExit) as stopped:
        runpy.run_module("ft991a", run_name="__main__", alter_sys=True)
    assert stopped.value.code == 0
    assert capsys.readouterr().out == f"ft991a {__version__}\n"
    monkeypatch.setattr(sys, "argv", ["python -m ft991a", "verify", "/nonexistent/x.bin"])
    with pytest.raises(SystemExit) as stopped:
        runpy.run_module("ft991a", run_name="__main__", alter_sys=True)
    assert stopped.value.code == 2  # the CLI's own error status reaches the process
