- In review: `tools/bench/gen_rounds.py` generates the bench-round checklists
  (`docs/bench/round-*.md`), so they are reproducible and no longer depend on a scratch
  script.
  - Safety blocks come from `docs/bench/TEMPLATE.md`; build commands and pins come from
    `release/products.toml`, so neither can drift from the checklists.
  - `--check` reports stale checklists, and `tests/test_gen_rounds.py` requires the
    committed files to match the generator byte for byte.
- Effect on open PRs that change a round checklist (#208 rx-state-bits, WS8's New-layout
  PR 2): once this merges, they change `tools/bench/gen_rounds.py` and regenerate, rather
  than editing `round-*.md`.
