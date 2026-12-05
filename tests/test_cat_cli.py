import argparse
import json
import re
import runpy
import sys
import types
from pathlib import Path

import pytest

from ft991a.cat import cli, serial_port
from ft991a.cat.errors import CatError
from ft991a.cat.sim import SimulatedRadio, TxSimulatedRadio
from ft991a.cat.transport import CatClient


def test_simulate(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["simulate"]) == 0
    out = capsys.readouterr().out
    assert "summary: pass 476, fail 0, empty 0, denied 2, skipped 5" in out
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


def _has_phrase(text: str, phrase: str) -> bool:
    """``phrase`` occurs in ``text`` as whole words (so a mutated "XX…XX" help text fails)."""
    return re.search(rf"(?<!\S){re.escape(phrase)}(?!\S)", text) is not None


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
        assert _has_phrase(out, phrase), phrase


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
    assert "vendor codes YI, YL, YN, YS, YX: every form except the plain read (YI;)\n" in out


def test_module_entry_point(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["python -m ft991a.cat", "deny-list"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("ft991a.cat", run_name="__main__")
    assert exc.value.code == 0
    assert "SP (every form)" in capsys.readouterr().out


SCAN = ["swr-scan", "--band", "20m", "--start", "14.1", "--stop", "14.2", "--power", "5"]
CONFIRM = "--i-have-a-dummy-load-or-antenna"


def test_swr_scan_simulated(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "scan.csv"
    argv = [*SCAN, "--simulate", "--points", "5", "--csv", str(target), CONFIRM]
    assert cli.main(argv) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[:5] == [
        "point  0   14.100000 MHz  PO 120  RM6 255  SWR -- (over-range)",
        "point  1   14.125000 MHz  PO 120  RM6  71  SWR 1.60 (valid)",
        "point  2   14.150000 MHz  PO 120  RM6  10  SWR 1.08 (valid)",
        "point  3   14.175000 MHz  PO 120  RM6  71  SWR 1.60 (valid)",
        "point  4   14.200000 MHz  PO 120  RM6 255  SWR -- (over-range)",
    ]
    assert "  14.125000  1.60  |######\n" in out
    assert f"wrote {target}\n" in out
    assert out.endswith("restored MD02; PC050; FA014200000;\n")
    csv_text = target.read_text(encoding="utf-8")
    assert csv_text.splitlines()[2] == (
        "index,freq_hz,po_raw,swr_raw,hi_swr,status,swr_provisional,reads,settle_s"
    )
    # 0.05 s polls add up to just under 0.15 s, so a fifth read is the first that counts
    assert csv_text.splitlines()[4] == "1,14125000,120,71,0,valid,1.60,5,0.200"


def test_swr_scan_default_points_and_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    modes: list[str] = []
    real = TxSimulatedRadio

    def radio(**kwargs: object) -> TxSimulatedRadio:
        made = real(**kwargs)  # type: ignore[arg-type]
        made.on_key = lambda r, _n: modes.append(r.state["MD0;"] + r.state["PC;"])
        return made

    monkeypatch.setattr(cli, "TxSimulatedRadio", radio)
    target = tmp_path / "fm.csv"
    argv = [*SCAN[:-1], "7", "--simulate", "--mode", "FM", "--po-min", "121"]
    argv += ["--min-settle", "0", "--csv", str(target), CONFIRM]
    assert cli.main(argv) == 0
    assert set(modes) == {"MD04;PC007;"}
    assert target.read_text(encoding="utf-8").splitlines()[4].endswith(",3,0.100")
    out = capsys.readouterr().out
    assert "point 20   14.200000 MHz" in out
    assert "point 21" not in out
    assert out.count("(low-po)") == 21
    assert "PO 120  RM6" in out


def test_swr_scan_needs_the_confirmation(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([*SCAN, "--simulate"]) == 2
    assert capsys.readouterr().err == (
        "error: swr-scan transmits a carrier at every point. Connect a dummy load, or an "
        "antenna on a band you are licensed for, then add --i-have-a-dummy-load-or-antenna\n"
    )


def test_swr_scan_refuses_before_opening_the_port(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def connect(port: str, *, baudrate: int, rts: bool) -> CatClient:
        raise AssertionError((port, baudrate, rts))

    monkeypatch.setattr(serial_port, "connect", connect)
    argv = [*SCAN[:-1], "50", "--port", "COM5", CONFIRM]
    assert cli.main(argv) == 2
    assert capsys.readouterr().err == "error: power must be 5-10 W, not 50\n"


def test_swr_scan_on_a_port(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[tuple[str, int, bool]] = []
    radio = TxSimulatedRadio(settle_reads=0)

    def connect(port: str, *, baudrate: int, rts: bool) -> CatClient:
        calls.append((port, baudrate, rts))
        return CatClient(radio)

    sleeps: list[float] = []
    now = iter(float(n) / 100 for n in range(10_000))
    monkeypatch.setattr(serial_port, "connect", connect)
    fake_time = types.SimpleNamespace(monotonic=lambda: next(now), sleep=sleeps.append)
    monkeypatch.setattr(cli, "time", fake_time)
    argv = [*SCAN, "--port", "COM7", "--baud", "4800", "--rts", "--points", "2", CONFIRM]
    assert cli.main(argv) == 0
    assert calls == [("COM7", 4800, True)]
    assert radio.closed
    assert radio.keys == 2
    assert set(sleeps) == {0.05}
    assert "restored" in capsys.readouterr().out


def _scan_with(monkeypatch: pytest.MonkeyPatch, radio: TxSimulatedRadio, *extra: str) -> int:
    monkeypatch.setattr(cli, "TxSimulatedRadio", lambda **_kwargs: radio)
    return cli.main([*SCAN, "--simulate", "--points", "3", *extra, CONFIRM])


def test_swr_scan_aborted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    radio = TxSimulatedRadio()
    radio.on_key = lambda r, n: setattr(r, "tx", "0") if n == 2 else None
    target = tmp_path / "partial.csv"
    assert _scan_with(monkeypatch, radio, "--csv", str(target)) == 1
    out = capsys.readouterr().out
    assert "ABORTED: point 1: the radio left CAT transmit (TX answered 0)\n" in out
    assert out.endswith("restored MD02; PC050; FA014200000;\n")
    assert target.read_text(encoding="utf-8").endswith(
        "# ABORTED: point 1: the radio left CAT transmit (TX answered 0)\n"
    )
    assert radio.closed


def test_swr_scan_receive_not_confirmed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    radio = TxSimulatedRadio()
    radio.on_key = lambda r, _n: r.faults.update({"TX;": b""})
    assert _scan_with(monkeypatch, radio) == 3
    out = capsys.readouterr().out
    assert out.endswith(
        "WARNING: could not confirm the radio is in receive. Unkey it by hand NOW.\n"
    )
    assert radio.closed


def test_swr_scan_not_restored(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    radio = TxSimulatedRadio(faults={"MD02;": b"?;"})
    assert _scan_with(monkeypatch, radio) == 1
    assert capsys.readouterr().out.endswith(
        "WARNING: frequency, mode or power not restored: 'MD02;': the radio answered ?;\n"
    )


def test_swr_scan_precondition_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    radio = TxSimulatedRadio(answers={"AC;": "AC001;"})
    assert _scan_with(monkeypatch, radio) == 2
    assert capsys.readouterr().err == (
        "error: the tuner is on: switch it off (the scan never does) (AC001;)\n"
    )
    assert radio.closed


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("14.074", 14_074_000),
        ("14.0740001", None),
        ("abc", None),
        ("0", None),
        ("-1", None),
        ("inf", None),
        ("7.1000005", None),
        ("0.000001", 1),
    ],
)
def test_mhz(value: str, ok: int | None) -> None:
    if ok is None:
        with pytest.raises(argparse.ArgumentTypeError, match="is not a frequency in MHz"):
            cli._mhz(value)  # noqa: SLF001
    else:
        assert cli._mhz(value) == ok  # noqa: SLF001


def test_swr_scan_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(["swr-scan", "--help"])
    out = " ".join(capsys.readouterr().out.split())
    for phrase in (
        "Key-per-point SWR scan with stock CAT commands (docs/cat/swr-scan.md).",
        "the Enhanced COM port, e.g. COM5 (transmits)",
        "scan the simulated radio and a model antenna",
        "first frequency, MHz",
        "last frequency, MHz",
        "points, 2-51 (default 21)",
        "carrier power in W, 5-10",
        "carrier mode",
        "RM5 (PO) below this marks a point invalid (default 20)",
        "write the points to this CSV file",
        "seconds after key-up before a reading can count (bench B0 uses 0; default 0.15)",
        "confirm a dummy load or an antenna you may transmit into is connected",
        "{160m,80m,40m,30m,20m,17m,15m,12m,10m,6m} the band",
        "menu 031 CAT RATE (default 38400)",
        "raise RTS (only if menu 033 needs it)",
    ):
        assert _has_phrase(out, phrase), phrase
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    out = " ".join(capsys.readouterr().out.split())
    assert _has_phrase(out, "tier A SWR scan; TRANSMITS with --port (maintainer only)")


def test_swr_scan_needs_a_target(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main([*SCAN, CONFIRM])
    assert exc.value.code == 2
    assert "one of the arguments --port --simulate is required" in capsys.readouterr().err


@pytest.mark.parametrize("missing", ["--band", "--start", "--stop", "--power"])
def test_swr_scan_required_options(missing: str, capsys: pytest.CaptureFixture[str]) -> None:
    argv = [*SCAN, "--simulate", CONFIRM]
    at = argv.index(missing)
    del argv[at : at + 2]
    with pytest.raises(SystemExit) as exc:
        cli.main(argv)
    assert exc.value.code == 2
    assert f"the following arguments are required: {missing}" in capsys.readouterr().err


def test_swr_scan_mode_choices(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main([*SCAN, "--simulate", "--mode", "USB", CONFIRM])
    assert exc.value.code == 2
    assert "argument --mode: invalid choice: 'USB'" in capsys.readouterr().err


def test_swr_scan_default_baud(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, int, bool]] = []

    def connect(port: str, *, baudrate: int, rts: bool) -> CatClient:
        calls.append((port, baudrate, rts))
        msg = "stop here"
        raise CatError(msg)

    monkeypatch.setattr(serial_port, "connect", connect)
    assert cli.main([*SCAN, "--port", "COM3", CONFIRM]) == 2
    assert calls == [("COM3", 38400, False)]
