"""Tests of ``tools/mutation_gate.py``: the score gate and its CI shards."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from types import ModuleType

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools").is_dir())
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ft991a_mutation_gate", REPO_ROOT / "tools" / "mutation_gate.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gate = _load()


def test_modules_name_every_file_of_the_package() -> None:
    found = gate.modules()
    files = list(gate.PACKAGE.rglob("*.py"))
    assert len(found) == len(files)
    assert "ft991a" in found  # __init__.py is the package itself
    assert "ft991a.cat" in found
    assert "ft991a.cat.suite" in found
    assert "ft991a.preflight" in found
    assert found["ft991a.preflight"] > found["ft991a.srec"] > 0


@pytest.mark.parametrize("shards", [1, 2, 6, 40])
def test_every_module_has_exactly_one_shard(shards: int) -> None:
    sizes = gate.modules()
    owner = gate.shard_of(sizes, shards)
    assert set(owner) == set(sizes)
    assert set(owner.values()) <= set(range(shards))
    selected = [p for i in range(shards) for p in gate.patterns(owner, i)]
    assert sorted(selected) == sorted(f"{m}.x*" for m in sizes)


def test_shards_are_balanced_and_stable() -> None:
    sizes = {"a": 10, "b": 9, "c": 2, "d": 1}
    owner = gate.shard_of(sizes, 2)
    assert owner == {"a": 0, "b": 1, "c": 1, "d": 0}
    assert gate.shard_of(sizes, 2) == owner
    assert gate.patterns(owner, 1) == ["b.x*", "c.x*"]


def test_weight_counts_function_code_only() -> None:
    assert gate.weight('"""Doc."""\nX = [1, 2, 3]\n') == 0
    plain = gate.weight("def f(a):\n    return a + 1\n")
    assert plain > 0
    assert gate.weight('def f(a):\n    """Doc."""\n    return a + 1\n') == plain
    assert gate.weight("async def f(a):\n    return a + 1\n") == plain


def test_eight_shards_each_get_mutants() -> None:
    weights = gate.modules()
    owner = gate.shard_of(weights, 8)
    for index in range(8):
        # every shard owns real code, so `mutmut run` never filters to nothing
        assert sum(weights[m] for m in owner if owner[m] == index) > 0


def test_shard_count_must_be_positive() -> None:
    with pytest.raises(ValueError, match="at least one shard"):
        gate.shard_of({"a": 1}, 0)


@pytest.mark.parametrize(
    ("mutant", "module"),
    [
        ("ft991a.preflight.x_check_t7__mutmut_12", "ft991a.preflight"),
        ("ft991a.cat.suite.xǁSuiteǁrun__mutmut_3", "ft991a.cat.suite"),
        ("ft991a.x_main__mutmut_1", "ft991a"),
    ],
)
def test_module_of(mutant: str, module: str) -> None:
    assert gate.module_of(mutant) == module


def test_module_of_refuses_other_names() -> None:
    with pytest.raises(ValueError, match="not a mutmut mutant name"):
        gate.module_of("ft991a.preflight.check")


def test_parse_skips_other_lines_and_refuses_duplicates() -> None:
    assert gate.parse(["header", "    a.x_f__mutmut_1: killed"]) == {"a.x_f__mutmut_1": "killed"}
    with pytest.raises(ValueError, match="reported twice"):
        gate.parse(["a.x_f__mutmut_1: killed", "a.x_f__mutmut_1: survived"])


def test_owned_keeps_one_shard_and_refuses_unknown_modules() -> None:
    owner = {"a": 0, "b": 1}
    results = {"a.x_f__mutmut_1": "killed", "b.x_g__mutmut_1": "not checked"}
    assert gate.owned(results, owner, 0) == {"a.x_f__mutmut_1": "killed"}
    with pytest.raises(ValueError, match="no shard owns"):
        gate.owned({"c.x_h__mutmut_1": "killed"}, owner, 0)


def test_score(capsys: pytest.CaptureFixture[str]) -> None:
    assert gate.score({}, 90) == 1
    assert gate.score({"a": "killed", "b": "not checked"}, 0) == 1
    assert "not checked" in capsys.readouterr().err
    passing = {f"m{i}": "killed" for i in range(9)} | {"s": "survived"}
    assert gate.score(passing, 90) == 0
    assert gate.score(passing, 95) == 1
    assert "below the required" in capsys.readouterr().err
    assert gate.score({"a": "timeout", "b": "suspicious", "c": "no tests"}, 60) == 0


def test_combine(tmp_path: Path) -> None:
    one, two = tmp_path / "one.txt", tmp_path / "two.txt"
    one.write_text("a.x_f__mutmut_1: killed\n", encoding="utf-8")
    two.write_text("b.x_g__mutmut_1: survived\n", encoding="utf-8")
    assert gate.combine([one, two], 2) == {
        "a.x_f__mutmut_1": "killed",
        "b.x_g__mutmut_1": "survived",
    }
    with pytest.raises(ValueError, match="expected 3 shard result files"):
        gate.combine([one, two], 3)
    two.write_text("a.x_f__mutmut_1: killed\n", encoding="utf-8")
    with pytest.raises(ValueError, match="reported twice"):
        gate.combine([one, two], 2)


def test_main_patterns(capsys: pytest.CaptureFixture[str]) -> None:
    assert gate.main(["patterns", "--shards", "6", "--index", "0"]) == 0
    printed = capsys.readouterr().out.split()
    owner = gate.shard_of(gate.modules(), 6)
    assert printed == gate.patterns(owner, 0)
    with pytest.raises(SystemExit):
        gate.main(["patterns", "--shards", "6", "--index", "6"])


def test_main_collect_and_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    owner = gate.shard_of(gate.modules(), 2)
    first = next(m for m in sorted(owner) if owner[m] == 0)
    second = next(m for m in sorted(owner) if owner[m] == 1)
    lines = [f"    {first}.x_f__mutmut_1: killed", f"    {second}.x_g__mutmut_1: not checked"]
    monkeypatch.setattr(gate, "mutmut_results", lambda: lines)
    out = tmp_path / "shard-0.txt"
    assert gate.main(["collect", "--shards", "2", "--index", "0", "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == f"{first}.x_f__mutmut_1: killed\n"
    other = tmp_path / "shard-1.txt"
    other.write_text(f"{second}.x_g__mutmut_1: killed\n", encoding="utf-8")
    assert gate.main(["--min-score", "100", "--shards", "2", "--from", str(out), str(other)]) == 0
    # without --from the gate reads mutmut directly, where the second mutant was never run
    assert gate.main(["--min-score", "0"]) == 1
    assert "not checked" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        gate.main(["--from", str(out)])


def test_configured_min_score() -> None:
    assert 90 <= gate.configured_min_score() <= 100


def test_workflow_runs_every_shard() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    shards = re.search(r"shard: \[([\d, ]+)\]", text)
    assert shards is not None
    indices = [int(i) for i in shards[1].split(",")]
    count = len(indices)
    assert indices == list(range(count))
    assert text.count(f"--shards {count}") == 3
    assert "name: mutation testing (score gate)" in text  # the check main's ruleset requires
