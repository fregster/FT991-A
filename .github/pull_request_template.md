## Summary

<!-- What changes and why. Workstream and deliverable, e.g. WS1 D1.1. -->

## Checklist

- [ ] `uv run pre-commit run --all-files` passes locally
- [ ] Golden tests run locally against the real firmware (`FT991A_FIRMWARE_DIR=... uv run pytest`): passed / not applicable
- [ ] Firmware facts used are tagged **verified** in `analysis/*/NOTES.md` (or symbols with drift tests)
- [ ] Only paths owned by this workstream are touched, or shared-file changes are explained below
- [ ] No firmware, flashers, decoded images or long disassembly added
- [ ] Workstream brief `## Status` updated
- [ ] Hardware steps (if any) are a `docs/bench/` procedure for the maintainer; nothing was run on a radio

## Shared-file changes

<!-- known_files.py, pyproject.toml, PROGRAM.md, CLAUDE.md, .github/, .pre-commit-config.yaml: what and why. -->
