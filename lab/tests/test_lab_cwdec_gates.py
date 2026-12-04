from pathlib import Path

from ft991a_lab import cwdec_gates as g

REPORT = Path(__file__).resolve().parents[1] / "reports" / "cwdec-gates.md"


def test_gates_are_proposed_and_unique() -> None:
    assert g.STATUS == "PROPOSED"
    ids = [gate.gate_id for gate in g.GATES]
    assert len(set(ids)) == len(ids)


def test_report_table_matches_the_code() -> None:
    text = REPORT.read_text(encoding="utf-8")
    start = text.index("<!-- generated: cwdec_gates.markdown_table() -->\n")
    end = text.index("<!-- end generated -->")
    table = text[start:end].split("\n", 1)[1]
    assert table == g.markdown_table()


def test_passes_and_limit_text() -> None:
    gate = g.GATES[0]
    assert gate.passes(gate.limit)
    assert not gate.passes(gate.limit + 0.001)
    assert gate.limit_text() == "CER ≤ 2%"
