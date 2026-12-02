import sys
from types import ModuleType

import pytest

from ft991a.cat import serial_port
from ft991a.cat.errors import CatError, DeniedCommandError


class FakeSerialError(Exception):
    pass


class FakeSerial:
    """Records configuration and traffic the way the adapter uses ``serial.Serial``."""

    instances: list["FakeSerial"] = []  # noqa: RUF012 (test registry)
    fail_open = False
    port: str
    baudrate: int
    rts: bool
    timeout: float | None

    def __init__(self) -> None:
        self.is_open = False
        self.config_after_open: list[str] = []
        self.written: list[bytes] = []
        self.flushes = 0
        self.replies = [b"FA014250000;"]
        self.read_timeouts: list[float | None] = []
        self.closed = False
        FakeSerial.instances.append(self)

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "is_open", False) and name not in {"timeout", "is_open", "closed"}:
            self.config_after_open.append(name)
        object.__setattr__(self, name, value)

    def open(self) -> None:
        if FakeSerial.fail_open:
            msg = "port busy"
            raise FakeSerialError(msg)
        self.is_open = True

    def write(self, data: bytes) -> int:
        self.written.append(data)
        return len(data)

    def flush(self) -> None:
        self.flushes += 1

    def read_until(self, expected: bytes) -> bytes:
        assert expected == b";"
        self.read_timeouts.append(self.timeout)
        return self.replies.pop(0) if self.replies else b""

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def fake_serial(monkeypatch: pytest.MonkeyPatch) -> type[FakeSerial]:
    module = ModuleType("serial")
    module.Serial = FakeSerial  # type: ignore[attr-defined]
    module.SerialException = FakeSerialError  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "serial", module)
    FakeSerial.instances = []
    FakeSerial.fail_open = False
    return FakeSerial


def test_connect_configures_the_port_before_opening(fake_serial: type[FakeSerial]) -> None:
    serial_port.connect("COM5")
    (port,) = fake_serial.instances
    assert port.is_open
    assert port.config_after_open == []
    settings = {
        name: getattr(port, name)
        for name in (
            "port",
            "baudrate",
            "bytesize",
            "parity",
            "stopbits",
            "xonxoff",
            "rtscts",
            "dsrdtr",
            "dtr",
            "rts",
            "timeout",
        )
    }
    assert settings == {
        "port": "COM5",
        "baudrate": 38400,
        "bytesize": 8,
        "parity": "N",
        "stopbits": 2,
        "xonxoff": False,
        "rtscts": False,
        "dsrdtr": False,
        "dtr": False,
        "rts": False,
        "timeout": 1.0,
    }


def test_connect_default_timeouts(fake_serial: type[FakeSerial]) -> None:
    client = serial_port.connect("COM5")
    assert (client.timeout_s, client.settle_s) == (1.0, 0.2)
    assert fake_serial.instances[0].timeout == 1.0


def test_connect_options(fake_serial: type[FakeSerial]) -> None:
    client = serial_port.connect(
        "/dev/ttyUSB0", baudrate=4800, rts=True, timeout_s=0.5, settle_s=0.1
    )
    (port,) = fake_serial.instances
    assert (port.baudrate, port.rts, port.timeout) == (4800, True, 0.5)
    assert (client.timeout_s, client.settle_s) == (0.5, 0.1)


def test_traffic_goes_through_the_guarded_client(fake_serial: type[FakeSerial]) -> None:
    client = serial_port.connect("COM5", timeout_s=0.3, settle_s=0.05)
    (port,) = fake_serial.instances
    assert client.read("FA;") == "FA014250000;"
    client.set("NB01;")
    with pytest.raises(DeniedCommandError):
        client.read("SP;")
    assert port.written == [b"FA;", b"NB01;"]
    assert port.flushes == 2
    assert port.read_timeouts == [0.3, 0.05]
    client.close()
    assert port.closed


def test_open_failure(fake_serial: type[FakeSerial]) -> None:
    fake_serial.fail_open = True
    with pytest.raises(CatError, match="cannot open COM9: port busy"):
        serial_port.connect("COM9")


def test_pyserial_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "serial", None)
    with pytest.raises(
        CatError, match=r"^pyserial is not installed; run `uv sync --extra cat` \(ADR 0005\)$"
    ):
        serial_port.connect("COM5")
