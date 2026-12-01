import hashlib
from pathlib import Path

import pytest

from builders import make_dat, make_sfl, seal_dat
from ft991a import guard, known_files
from ft991a.dsp_fw import L2_START


def _write(tmp_path: Path, name: str, data: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_ordinary_source_file_passes(tmp_path: Path) -> None:
    path = _write(tmp_path, "module.py", b"print('mentions [CHECK SUM] and [CPU]')\n")
    assert guard.reasons(path) == []


@pytest.mark.parametrize(
    ("name", "data", "reason"),
    [
        ("image.BIN", b"x", "forbidden file type"),
        ("big.txt", b"x" * (guard.MAX_BYTES + 1), "larger than"),
        ("tool.txt", b"MZ\x90\x00", "looks like a Windows executable"),
        ("fw.txt", make_sfl([(0, b"\x00")]), ".SFL firmware"),
        ("dsp.txt", make_dat(L2_START, [(L2_START, b"\x00" * 8)]), "DSP .dat"),
    ],
)
def test_firmware_like_files_are_refused(
    tmp_path: Path, name: str, data: bytes, reason: str
) -> None:
    assert any(reason in r for r in guard.reasons(_write(tmp_path, name, data)))


def test_pinned_hash_is_refused_whatever_the_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pinned = next(iter(known_files.KNOWN_FILES))
    monkeypatch.setattr(known_files, "_BY_HASH", {hashlib.sha256(b"fw").hexdigest(): pinned})
    assert "matches a pinned firmware/tool SHA-256" in guard.reasons(
        _write(tmp_path, "notes.md", b"fw")
    )


def test_main_exit_status_and_message(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = _write(tmp_path, "ok.md", b"# fine\n")
    bad = _write(tmp_path, "x.exe", b"MZ")
    assert guard.main([str(good), str(tmp_path / "deleted.txt")]) == 0
    assert guard.main([str(good), str(bad)]) == 1
    err = capsys.readouterr().err
    assert "x.exe: forbidden file type '.exe'" in err
    assert "Refusing to commit" in err


def test_main_reads_sys_argv_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = _write(tmp_path, "x.exe", b"MZ")
    monkeypatch.setattr("sys.argv", ["ft991a-guard", str(bad)])
    assert guard.main() == 1


def test_missing_paths_are_skipped_not_fatal(tmp_path: Path) -> None:
    bad = _write(tmp_path, "x.exe", b"MZ")
    assert guard.main([str(tmp_path / "deleted.txt"), str(bad)]) == 1


def test_size_limit_is_inclusive(tmp_path: Path) -> None:
    assert guard.reasons(_write(tmp_path, "ok.txt", b"x" * guard.MAX_BYTES)) == []


def test_smallest_dsp_container_is_detected(tmp_path: Path) -> None:
    raw = seal_dat(b"\x01" * 8)  # 16 bytes, non-zero right after the header
    assert "looks like a DSP .dat container" in guard.reasons(_write(tmp_path, "a.txt", raw))


def test_size_match_without_checksum_match_is_not_a_container(tmp_path: Path) -> None:
    raw = bytearray(seal_dat(b"\x01" * 8))
    raw[4] ^= 0xFF
    assert guard.reasons(_write(tmp_path, "a.txt", bytes(raw))) == []


def test_lockfile_is_exempt_from_size_but_not_content_checks(tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_bytes(b"version = 1\n" * (guard.MAX_BYTES // 8))
    assert guard.reasons(lock) == []
    lock.write_bytes(b"MZ" + b"\x00" * guard.MAX_BYTES)
    assert guard.reasons(lock) == ["looks like a Windows executable"]
