import re

import pytest

from ft991a.cat.errors import (
    CatProtocolError,
    CatRejectedError,
    CatTimeoutError,
    DeniedCommandError,
    MalformedFrameError,
)
from ft991a.cat.sim import SimulatedRadio, TxSimulatedRadio
from ft991a.cat.transport import KEY_FRAME, REJECTED, CatClient


class Scripted:
    """A channel that replays fixed replies and records every call."""

    def __init__(self, *replies: bytes) -> None:
        self.replies = list(replies)
        self.writes: list[bytes] = []
        self.timeouts: list[float] = []
        self.closed = False

    def write(self, data: bytes) -> None:
        self.writes.append(data)

    def read_frame(self, timeout_s: float) -> bytes:
        self.timeouts.append(timeout_s)
        return self.replies.pop(0) if self.replies else b""

    def close(self) -> None:
        self.closed = True


def test_read() -> None:
    radio = SimulatedRadio()
    assert CatClient(radio).read("FA;") == "FA014200000;"
    assert radio.received == [b"FA;"]


def test_read_and_set_use_their_own_timeouts() -> None:
    channel = Scripted(b"FA014200000;")
    client = CatClient(channel, timeout_s=0.7, settle_s=0.05)
    client.read("FA;")
    client.set("FA014074000;")
    assert channel.timeouts == [0.7, 0.05]
    assert channel.writes == [b"FA;", b"FA014074000;"]


def test_default_timeouts() -> None:
    client = CatClient(Scripted())
    assert (client.timeout_s, client.settle_s) == (1.0, 0.2)


def test_denied_frames_are_never_written() -> None:
    channel = Scripted()
    client = CatClient(channel)
    with pytest.raises(DeniedCommandError):
        client.read("SP;")
    with pytest.raises(DeniedCommandError):
        client.set("TX1;")
    with pytest.raises(MalformedFrameError):
        client.read("FA0;")
    assert channel.writes == []


def test_read_and_set_are_not_interchangeable() -> None:
    channel = Scripted()
    client = CatClient(channel)
    with pytest.raises(MalformedFrameError, match="is a set; use the other method"):
        client.read("FA014074000;")
    with pytest.raises(MalformedFrameError, match="is a read; use the other method"):
        client.set("FA;")
    assert channel.writes == []


@pytest.mark.parametrize("reply", [b"", b"FA0142", b"FA014200000"])
def test_read_timeout(reply: bytes) -> None:
    with pytest.raises(CatTimeoutError, match=r"no complete answer within 1.0 s"):
        CatClient(Scripted(reply)).read("FA;")


def test_read_rejected() -> None:
    assert REJECTED == "?;"
    with pytest.raises(CatRejectedError, match=r"'FA;': the radio answered \?;"):
        CatClient(Scripted(b"?;")).read("FA;")


def test_read_answer_for_another_command() -> None:
    with pytest.raises(CatProtocolError, match="is for another command"):
        CatClient(Scripted(b"FB014200000;")).read("FA;")


def test_read_answer_not_ascii() -> None:
    with pytest.raises(CatProtocolError, match="not ASCII"):
        CatClient(Scripted(b"FA\xff;")).read("FA;")


def test_set_changes_state() -> None:
    radio = SimulatedRadio()
    client = CatClient(radio)
    client.set("FA014074000;")
    assert client.read("FA;") == "FA014074000;"


def test_set_rejected() -> None:
    with pytest.raises(CatRejectedError, match=r"'NB01;': the radio answered \?;"):
        CatClient(Scripted(b"?;")).set("NB01;")


def test_set_unexpected_answer() -> None:
    with pytest.raises(CatProtocolError, match="unexpected answer 'NB01;' to a set"):
        CatClient(Scripted(b"NB01;")).set("NB01;")


def test_set_partial_reply_is_ignored() -> None:
    CatClient(Scripted(b"NB0")).set("NB01;")


def test_close() -> None:
    channel = Scripted()
    CatClient(channel).close()
    assert channel.closed


def test_the_channel_is_not_exposed() -> None:
    radio = SimulatedRadio()
    client = CatClient(radio)
    public = [getattr(client, name) for name in dir(client) if not name.startswith("_")]
    assert all(value is not radio for value in public)


def test_key_sends_tx1_only_through_its_own_method() -> None:
    radio = TxSimulatedRadio()
    client = CatClient(radio)
    with pytest.raises(DeniedCommandError, match="keys the transmitter"):
        client.set("TX1;")
    assert radio.received == []
    client.key()
    assert radio.received == [b"TX1;"]
    assert radio.tx == "1"
    assert KEY_FRAME == "TX1;"


@pytest.mark.parametrize(
    ("reply", "error", "message"),
    [
        (b"?;", CatRejectedError, "'TX1;': the radio answered ?;"),
        (b"TX1;", CatProtocolError, "'TX1;': unexpected answer 'TX1;' to a set"),
    ],
)
def test_key_checks_for_a_rejection(reply: bytes, error: type[Exception], message: str) -> None:
    client = CatClient(TxSimulatedRadio(faults={"TX1;": reply}))
    with pytest.raises(error, match=re.escape(message)):
        client.key()
