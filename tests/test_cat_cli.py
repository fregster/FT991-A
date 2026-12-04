import json
import runpy
import sys
from pathlib import Path

import pytest

from ft991a.cat import cli, serial_port
from ft991a.cat.errors import CatError
from ft991a.cat.sim import SimulatedRadio
from ft991a.cat.transport import CatClient


def test_simulate(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["simulate"]) == 0
    out = capsys.readouterr().out
    assert "summary: pass 476, fail 0, empty 0, denied 2, skipped 4" in out
    assert "denied  EX087; 'EX087;' refused: menu 087 RADIO ID: identity" in out
    assert "pass    FA;" not in out


def test_simulate_verbose_with_sets(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["simulate", "--allow-set", "--verbose"]) == 0
    out = capsys.readouterr().out
    assert "pass    FA; -> FA014200000;\n" in out
    assert "skipped AB (set) no read form to check or restore\n" in out
    assert "pass    NB0; (set) -> NB00;\n" in out


def test_simulate_records(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "stock.json"
    assert cli.main(["simulate", "--record", str(target), "--label", "stock"]) == 0
    document = json.loads(target.read_text(encoding="utf-8"))
    assert document["label"] == "stock"
    assert document["answers"]["ID;"] == {"status": "pass", "answer": "ID0670;"}
    assert f"recorded {target}" in capsys.readouterr().out


def _patch_radio(monkeypatch: pytest.MonkeyPatch, radio: SimulatedRadio) -> None:
    monkeypatch.setattr(cli, "SimulatedRadio", lambda: radio)


def test_simulate_failure_and_abort(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    radio = SimulatedRadio(faults={"FA;": b"?;"})
    _patch_radio(monkeypatch, radio)
    assert cli.main(["simulate"]) == 1
    out = capsys.readouterr().out
    assert "fail    FA; -> ?; 'FA;': the radio answered ?;\n" in out
    assert radio.closed
    _patch_radio(monkeypatch, SimulatedRadio(answers={"TX;": "TX1;"}))
    assert cli.main(["simulate"]) == 1
    assert "ABORTED: the radio is transmitting (TX1;)" in capsys.readouterr().out


def test_run_connects_with_the_options(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[tuple[str, int, bool]] = []

    def connect(port: str, *, baudrate: int, rts: bool) -> CatClient:
        calls.append((port, baudrate, rts))
        return CatClient(SimulatedRadio())

    monkeypatch.setattr(serial_port, "connect", connect)
    assert cli.main(["run", "--port", "COM5"]) == 0
    assert cli.main(["run", "--port", "COM6", "--baud", "4800", "--rts"]) == 0
    assert calls == [("COM5", 38400, False), ("COM6", 4800, True)]
    assert "summary:" in capsys.readouterr().out


def test_run_error(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def connect(port: str, *, baudrate: int, rts: bool) -> CatClient:
        del baudrate, rts
        msg = f"cannot open {port}"
        raise CatError(msg)

    monkeypatch.setattr(serial_port, "connect", connect)
    assert cli.main(["run", "--port", "COM5"]) == 2
    assert capsys.readouterr().err == "error: cannot open COM5\n"


def test_run_requires_a_port(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["run"])
    assert exc.value.code == 2
    assert "--port" in capsys.readouterr().err


def _write(path: Path, answers: dict[str, dict[str, str | None]], label: str) -> Path:
    document = {"format": 1, "label": label, "aborted": None, "answers": answers}
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_diff(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    old = _write(tmp_path / "a.json", {"FA;": {"status": "pass", "answer": "FA1;"}}, "stock")
    same = _write(tmp_path / "b.json", {"FA;": {"status": "pass", "answer": "FA1;"}}, "")
    new = _write(
        tmp_path / "c.json",
        {
            "FA;": {"status": "pass", "answer": "FA2;"},
            "SM0;": {"status": "pass", "answer": "SM0001;"},
        },
        "",
    )
    assert cli.main(["diff", str(old), str(same)]) == 0
    assert capsys.readouterr().out == "0 difference(s)\n"
    assert cli.main(["diff", str(old), str(new)]) == 1
    assert capsys.readouterr().out == (
        "FA;: stock ('pass', 'FA1;') -> new ('pass', 'FA2;')\n1 difference(s)\n"
    )
    assert cli.main(["diff", str(new), str(old), "--include-volatile"]) == 1
    assert capsys.readouterr().out == (
        "FA;: old ('pass', 'FA2;') -> stock ('pass', 'FA1;')\n"
        "SM0;: old ('pass', 'SM0001;') -> stock None\n2 difference(s)\n"
    )


def test_diff_include_vendor(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    old = _write(tmp_path / "a.json", {"YI;": {"status": "skipped", "answer": "?;"}}, "S")
    new = _write(tmp_path / "b.json", {"YI;": {"status": "pass", "answer": "YI01CATID001;"}}, "B")
    assert cli.main(["diff", str(old), str(new)]) == 0
    assert capsys.readouterr().out == "0 difference(s)\n"
    assert cli.main(["diff", str(old), str(new), "--include-vendor"]) == 1
    assert capsys.readouterr().out == (
        "YI;: S ('skipped', '?;') -> B ('pass', 'YI01CATID001;')\n1 difference(s)\n"
    )


def test_diff_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    assert cli.main(["diff", str(bad), str(bad)]) == 2
    assert "not a CAT recording" in capsys.readouterr().err
    assert cli.main(["diff", str(tmp_path / "missing.json"), str(bad)]) == 2
    assert "error:" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "phrases"),
    [
        (
            ["--help"],
            [
                "usage: python -m ft991a.cat",
                "run the suite on a real radio (maintainer only)",
                "run the suite on the simulated radio",
                "compare two recordings",
                "print the deny-list",
            ],
        ),
        (
            ["run", "--help"],
            [
                "the Enhanced COM port, e.g. COM5",
                "menu 031 CAT RATE (default 38400)",
                "raise RTS (only if menu 033 needs it)",
                "also run set checks (each restores the original value)",
                "write the read answers to this JSON file",
                "label stored in the recording",
                "print every result",
            ],
        ),
        (["simulate", "--help"], ["also run set checks", "print every result"]),
        (["diff", "--help"], ["also compare meters etc."]),
    ],
)
def test_help(argv: list[str], phrases: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(argv)
    assert exc.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    for phrase in phrases:
        assert phrase in out


def test_a_command_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 2
    assert "required" in capsys.readouterr().err


def test_deny_list(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["deny-list"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("SP (every form): service/programming command")
    assert "E8 (every form): bulk EEPROM transfer" in out
    assert "any code not in the official CAT manual: undocumented\n" in out
    assert "TX: keys the transmitter\n" in out
    assert "vendor codes YI, YL, YN, YX: every form except the plain read (YI;)\n" in out


def test_module_entry_point(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["python -m ft991a.cat", "deny-list"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("ft991a.cat", run_name="__main__")
    assert exc.value.code == 0
    assert "SP (every form)" in capsys.readouterr().out
