# Contributing

## Setup

```sh
uv sync
uv run pre-commit install
```

## Definition of done (every change)

- [ ] `uv run pre-commit run --all-files` passes: ruff (all rules), ruff format, mypy
      `--strict`, pytest with 100 % branch coverage, gitleaks, and the firmware guard.
- [ ] New behaviour has tests. Parsers and encoders also have Hypothesis round-trip
      properties. Bug fixes come with a regression test that failed before the fix.
- [ ] Golden tests pass locally against the real stock files
      (`FT991A_FIRMWARE_DIR=... uv run pytest`). Say so in the PR.
- [ ] Every claim about the firmware (an address, a table or the meaning of a routine) is
      recorded in `analysis/*/NOTES.md` and tagged **verified**, **inferred** or
      **unverified**. A firmware patch may rely only on verified facts.
- [ ] Significant design choices get an ADR in `docs/adr/`.
- [ ] No firmware, flasher, decoded image or full disassembly is committed. Short quoted
      excerpts in notes are fine.

## Commits and branches

- Work on a branch and merge to `main` through a pull request with CI green.
- Use [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`,
  `docs:`, `test:`, `chore:`, `re:` for reverse-engineering notes).
- One logical change per commit.

## Firmware patches (from Phase 1)

Each patch names its stock base by SHA-256 and lists the **expected original bytes** at
every address. The build refuses to apply a patch if those bytes differ. This means a
patch can never be applied silently to the wrong firmware.
