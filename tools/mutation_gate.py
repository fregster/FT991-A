"""Fail unless the mutation score (non-surviving mutants / all mutants) meets the threshold.

Run after ``mutmut run``. Killed, timed-out and suspicious (slow) mutants count as
detected; survivors and mutants with no covering test count against the score. Any
mutant left "not checked" (for example because test collection failed in ``mutants/``)
fails the gate outright: an unrun mutation suite must never pass as 100 %. The
threshold lives in ``pyproject.toml`` (``[tool.ft991a.mutation] min_score``): raise it as
tests improve, and never lower it without a reviewed reason.

CI runs the suite in shards, one job per shard, and then gates on their combined results:

    # in shard I of N: run only the mutants of the modules this shard owns
    uv run mutmut run $(uv run python tools/mutation_gate.py patterns --shards N --index I)
    uv run python tools/mutation_gate.py collect --shards N --index I --out shard-I.txt
    # once every shard has finished
    uv run python tools/mutation_gate.py --from shard-*.txt --shards N

Every module under ``src/ft991a`` belongs to exactly one shard, so the shards together run
exactly the mutants a single ``mutmut run`` would. The modules are weighed by the code
inside their functions (where mutmut mutates; docstrings and module-level data do not
count) and dealt out greedily, heaviest first, to the lightest shard. Without ``--from``
the gate reads ``mutmut results`` directly, as before.
"""

from __future__ import annotations

import argparse
import ast
import collections
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

UNDETECTED = frozenset({"survived", "no tests"})
NOT_CHECKED = "not checked"
ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
PACKAGE = ROOT / "src" / "ft991a"
#: A mutant's name is its module, a dot, then the mangled function: ``x_name`` for a
#: function, ``xǁClassǁmethod`` for a method, then ``__mutmut_<n>``.
MUTANT_NAME = re.compile(r"^(?P<module>[\w.]+?)\.x[_ǁ]")


def configured_min_score() -> float:
    """The ratcheted threshold from ``pyproject.toml``."""
    with PYPROJECT.open("rb") as handle:
        return float(tomllib.load(handle)["tool"]["ft991a"]["mutation"]["min_score"])


def weight(source: str) -> int:
    """The number of syntax nodes in the function bodies of a module, docstrings excluded."""
    total = 0
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if ast.get_docstring(node, clean=False) is not None:
                body = body[1:]
            total += sum(1 for statement in body for _ in ast.walk(statement))
    return total


def modules(package: Path = PACKAGE) -> dict[str, int]:
    """Every module of the package, by dotted name, with its :func:`weight`."""
    found = {}
    for path in sorted(package.rglob("*.py")):
        parts = path.relative_to(package.parent).with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        found[".".join(parts)] = weight(path.read_text(encoding="utf-8"))
    return found


def shard_of(weights: dict[str, int], shards: int) -> dict[str, int]:
    """Deal the modules out to ``shards`` bins, largest first, each to the lightest bin."""
    if shards < 1:
        msg = f"need at least one shard, not {shards}"
        raise ValueError(msg)
    load = [0] * shards
    owner = {}
    for name in sorted(weights, key=lambda m: (-weights[m], m)):
        index = load.index(min(load))
        owner[name] = index
        load[index] += weights[name]
    return owner


def patterns(owner: dict[str, int], index: int) -> list[str]:
    """The ``mutmut run`` name patterns that select exactly the mutants of one shard."""
    return [f"{name}.x*" for name in sorted(owner) if owner[name] == index]


def module_of(mutant: str) -> str:
    """The module a mutant name belongs to."""
    match = MUTANT_NAME.match(mutant)
    if match is None:
        msg = f"not a mutmut mutant name: {mutant!r}"
        raise ValueError(msg)
    return match["module"]


def parse(lines: Sequence[str]) -> dict[str, str]:
    """``mutmut results`` lines (``name: status``) as a mapping of mutant to status."""
    results = {}
    for line in lines:
        if ": " not in line:
            continue
        name, status = (part.strip() for part in line.rsplit(": ", 1))
        if name in results:
            msg = f"mutant {name} is reported twice"
            raise ValueError(msg)
        results[name] = status
    return results


def mutmut_results() -> list[str]:
    """The lines of ``mutmut results --all true``."""
    return subprocess.run(
        ["mutmut", "results", "--all", "true"],  # noqa: S607 - resolved from the uv venv
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()


def owned(results: dict[str, str], owner: dict[str, int], index: int) -> dict[str, str]:
    """The results of the mutants whose module this shard owns."""
    kept = {}
    for name, status in results.items():
        module = module_of(name)
        if module not in owner:
            msg = f"mutant {name} is in module {module}, which no shard owns"
            raise ValueError(msg)
        if owner[module] == index:
            kept[name] = status
    return kept


def score(results: dict[str, str], min_score: float) -> int:
    """Print the score and return the exit status of the gate."""
    statuses = collections.Counter(results.values())
    total = sum(statuses.values())
    if total == 0:
        print("no mutants found: did `mutmut run` succeed?", file=sys.stderr)
        return 1
    if statuses[NOT_CHECKED]:
        print(
            f"{statuses[NOT_CHECKED]} of {total} mutants were not checked: did the test suite "
            "fail to collect in mutants/? Run `mutmut run` without redirecting its output.",
            file=sys.stderr,
        )
        return 1
    undetected = sum(statuses[s] for s in UNDETECTED)
    percent = 100 * (total - undetected) / total
    print(f"mutation score {percent:.2f}% ({total - undetected}/{total}) {dict(statuses)}")
    if percent < min_score:
        print(f"below the required {min_score:.2f}%", file=sys.stderr)
        return 1
    return 0


def combine(files: Sequence[Path], shards: int) -> dict[str, str]:
    """Merge the shard files, refusing a missing shard or a mutant reported twice."""
    if len(files) != shards:
        msg = f"expected {shards} shard result files, got {len(files)}"
        raise ValueError(msg)
    lines: list[str] = []
    for path in files:
        lines.extend(path.read_text(encoding="utf-8").splitlines())
    return parse(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Command line: the gate (default), or ``patterns`` / ``collect`` for one shard."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--min-score", type=float, default=None, help="override the pyproject.toml threshold"
    )
    parser.add_argument(
        "--from",
        dest="sources",
        nargs="+",
        type=Path,
        default=None,
        help="gate on these shard result files instead of `mutmut results`",
    )
    parser.add_argument("--shards", type=int, default=None, help="number of shards (with --from)")
    commands = parser.add_subparsers(dest="command")
    for command, text in (
        ("patterns", "print the mutmut name patterns of one shard"),
        ("collect", "write the results of one shard's own mutants"),
    ):
        sub = commands.add_parser(command, help=text)
        sub.add_argument("--shards", type=int, required=True)
        sub.add_argument("--index", type=int, required=True)
        if command == "collect":
            sub.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command is not None:
        owner = shard_of(modules(), args.shards)
        if not 0 <= args.index < args.shards:
            parser.error(f"--index must be in 0..{args.shards - 1}")
        if args.command == "patterns":
            print("\n".join(patterns(owner, args.index)))
            return 0
        kept = owned(parse(mutmut_results()), owner, args.index)
        args.out.write_text("".join(f"{n}: {s}\n" for n, s in sorted(kept.items())), "utf-8")
        print(f"shard {args.index}: {len(kept)} mutants")
        return 0

    min_score = configured_min_score() if args.min_score is None else args.min_score
    if args.sources is None:
        return score(parse(mutmut_results()), min_score)
    if args.shards is None:
        parser.error("--from needs --shards")
    return score(combine(args.sources, args.shards), min_score)


if __name__ == "__main__":
    sys.exit(main())
