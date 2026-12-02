"""The serial adapter: a :class:`ft991a.cat.transport.Channel` over pyserial (ADR 0005).

pyserial is the optional ``cat`` extra (``uv sync --extra cat``) and is imported only when
a port is opened. :func:`connect` returns a :class:`~ft991a.cat.transport.CatClient`, never
the raw port, so every frame goes through the deny-list.

The port is opened with **RTS and DTR low** (unless ``rts=True``), no hardware or software
flow control, 8 data bits, no parity and 2 stop bits. Raising RTS or DTR on the
*Standard* COM port can key the transmitter if a PTT menu selects it; use the *Enhanced*
port (``docs/bench/README.md``).
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Protocol

from ft991a.cat.errors import CatError
from ft991a.cat.transport import CatClient

if TYPE_CHECKING:
    from types import ModuleType


class _Port(Protocol):
    """The part of ``serial.Serial`` the adapter uses."""

    timeout: float | None

    def write(self, data: bytes, /) -> int | None: ...
    def flush(self) -> None: ...
    def read_until(self, expected: bytes, /) -> bytes: ...
    def close(self) -> None: ...


class _SerialChannel:
    def __init__(self, port: _Port) -> None:
        self._port = port

    def write(self, data: bytes) -> None:
        self._port.write(data)
        self._port.flush()

    def read_frame(self, timeout_s: float) -> bytes:
        self._port.timeout = timeout_s
        return bytes(self._port.read_until(b";"))

    def close(self) -> None:
        self._port.close()


def _pyserial() -> ModuleType:
    try:
        return importlib.import_module("serial")
    except ModuleNotFoundError as exc:
        msg = "pyserial is not installed; run `uv sync --extra cat` (ADR 0005)"
        raise CatError(msg) from exc


def connect(
    port: str,
    *,
    baudrate: int = 38400,
    rts: bool = False,
    timeout_s: float = 1.0,
    settle_s: float = 0.2,
) -> CatClient:
    """Open ``port`` (``COM5``, ``/dev/ttyUSB0`` …) and return a guarded client."""
    serial = _pyserial()
    raw = serial.Serial()  # configured before opening, so RTS/DTR never go high on open
    raw.port = port
    raw.baudrate = baudrate
    raw.bytesize = 8
    raw.parity = "N"
    raw.stopbits = 2
    raw.xonxoff = False
    raw.rtscts = False
    raw.dsrdtr = False
    raw.dtr = False
    raw.rts = rts
    raw.timeout = timeout_s
    try:
        raw.open()
    except serial.SerialException as exc:
        msg = f"cannot open {port}: {exc}"
        raise CatError(msg) from exc
    return CatClient(_SerialChannel(raw), timeout_s=timeout_s, settle_s=settle_s)
