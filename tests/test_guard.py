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


@pytest.mark.parametrize(
    ("name", "data", "reason"),
    [
        ("meter.ips", b"x", "forbidden file type '.ips'"),
        ("meter.BPS", b"x", "forbidden file type '.BPS'"),
        ("meter.ups", b"x", "forbidden file type '.ups'"),
        (
            "p.txt",
            b"PATCH\x00\x00\x10\x00\x01\xffEOF",
            "looks like an IPS, BPS or UPS binary patch",
        ),
        ("p.txt", b"BPS1rest", "looks like an IPS, BPS or UPS binary patch"),
        ("p.txt", b"UPS1rest", "looks like an IPS, BPS or UPS binary patch"),
        (
            "set.toml",
            b'data = "' + b"ab" * guard.HEX_RUN_BYTES + b'"\n',
            "holds 512 or more bytes written as hex (commit image hashes, not bytes)",
        ),
        ("set.toml", b"x = '" + b"F8 1f " * guard.HEX_RUN_BYTES + b"'", "written as hex"),
        ("set.toml", b"x = '" + b"F8\t1f\t" * guard.HEX_RUN_BYTES + b"'", "written as hex"),
        (  # bytes with no asm source beside them
            "set.toml",
            b'data = { arch = "sh", bytes = "' + b"ab" * guard.HEX_RUN_BYTES + b'" }\n',
            "written as hex",
        ),
        (  # the asm on another line does not cover them
            "set.toml",
            b'asm = "nop"\ndata = { bytes = "' + b"ab" * guard.HEX_RUN_BYTES + b'" }\n',
            "written as hex",
        ),
        (  # hex elsewhere on an assembly record's line is still checked
            "set.toml",
            b'data = { asm = "nop", bytes = "00", x = "' + b"ab" * guard.HEX_RUN_BYTES + b'" }\n',
            "written as hex",
        ),
    ],
)
def test_image_bytes_and_binary_patches_are_refused(
    tmp_path: Path, name: str, data: bytes, reason: str
) -> None:
    assert any(reason in r for r in guard.reasons(_write(tmp_path, name, data)))


@pytest.mark.parametrize(
    "data",
    [
        b'sha256 = "' + b"ab" * 32 + b'"\n',
        b'data = "' + b"ab" * (guard.HEX_RUN_BYTES - 1) + b'"\n',
        b"x = '" + b"ab  " * guard.HEX_RUN_BYTES + b"'",
        b"x = '" + b"a" * (2 * guard.HEX_RUN_BYTES - 1) + b"'",
        b"# PATCH notes start with a word, not the magic\n",
    ],
)
def test_hashes_and_short_hex_pass(tmp_path: Path, data: bytes) -> None:
    assert guard.reasons(_write(tmp_path, "set.toml", data)) == []


def _assembly(size: int) -> bytes:
    return (
        b'# a section\ndata = { arch = "h8300-sx", asm = "nop\\n", bytes = "'
        + b"ab" * size
        + b'", assembler = "GNU as" }\n'
    )


def test_assembled_bytes_are_exempt_only_in_patch_sets_and_only_up_to_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    def check(name: str, data: bytes) -> list[str]:
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return guard.reasons(path)

    assert check("patches/f/set.toml", _assembly(guard.HEX_RUN_BYTES)) == []
    assert check("patches/f/set.toml", _assembly(guard.ASM_BYTES_MAX)) == []
    assert check("patches/set.toml", _assembly(guard.ASM_BYTES_MAX)) == []
    assert check("patches/f/set.toml", _assembly(guard.ASM_BYTES_MAX + 1)) == [
        (
            f"line 2: an assembly record of {guard.ASM_BYTES_MAX + 1} bytes, more than the "
            f"{guard.ASM_BYTES_MAX} the hex rule exempts"
        ),
        "holds 512 or more bytes written as hex (commit image hashes, not bytes)",
    ]
    hex_rule = ["holds 512 or more bytes written as hex (commit image hashes, not bytes)"]
    for elsewhere in ("set.toml", "analysis/patches/set.toml", "patches/f/set.txt"):
        assert check(elsewhere, _assembly(guard.HEX_RUN_BYTES)) == hex_rule, elsewhere
    assert guard.reasons(tmp_path / "patches" / "f" / "set.toml") == hex_rule  # absolute
    # two records: the small one is exempt, the large one is refused on its own line
    two = _assembly(guard.HEX_RUN_BYTES) + _assembly(guard.ASM_BYTES_MAX + 1)
    assert check("patches/f/two.toml", two)[0].startswith("line 4: an assembly record of 4097")
    lead = b"\n" + _assembly(guard.ASM_BYTES_MAX + 1)  # a newline at offset 0 counts too
    assert check("patches/f/lead.toml", lead)[0].startswith("line 3: an assembly record")


def _section(size: int) -> bytes:
    return b'data = "' + b"ab" * size + b'"\n'


def test_section_data_is_exempt_only_in_patch_sets_and_only_up_to_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "patches" / "x").mkdir(parents=True)
    (tmp_path / "analysis" / "patches").mkdir(parents=True)
    cap = guard.SECTION_BYTES_MAX
    fits = Path("patches/x/set.toml")
    fits.write_bytes(_section(cap) + b'reason = "code"\n' + _section(1))
    assert guard.reasons(fits) == []
    over = Path("patches/x/big.toml")
    over.write_bytes(b"# head\n\n" + _section(cap + 1))
    assert guard.reasons(over) == [
        f"line 3: section data of {cap + 1} bytes, more than the {cap} the hex rule exempts",
        "holds 512 or more bytes written as hex (commit image hashes, not bytes)",
    ]
    indented = Path("patches/x/indented.toml")
    indented.write_bytes(b"  " + _section(guard.HEX_RUN_BYTES))
    assert guard.reasons(indented) != []
    for name in ("analysis/patches/set.toml", "patches/x/set.txt"):
        Path(name).write_bytes(_section(guard.HEX_RUN_BYTES))
        assert guard.reasons(Path(name)) != [], name
    assert guard.reasons(tmp_path / fits) != []


def test_the_committed_patch_sets_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    root = Path(__file__).resolve().parents[1]
    if not (root / "patches").is_dir():  # mutmut's copy of the tree has src/ and tests/ only
        pytest.skip("no patches/ directory")
    monkeypatch.chdir(root)
    sets = sorted(Path("patches").glob("**/*.toml"))
    assert sets
    assert {str(p): guard.reasons(p) for p in sets} == {str(p): [] for p in sets}


def test_expected_hex_is_capped_in_patch_sets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "patches" / "x").mkdir(parents=True)
    cap = guard.EXPECTED_HEX_MAX
    fits = Path("patches/x/set.toml")
    fits.write_bytes(f'expected = "{"00" * cap}"\nexpected = {{ u16_be = [0] }}\n'.encode())
    assert guard.reasons(fits) == []
    over = Path("patches/x/over.toml")
    spaced = " ".join(["ab"] * (cap + 1))
    over.write_bytes(
        f'# head\nexpected = "{"00" * (cap + 1)}"\n'
        f'expected = {{ arch = "sh2a", asm = "nop", bytes = "{spaced}" }}\n'
        f'expected_sha256 = "{"0" * 64}"\n'.encode()
    )
    message = (
        f"expected spells out {cap + 1} stock bytes as hex, more than {cap}: give "
        "expected_sha256 (their SHA-256) instead"
    )
    assert guard.reasons(over) == [f"line 2: {message}", f"line 3: {message}"]
    elsewhere = Path("notes.toml")
    elsewhere.write_bytes(over.read_bytes())
    assert guard.reasons(elsewhere) == []
