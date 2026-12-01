import hashlib
from pathlib import Path

import pytest

from builders import make_dat, make_sfl
from ft991a import __version__, cli, known_files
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
    assert pinned.version in out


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
