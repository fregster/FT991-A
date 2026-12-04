# Contributing

## Setup

```sh
uv sync
uv run pre-commit install --install-hooks   # pre-commit and pre-push hooks
```

## Definition of done (every change)

- [ ] `uv run pre-commit run --all-files` passes: ruff (all rules), ruff format, mypy
      `--strict`, import-linter, Semgrep rules, pytest with 100 % branch coverage,
      gitleaks, zizmor, actionlint and the firmware guard.
- [ ] The mutation score has not fallen. CI enforces it on every batch into `main`; run it
      yourself with `uv run pre-commit run --hook-stage manual mutation` when you change
      `src/ft991a/` heavily. If you add tests that raise it, raise `min_score` in
      `pyproject.toml`.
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

- Work on a branch and open a pull request into **`integration`**. Integration pull
  requests run the quick checks (pre-commit, tests, dependency audit, golden tests) and
  are squash-merged without needing to be up to date with the base, so several can land
  quickly.
- The coordinator batches `integration` into **`main`** through a pull request that runs
  every gate, including the mutation score and CodeQL, on the combined code. Batches
  are merge commits, so the two branches keep a shared history. `main` refuses force
  pushes and direct commits; a local hook also refuses direct commits to it.
- Integration pull requests merge once every check passes; the Windows test job is a
  required check on `integration` as well as `main`. Pushes to `integration` run CI too
  (all jobs except the mutation gate), so a squash merge that breaks the combined code
  shows up at once. Unresolved review threads block only batches into `main`.
- The mutation gate is not a push hook: it runs in CI on batches into `main`, and by hand
  with `uv run pre-commit run --hook-stage manual mutation`. CI splits the mutants into
  eight parallel shards by module (`tools/mutation_gate.py patterns`), and the required
  "mutation testing (score gate)" job scores all shards together, so the threshold is the
  same as for one unsharded run.
- **No stacked pull requests.** Branch every PR from `origin/integration`. If work depends
  on an unmerged PR, wait for it to merge (they merge within minutes of going green) or
  fold the two into one PR.
- **No edits to shared status docs.** PRs do not edit the `## Status` section of a brief,
  `docs/bench/README.md` tables or `docs/bench/PLAN.md` "Waiting for a merge". Add a
  status note to `docs/status/` instead (see its README); the coordinator folds the notes
  into those files once per batch.
- Use [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`,
  `docs:`, `test:`, `chore:`, `re:` for reverse-engineering notes).
- One logical change per commit.

## Firmware patches (from Phase 1)

Each patch names its stock base by SHA-256 and lists the **expected original bytes** at
every address. The build refuses to apply a patch if those bytes differ. This means a
patch can never be applied silently to the wrong firmware.
