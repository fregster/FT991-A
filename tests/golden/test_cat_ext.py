"""Golden test for the vendor CAT command table (``patches/cat-ext/``, WS7 D7.3).

Built on stock MAIN V02.07 into a pinned image. The H8SX interpreter (``tests/h8sx_emu.py``)
runs both real dispatchers from the start of the code scan with a command in the work
buffer, on stock and on the patched image, and checks:

- every stock code (113, both ports) reaches the same handler with the same registers,
  stack and flags as stock;
- every other two-letter code reaches the stock ``?;`` routine, as in stock, while the
  table is empty;
- a filled slot runs its handler exactly as the stock dispatcher runs a stock handler:
  busy bit set, r3l = parameter length, port bit for port 2, one return address on the
  stack; after the handler returns, the bits are cleared and the dispatcher returns;
- a slot with a zero handler, and every code that is not in the table, answer ``?;``.
"""

import string
from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet
from h8sx_emu import Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "cat-ext" / "cat-ext.toml"
PIN = ("e74dec798e7ac9f6f6fe7b625a61eec15e167015e7c735a58f758aed822981dd", 716_968)

CODES, COUNT = 0x20626, 113
TABLES = {1: 0x20462, 2: 0x2551E}  # handler longwords, index order
SCAN = {1: 0x203A6, 2: 0x25466}  # `mov.l #0x20626,er1` before each scan
MISS = {1: 0x203FA, 2: 0x254CA}  # stock `?;`
LENGTH = {1: 0xFF9030, 2: 0xFF3063}
BUFFER = 0xFF8FF4
BUSY, PORT_BIT = 0xFF202E, 0xFF202D  # bit 6 busy; bit 1 port 2
VENDOR, SLOTS = 0x407C0, 8
CALLER, STACK = 0xABCDE0, 0xFFC000
RTS = 0x203F4  # any stock `rts`, used as a stand-in handler


@pytest.fixture(scope="module")
def stock(firmware_file: Loader) -> bytes:
    return MainFirmware.from_bytes(firmware_file("AH067_V0207.SFL", "V02.07")).image()


@pytest.fixture(scope="module")
def image(firmware_file: Loader) -> bytes:
    patch_set = PatchSet.from_bytes(SET.read_bytes(), source=SET.name)
    evidence.check(patch_set.evidence_links(), REPO_ROOT)
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    result = apply_patch_sets(raw, [patch_set])
    assert (known_files.sha256(result.image), len(result.image)) == PIN
    assert apply_patch_sets(raw, [patch_set]) == result  # reproducible
    return MainFirmware.from_bytes(result.image).image()


def codes(image: bytes) -> list[bytes]:
    return [image[CODES + 2 * i : CODES + 2 * i + 2] for i in range(COUNT)]


def handlers(image: bytes, port: int) -> list[int]:
    base = TABLES[port]
    return [int.from_bytes(image[base + 4 * i : base + 4 * i + 4], "big") for i in range(COUNT)]


def dispatch(image: bytes, port: int, code: bytes, stops: set[int], length: int = 3) -> Cpu:
    ram = {BUFFER: code[0], BUFFER + 1: code[1], LENGTH[port]: length, BUSY: 0x01}
    cpu = Cpu(image, SCAN[port], ram=ram, er=[0, 0, 0, 0, 0x4444, 0x5555, 0x6666, STACK])
    cpu.push(CALLER)
    cpu.run_until(stops, limit=5000)
    return cpu


def state(cpu: Cpu) -> tuple[object, ...]:
    return (cpu.pc, cpu.er[3] & 0xFF, cpu.er[4:], cpu.read8(BUSY), cpu.read8(PORT_BIT))


@pytest.mark.parametrize("port", [1, 2])
def test_stock_codes_unchanged(stock: bytes, image: bytes, port: int) -> None:
    targets = set(handlers(stock, port)) | {MISS[port]}
    assert handlers(image, port) == handlers(stock, port)
    for code in codes(stock):
        before = dispatch(stock, port, code, targets)
        after = dispatch(image, port, code, targets)
        assert state(after) == state(before), code
        assert after.er[7] == before.er[7] == STACK - 8, code


@pytest.mark.parametrize("port", [1, 2])
def test_unknown_codes_answer_as_stock(stock: bytes, image: bytes, port: int) -> None:
    known = set(codes(stock))
    letters = string.ascii_uppercase + string.digits
    unknown = [(a + b).encode() for a in letters for b in letters if (a + b).encode() not in known]
    targets = set(handlers(stock, port)) | {MISS[port]}
    for code in unknown:
        before = dispatch(stock, port, code, targets)
        after = dispatch(image, port, code, targets)
        assert after.pc == before.pc == MISS[port], code
        assert after.er[7] == before.er[7], code
        assert after.read8(BUSY) == before.read8(BUSY), code


def with_slots(image: bytes, slots: dict[int, tuple[bytes, int]]) -> bytes:
    data = bytearray(image)
    assert data[VENDOR : VENDOR + 8 * SLOTS] == b"\xff" * 8 * SLOTS  # erased: no slot filled
    for n, (code, target) in slots.items():
        data[VENDOR + 8 * n : VENDOR + 8 * n + 8] = code + b"\0\0" + target.to_bytes(4, "big")
    return bytes(data)


@pytest.mark.parametrize("port", [1, 2])
@pytest.mark.parametrize("slot", range(SLOTS))
def test_filled_slot_runs_like_a_stock_handler(image: bytes, port: int, slot: int) -> None:
    filled = with_slots(image, {slot: (b"YQ", RTS)})
    for length in (0, 1, 9):
        cpu = dispatch(filled, port, b"YQ", {RTS, MISS[port]}, length)
        assert cpu.pc == RTS
        assert cpu.er[3] & 0xFF == length
        assert cpu.read8(BUSY) == (0x40 if port == 1 else 0x41)  # 0x2044E clears bit 0 (port 1)
        assert cpu.read8(PORT_BIT) == (0x02 if port == 2 else 0)
        assert cpu.er[7] == STACK - 8  # the dispatcher's caller, then the handler's return
        cpu.step()  # the handler's rts
        cpu.run_until({CALLER})
        assert cpu.read8(BUSY) == (0 if port == 1 else 1)
        assert cpu.read8(PORT_BIT) == 0
        assert cpu.er[7] == STACK


@pytest.mark.parametrize("port", [1, 2])
def test_empty_or_other_slots_answer_question_mark(image: bytes, port: int) -> None:
    filled = with_slots(image, {0: (b"YQ", RTS), 3: (b"YZ", 0)})
    for code in (b"YZ", b"YR", b"QY", b"\0\0"):
        cpu = dispatch(filled, port, code, {RTS, MISS[port]})
        assert cpu.pc == MISS[port], code
        assert cpu.er[7] == STACK - 4, code
