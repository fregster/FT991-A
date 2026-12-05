"""The guarded CAT transport: every frame passes the deny-list before it reaches a channel.

A :class:`Channel` moves bytes: the serial adapter (:mod:`ft991a.cat.serial_port`) or the
simulated radio (:mod:`ft991a.cat.sim`). :class:`CatClient` is the only thing in the
package that writes to a channel, and it calls :func:`ft991a.cat.denylist.check` first,
every time. There is no option to relax the check. Two narrow exceptions bypass it:

- the fixed ``TX1;`` of :meth:`CatClient.key`, which only the SWR scan calls (ADR 0014);
- ``YW`` frames through :meth:`CatClient.send_yw`, which only the bench conformance entry
  point :func:`ft991a.cat.yw_bench.run_yw_bench` calls (ADR 0015 §4).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final, Protocol, final

from ft991a.cat.denylist import check
from ft991a.cat.errors import (
    CatProtocolError,
    CatRejectedError,
    CatTimeoutError,
    MalformedFrameError,
)

if TYPE_CHECKING:
    from ft991a.cat.catalogue import Frame

REJECTED: Final = "?;"
#: The one transmit frame the client can send, and only through :meth:`CatClient.key`.
KEY_FRAME: Final = "TX1;"
#: Any single ``YW`` frame: the code, up to 26 digits (the start form is the longest), ``;``.
YW_FRAME: Final = re.compile(r"YW\d{0,26};")
#: The ``YW`` forms that are answered (status, prepare, page); the others are sets.
YW_READ: Final = re.compile(r"YW(1|3\d{3})?;")


class Channel(Protocol):
    """A byte link to a radio."""

    def write(self, data: bytes) -> None:
        """Send ``data``."""

    def read_frame(self, timeout_s: float) -> bytes:
        """Return bytes up to and including the next ``;``, or what arrived before the timeout."""

    def close(self) -> None:
        """Release the link."""


@final
class CatClient:
    """Reads and sets over a :class:`Channel`, refusing deny-listed and malformed frames.

    Args:
        channel: the link. The client owns it from now on; use the client, not the channel.
        timeout_s: how long to wait for the answer to a read.
        settle_s: how long to wait after a set for a ``?;`` rejection (a set has no answer).
    """

    def __init__(self, channel: Channel, *, timeout_s: float = 1.0, settle_s: float = 0.2) -> None:
        """Wrap ``channel``; see the class docstring for the arguments."""
        self.__channel = channel
        self.timeout_s = timeout_s
        self.settle_s = settle_s

    def read(self, text: str) -> str:
        """Send a read frame and return the radio's answer frame.

        Raises:
            RefusedFrameError: the frame is denied, malformed or not a read; nothing was sent.
            CatTimeoutError: no complete answer within ``timeout_s``.
            CatRejectedError: the radio answered ``?;``.
            CatProtocolError: the answer is not for this command.
        """
        frame = self.__send(text, read=True)
        answer = self.__receive(self.timeout_s)
        if answer == "":
            msg = f"{text!r}: no complete answer within {self.timeout_s} s"
            raise CatTimeoutError(msg)
        if answer == REJECTED:
            msg = f"{text!r}: the radio answered ?;"
            raise CatRejectedError(msg)
        if not answer.startswith(frame.code):
            msg = f"{text!r}: answer {answer!r} is for another command"
            raise CatProtocolError(msg)
        return answer

    def set(self, text: str) -> None:
        """Send a set frame. A set has no answer; a ``?;`` within ``settle_s`` is a rejection.

        Raises:
            RefusedFrameError: the frame is denied, malformed or not a set; nothing was sent.
            CatRejectedError: the radio answered ``?;``.
            CatProtocolError: the radio answered something else.
        """
        self.__send(text, read=False)
        self.__expect_silence(text)

    def key(self) -> None:
        """Key the transmitter with ``TX1;``, the one transmit frame the client sends.

        The deny-list still refuses ``TX1;`` through :meth:`set`. Only the tier A SWR scan
        (:mod:`ft991a.cat.swr_scan`) calls this, inside a guard that sends ``TX0;`` on every
        exit path (ADR 0014); a test checks that nothing else in the package does.

        Raises:
            CatRejectedError: the radio answered ``?;``.
            CatProtocolError: the radio answered something else.
        """
        self.__channel.write(KEY_FRAME.encode("ascii"))
        self.__expect_silence(KEY_FRAME)

    def send_yw(self, text: str) -> str:
        """Send one ``YW`` frame and return the raw answer: a frame, ``?;``, or ``""`` for none.

        The deny-list refuses ``YW`` through :meth:`read` and :meth:`set`. Only the bench
        conformance entry point (:func:`ft991a.cat.yw_bench.run_yw_bench`) calls this, and only
        under a dummy-load bench procedure (ADR 0015 §4); a test checks that nothing else in the
        package does. A read form waits ``timeout_s`` for its answer, a set ``settle_s``.

        Raises:
            MalformedFrameError: ``text`` is not one ``YW`` frame; nothing was sent.
            CatProtocolError: the answer is not ASCII.
        """
        if YW_FRAME.fullmatch(text) is None:
            msg = f"{text!r} is not one YW frame"
            raise MalformedFrameError(msg)
        self.__channel.write(text.encode("ascii"))
        read = YW_READ.fullmatch(text) is not None
        return self.__receive(self.timeout_s if read else self.settle_s)

    def close(self) -> None:
        """Close the channel."""
        self.__channel.close()

    def __send(self, text: str, *, read: bool) -> Frame:
        frame = check(text)
        if frame.is_read is not read:
            msg = f"{text!r} is a {'read' if frame.is_read else 'set'}; use the other method"
            raise MalformedFrameError(msg)
        self.__channel.write(text.encode("ascii"))
        return frame

    def __expect_silence(self, text: str) -> None:
        reply = self.__receive(self.settle_s)
        if reply == REJECTED:
            msg = f"{text!r}: the radio answered ?;"
            raise CatRejectedError(msg)
        if reply != "":
            msg = f"{text!r}: unexpected answer {reply!r} to a set"
            raise CatProtocolError(msg)

    def __receive(self, timeout_s: float) -> str:
        raw = self.__channel.read_frame(timeout_s)
        if not raw.endswith(b";"):
            return ""
        try:
            return raw.decode("ascii")
        except UnicodeDecodeError as exc:
            msg = f"answer {raw!r} is not ASCII"
            raise CatProtocolError(msg) from exc
