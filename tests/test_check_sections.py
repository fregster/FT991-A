"""The section checker (``tools/toolchain/check_sections.py``): hex sections must be rebuilt."""

import hashlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from builders import patch_set_toml

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools").is_dir())
SCRIPT = REPO_ROOT / "tools" / "toolchain" / "check_sections.py"
CODE = bytes(range(1, 101))  # 100 non-zero bytes: more than a short table
AT = 0x1000


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ft991a_check_sections", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(module)
    return module


sections = _load()


def _pin(sources: Path, name: str, data: bytes, address: int = AT) -> None:
    (sources / name).mkdir(parents=True)
    digest = hashlib.sha256(data).hexdigest()
    line = f"{digest}  {name}.bin  {len(data)} bytes at 0x{address:x}  gcc 16.2.0 binutils 2.43.1"
    (sources / name / f"{name}.sha256").write_text(line + "\n", encoding="utf-8")


def _built(build: Path, name: str, data: bytes) -> None:
    (build / name).mkdir(parents=True)
    (build / name / f"{name}.bin").write_bytes(data)


def _image(*, built: bytes | None = CODE, address: int = AT) -> object:
    digest = hashlib.sha256(CODE).hexdigest()
    return sections.Image("kernel", digest, len(CODE), address, built)


def test_images_reads_pins_and_built_bytes(tmp_path: Path) -> None:
    sources, build = tmp_path / "src", tmp_path / "build"
    _pin(sources, "kernel", CODE, 0x1181EC00)
    _pin(sources, "other", b"\x01")
    _built(build, "kernel", CODE)
    (sources / "kernel" / "notes.sha256").write_text("ignored: not <image>.sha256\n")
    (sources / "loose.sha256").parent.mkdir(exist_ok=True)
    kernel, other = sections.images(sources, build)
    assert kernel == sections.Image(
        "kernel", hashlib.sha256(CODE).hexdigest(), 100, 0x1181EC00, CODE
    )
    assert (other.name, other.size, other.built) == ("other", 1, None)


@pytest.mark.parametrize(
    "line",
    [
        "not a pin",
        f"{'0' * 64}  wrong.bin  4 bytes at 0x10  gcc 16.2.0 binutils 2.43.1",
        f"{'0' * 64}  kernel.bin  4 bytes at 0x10",
    ],
)
def test_a_malformed_pin_is_an_error(tmp_path: Path, line: str) -> None:
    (tmp_path / "kernel").mkdir()
    (tmp_path / "kernel" / "kernel.sha256").write_text(line, encoding="utf-8")
    with pytest.raises(ValueError, match=r"kernel\.sha256: not a build\.sh pin line$"):
        sections.images(tmp_path, tmp_path / "build")


def test_rebuilt_bytes_are_accepted() -> None:
    ok, why = sections.verdict(AT, CODE, [_image()])
    assert ok
    assert why == f"rebuilt from dsp/target/kernel (sha256 {hashlib.sha256(CODE).hexdigest()})"


@pytest.mark.parametrize(
    ("image", "why"),
    [
        (_image(built=None), "matches the kernel pin, but kernel was not built"),
        (_image(built=CODE[:-1] + b"\x00"), "matches the kernel pin, but the rebuilt bytes differ"),
    ],
)
def test_a_pin_match_needs_the_same_bytes_rebuilt(image: object, why: str) -> None:
    assert sections.verdict(AT, CODE, [image]) == (False, why)


def test_unrebuilt_code_is_refused() -> None:
    digest = hashlib.sha256(CODE).hexdigest()
    refused = (False, f"100 bytes (sha256 {digest}) that no dsp/target image rebuilds to")
    assert sections.verdict(AT, CODE, []) == refused
    assert sections.verdict(AT + 4, CODE, [_image()]) == refused  # same bytes, other address
    other = sections.Image("kernel", digest, len(CODE) + 1, AT, CODE)
    assert sections.verdict(AT, CODE, [other]) == refused


def test_zero_fill_and_short_tables_need_no_source() -> None:
    assert sections.verdict(AT, bytes(4096), []) == (True, "zero fill")
    table = b"\x01" * sections.SHORT_TABLE
    assert sections.verdict(AT, table, []) == (
        True,
        f"short table, reviewed in the diff: {table.hex()}",
    )
    assert not sections.verdict(AT, table + b"\x01", [])[0]


def _set(tmp_path: Path, *section: tuple[int, str, int | None]) -> Path:
    path = tmp_path / "set.toml"
    path.write_bytes(patch_set_toml(regions=[(AT, 0x1000)], entries=[], sections=section))
    return path


def test_main_checks_every_hex_section(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sources, build = tmp_path / "src", tmp_path / "build"
    _pin(sources, "kernel", CODE)
    _built(build, "kernel", CODE)
    path = _set(tmp_path, (AT, CODE.hex(), None), (AT + 0x200, "00" * 8, None))
    options = ["--sources", str(sources), "--build", str(build)]
    assert sections.main([str(path), *options]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith(f"{path}: section 0x1000: ok: rebuilt from dsp/target/kernel")
    assert out[1] == f"{path}: section 0x1200: ok: zero fill"

    path = _set(tmp_path, (AT, (b"\x02" + CODE[1:]).hex(), None))
    assert sections.main([str(path), *options]) == 1
    captured = capsys.readouterr()
    assert ": section 0x1000: REFUSED: 100 bytes" in captured.out
    assert captured.err == "1 section(s) refused\n"


def test_asm_sections_are_left_to_the_assembler_check(tmp_path: Path) -> None:
    value = '{ arch = "tic6x", asm = "nop", bytes = "' + "00" * 32 + '", assembler = "'
    value += 'GNU assembler (GNU Binutils) 2.43.1" }'
    path = _set(tmp_path, (AT, "PH", None))
    path.write_bytes(path.read_bytes().replace(b'"PH"', value.encode()))
    assert sections.check([path], []) == 0


def test_the_committed_pins_parse() -> None:
    found = sections.images(REPO_ROOT / "dsp" / "target", REPO_ROOT / "no-such-build")
    assert {"noop_hook", "dnr_v2b", "dnr_v2b_noborrow", "dnr_v2b_canary"} <= {i.name for i in found}
