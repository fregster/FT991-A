"""``python -m ft991a.cat``: run the conformance suite, record answers, diff recordings.

Commands:

- ``run --port PORT``: the suite against a real radio (read-only unless ``--allow-set``).
  **Only the human maintainer runs this** (CLAUDE.md rule 3).
- ``simulate``: the same suite against the simulated radio.
- ``diff OLD NEW``: compare two recordings (stock-regression mode).
- ``deny-list``: print what the transport refuses.

Exit status: 0 = all passed / no differences, 1 = failures or differences, 2 = error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from ft991a.cat import regression, serial_port, suite
from ft991a.cat.denylist import DENIED_CODES, RULES
from ft991a.cat.errors import CatError
from ft991a.cat.sim import SimulatedRadio
from ft991a.cat.transport import CatClient
from ft991a.cat.vendor import VENDOR_READS

if TYPE_CHECKING:
    from collections.abc import Sequence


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
        help="also compare the vendor reads (YI, YL, YN, YX)",
    )

    commands.add_parser("deny-list", help="print the deny-list")
    return parser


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
        return _deny_list()
    except (CatError, OSError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2
