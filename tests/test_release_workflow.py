"""The release workflow stays dormant until enabled, and attests before it uploads (ADR 0008)."""

import re
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github").is_dir())
WORKFLOW = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
GATE = "vars.RELEASES_ENABLED == 'true' && github.repository != 'fregster/FT991-A-firmware'"


def _jobs() -> dict[str, str]:
    body = WORKFLOW.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([a-z-]+):\n", body, flags=re.MULTILINE)[1:]
    return dict(zip(parts[::2], parts[1::2], strict=True))


def _condition(job: str) -> str:
    match = re.search(r"^    if: (>-\n(?:      .+\n)+|.+\n)", job, re.MULTILINE)
    assert match is not None
    return " ".join(match[1].removeprefix(">-").split())


def test_every_job_is_gated_on_the_variable_and_off_in_the_firmware_repo() -> None:
    jobs = _jobs()
    assert set(jobs) == {"release-please", "assets"}
    for name, job in jobs.items():
        assert _condition(job).startswith(GATE), name


def test_the_trigger_is_main_only() -> None:
    assert "on:\n  push:\n    branches: [main]\n" in WORKFLOW
    assert "permissions: {}\n" in WORKFLOW


def test_attestation_comes_before_the_upload() -> None:
    steps = _jobs()["assets"]
    attest = steps.index("uses: actions/attest-build-provenance@")
    upload = steps.index("gh release upload")
    assert attest < upload


def test_only_the_dry_run_variable_may_let_attestation_fail() -> None:
    assert WORKFLOW.count("continue-on-error") == 1
    assert "continue-on-error: ${{ vars.ALLOW_UNATTESTED == 'true' }}\n" in WORKFLOW


def test_the_variables_are_documented() -> None:
    for doc in ("docs/release/DRY-RUN.md", "docs/release/README.md"):
        text = (ROOT / doc).read_text(encoding="utf-8")
        assert "RELEASES_ENABLED" in text, doc
        assert "ALLOW_UNATTESTED" in text, doc
