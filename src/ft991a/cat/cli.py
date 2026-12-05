"""``python -m ft991a.cat``: run the conformance suite, record answers, diff recordings.

Commands:

- ``run --port PORT``: the suite against a real radio (read-only unless ``--allow-set``).
  **Only the human maintainer runs this** (CLAUDE.md rule 3).
- ``simulate``: the same suite against the simulated radio.
- ``diff OLD NEW``: compare two recordings (stock-regression mode).
- ``deny-list``: print what the transport refuses.
- ``swr-scan``: the tier A SWR scan. With ``--port`` it **transmits**; only the human
  maintainer runs it, into a dummy load or an antenna (``docs/cat/swr-scan.md``).
  ``--simulate`` runs it against the simulated radio and a model antenna.

Exit status: 0 = all passed / no differences / scan complete, 1 = failures, differences
or a scan that stopped early, 2 = error or refusal, 3 = the scan could not confirm that
the radio is back in receive (unkey it by hand).
"""

from __future__ import annotations

import argparse
import sys
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING

from ft991a.cat import regression, serial_port, suite, swr_scan
from ft991a.cat.denylist import DENIED_CODES, RULES
from ft991a.cat.errors import CatError
from ft991a.cat.sim import SimulatedRadio, TxSimulatedRadio, VirtualClock, dip_load
from ft991a.cat.transport import CatClient
from ft991a.cat.vendor import VENDOR_READS

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


def build_parser() -> argparse.ArgumentParser:
    """The argument parser."""
    parser = argparse.ArgumentParser(prog="python -m ft991a.cat", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def suite_options(sub: argparse.ArgumentParser) -> None:
        sub.add_argument(
            "--allow-set",
            action="store_true",
            help="also run set checks (each restores the original value)",
        )
        sub.add_argument("--record", type=Path, help="write the read answers to this JSON file")
        sub.add_argument("--label", default="", help="label stored in the recording")
        sub.add_argument("--verbose", action="store_true", help="print every result")

    run = commands.add_parser("run", help="run the suite on a real radio (maintainer only)")
    run.add_argument("--port", required=True, help="the Enhanced COM port, e.g. COM5")
    run.add_argument("--baud", type=int, default=38400, help="menu 031 CAT RATE (default 38400)")
    run.add_argument("--rts", action="store_true", help="raise RTS (only if menu 033 needs it)")
    suite_options(run)
    suite_options(commands.add_parser("simulate", help="run the suite on the simulated radio"))

    diff = commands.add_parser("diff", help="compare two recordings")
    diff.add_argument("old", type=Path)
    diff.add_argument("new", type=Path)
    diff.add_argument("--include-volatile", action="store_true", help="also compare meters etc.")
    diff.add_argument(
        "--include-vendor",
        action="store_true",
        help="also compare the vendor reads (YI, YL, YN, YS, YX)",
    )

    commands.add_parser("deny-list", help="print the deny-list")
    _swr_scan_parser(commands)
    return parser


def _mhz(text: str) -> int:
    """A frequency in MHz (``14.074``) as whole Hz."""
    try:
        hz: Decimal | None = Decimal(text) * 1_000_000
    except InvalidOperation:
        hz = None
    if hz is None or not hz.is_finite() or hz != hz.to_integral_value() or hz <= 0:
        msg = f"{text!r} is not a frequency in MHz with at most 6 decimals"
        raise argparse.ArgumentTypeError(msg)
    return int(hz)


def _swr_scan_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    scan = commands.add_parser(
        "swr-scan",
        help="tier A SWR scan; TRANSMITS with --port (maintainer only)",
        description="Key-per-point SWR scan with stock CAT commands (docs/cat/swr-scan.md).",
    )
    target = scan.add_mutually_exclusive_group(required=True)
    target.add_argument("--port", help="the Enhanced COM port, e.g. COM5 (transmits)")
    target.add_argument(
        "--simulate", action="store_true", help="scan the simulated radio and a model antenna"
    )
    scan.add_argument("--baud", type=int, default=38400, help="menu 031 CAT RATE (default 38400)")
    scan.add_argument("--rts", action="store_true", help="raise RTS (only if menu 033 needs it)")
    scan.add_argument("--band", required=True, choices=list(swr_scan.BANDS), help="the band")
    scan.add_argument("--start", required=True, type=_mhz, help="first frequency, MHz")
    scan.add_argument("--stop", required=True, type=_mhz, help="last frequency, MHz")
    scan.add_argument(
        "--points",
        type=int,
        default=swr_scan.DEFAULT_POINTS,
        help=f"points, {swr_scan.MIN_POINTS}-{swr_scan.MAX_POINTS} (default %(default)s)",
    )
    scan.add_argument(
        "--power",
        type=int,
        required=True,
        help=f"carrier power in W, {swr_scan.MIN_POWER_W}-{swr_scan.MAX_POWER_W}",
    )
    scan.add_argument("--mode", choices=list(swr_scan.MODES), default="AM", help="carrier mode")
    scan.add_argument(
        "--po-min",
        type=int,
        default=swr_scan.DEFAULT_PO_MIN,
        help=f"RM5 (PO) below this marks a point invalid (default {swr_scan.DEFAULT_PO_MIN})",
    )
    scan.add_argument(
        "--min-settle",
        type=float,
        default=0.15,
        help="seconds after key-up before a reading can count (bench B0 uses 0; default 0.15)",
    )
    scan.add_argument("--csv", type=Path, help="write the points to this CSV file")
    scan.add_argument(
        "--i-have-a-dummy-load-or-antenna",
        dest="confirmed",
        action="store_true",
        help="confirm a dummy load or an antenna you may transmit into is connected",
    )


def _print_report(report: suite.Report, *, verbose: bool) -> None:
    for result in report.results:
        if verbose or result.status in {suite.Status.FAIL, suite.Status.DENIED}:
            answer = f" -> {result.answer}" if result.answer else ""
            _out(f"{result.status.value:7} {result.frame}{answer} {result.detail}".rstrip())
    counts = ", ".join(f"{s.value} {report.count(s)}" for s in suite.Status)
    _out(f"summary: {counts}")
    if report.aborted:
        _out(f"ABORTED: {report.aborted}")


def _run_suite(client: CatClient, args: argparse.Namespace) -> int:
    try:
        report = suite.run(client, allow_set=args.allow_set)
    finally:
        client.close()
    _print_report(report, verbose=args.verbose)
    if args.record is not None:
        args.record.write_text(regression.record(report, args.label), encoding="utf-8")
        _out(f"recorded {args.record}")
    return 0 if report.ok else 1


def _diff(args: argparse.Namespace) -> int:
    old = regression.load(args.old.read_text(encoding="utf-8"))
    new = regression.load(args.new.read_text(encoding="utf-8"))
    differences = regression.diff(
        old, new, include_volatile=args.include_volatile, include_vendor=args.include_vendor
    )
    for d in differences:
        _out(f"{d.frame}: {old.label or 'old'} {d.old} -> {new.label or 'new'} {d.new}")
    _out(f"{len(differences)} difference(s)")
    return 1 if differences else 0


def _deny_list() -> int:
    for code, reason in DENIED_CODES.items():
        _out(f"{code} (every form): {reason}")
    _out("any code not in the official CAT manual: undocumented")
    _out(f"vendor codes {', '.join(VENDOR_READS)}: every form except the plain read (YI;)")
    for rule in RULES:
        _out(f"{rule.code}: {rule.reason}")
    return 0


def _point_line(point: swr_scan.Point) -> str:
    swr = "--" if point.swr is None else f"{point.swr:.2f}"
    return (
        f"point {point.index:2d} {point.freq_hz / 1e6:11.6f} MHz  PO {point.po_raw:3d}"
        f"  RM6 {point.swr_raw:3d}  SWR {swr} ({point.status.value})"
    )


def _swr_scan(args: argparse.Namespace) -> int:
    if not args.confirmed:
        sys.stderr.write(
            "error: swr-scan transmits a carrier at every point. Connect a dummy load, or an "
            "antenna on a band you are licensed for, then add --i-have-a-dummy-load-or-antenna\n"
        )
        return 2
    config = swr_scan.ScanConfig(
        band=args.band,
        start_hz=args.start,
        stop_hz=args.stop,
        power_w=args.power,
        points=args.points,
        mode=args.mode,
        po_min=args.po_min,
        min_settle_s=args.min_settle,
    )
    swr_scan.plan(config)  # refuse a bad setting before the port is opened
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    if args.simulate:
        virtual = VirtualClock()
        clock, sleep = virtual, virtual.sleep
        load = dip_load((args.start + args.stop) // 2, (args.stop - args.start) // 2)
        client = CatClient(TxSimulatedRadio(load=load))
    else:
        client = serial_port.connect(args.port, baudrate=args.baud, rts=args.rts)
    try:
        result = swr_scan.scan(
            client, config, clock=clock, sleep=sleep, progress=lambda p: _out(_point_line(p))
        )
    finally:
        client.close()
    for line in swr_scan.plot(result.points):
        _out(line)
    if args.csv is not None:
        args.csv.write_text(swr_scan.to_csv(result), encoding="utf-8")
        _out(f"wrote {args.csv}")
    if result.aborted is not None:
        _out(f"ABORTED: {result.aborted}")
    if not result.tx0_confirmed:
        _out("WARNING: could not confirm the radio is in receive. Unkey it by hand NOW.")
        return 3
    if result.restored is not True:
        _out(f"WARNING: frequency, mode or power not restored: {result.restore_detail}")
        return 1
    _out(result.restore_detail)
    return 0 if result.complete else 1


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point. Returns the process exit status."""
    args = build_parser().parse_args(argv)
    try:
        if args.command == "run":
            client = serial_port.connect(args.port, baudrate=args.baud, rts=args.rts)
            return _run_suite(client, args)
        if args.command == "simulate":
            return _run_suite(CatClient(SimulatedRadio()), args)
        if args.command == "diff":
            return _diff(args)
        if args.command == "swr-scan":
            return _swr_scan(args)
        return _deny_list()
    except (CatError, OSError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2
