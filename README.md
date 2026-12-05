# ft991a — open tooling for Yaesu FT-991A firmware

> **Better receive, a better screen, and always a way back, for the FT-991A you already own.**
>
> - **Quieter receive, chosen per mode:** Wiener noise reduction for voice, a retuned
>   low-delay filter for CW and data, and a menu to choose.
> - **A waterfall you can read:** 64 colour steps instead of 29, an adjustable level
>   window, smoothed or peak-hold trace, and spans down to 5 kHz.
> - **Your screen, your way:** tap the scope to cycle five layouts, or switch to the New
>   layout with arc-meter needles and tap-to-toggle tiles.
> - **Safe by design:** you build the image yourself from Yaesu's own files, it must match
>   the tested image byte for byte, and Yaesu's own updater takes you back to stock.
>
> **[What's new](docs/user/WHATS-NEW.md)**: every change, its benefits and trade-offs,
> and its status. **[Install guide](docs/user/INSTALL.md)**: install and go back to
> stock. Not released yet: release 1 is awaiting bench sign-off, and most final-release
> features are proven in tests and emulators only.

Tools and documented reverse engineering for the Yaesu FT-991A main-CPU firmware (Renesas
H8SX, `.SFL`) and DSP firmware (TI C674x, `.dat`). The goal is to add capabilities
(a better DNR, new menu items, new CAT commands) as small, reviewable, reversible patches
on top of the official Yaesu firmware.

> **Unofficial and experimental.** Not affiliated with or endorsed by Yaesu Musen.
> Flashing modified firmware can damage your radio and voids its warranty. Read
> [SAFETY.md](SAFETY.md) before flashing anything.

## No firmware in this repository

This repository contains **no Yaesu firmware, flashers or decoded images**, and never will
([ADR 0001](docs/adr/0001-no-vendor-binaries.md)). You download the official release from
Yaesu yourself. The tools recognise the supported stock files by SHA-256
([`known_files.py`](src/ft991a/known_files.py)) and refuse to build from anything else.

| File | Version | SHA-256 |
|---|---|---|
| `AH067_V0207.SFL` (MAIN) | V02.07 | `17e24a1a…4622cd` |
| `AH067_V0112.dat` (DSP) | V01.12 | `56e94400…03dc2c5` |
| `TFT_AH067M_V02-00.bin` (display) | V02.00 | `7df2119c…4582fd4` |

## Quick start

```sh
uv sync                        # Python >= 3.12
uv run pre-commit install --install-hooks   # all gates on commit; mutation testing on push
uv run ft991a identify path/to/AH067_V0207.SFL
uv run ft991a verify   path/to/AH067_V0207.SFL path/to/AH067_V0112.dat path/to/TFT_AH067M_V02-00.bin
uv run ft991a extract  path/to/AH067_V0112.dat /tmp/dsp_l2.bin   # local analysis only
```

`python -m ft991a …` runs the same commands, for when the `ft991a` script is not on `PATH`
(common on Windows).

Run the golden tests against your own copies of the stock files:

```sh
FT991A_FIRMWARE_DIR=~/Downloads/ft991a uv run pytest
```

## Repository map

| Path | What |
|---|---|
| `src/ft991a/` | The library and CLI: `.SFL` codec, S-records, MAIN and DSP image models, firmware guard |
| `tests/` | Unit and property tests on synthetic data (run in CI), golden tests on real files (local) |
| `docs/user/` | **For radio owners:** [what's new](docs/user/WHATS-NEW.md) and the [install guide](docs/user/INSTALL.md) |
| `docs/PROGRAM.md` | **Program of work**: phases, exit gates, scope |
| `docs/workstreams/` | Workstream briefs (WS1–WS9) for director agents, with ownership and gates |
| `CLAUDE.md` | Rules every agent working in this repo follows |
| `docs/adr/` | Architecture decision records |
| `analysis/` | Reverse-engineering lab notebook: findings (`NOTES.md`) and exploratory scripts |

## Quality bar

Every change reaches `main` through a pull request and must pass:

- `ruff` (all rules), `ruff format`, `mypy --strict`;
- `pytest` with **100 % branch coverage**, Hypothesis property tests and a
  **mutation-score gate**;
- import-linter layering, project Semgrep rules, `gitleaks` and the firmware guard;
- zizmor and actionlint on the workflows;
- CodeQL, dependency review and `pip-audit`.

Tests run in CI on Linux and Windows, and locally on every commit (macOS for the maintainer). See [CONTRIBUTING.md](CONTRIBUTING.md),
[SECURITY.md](SECURITY.md) and [ADR 0003](docs/adr/0003-security-and-quality-gates.md).

## Licence

The code is MIT-licensed ([LICENSE](LICENSE)). It covers this project's own code and
documentation only, not Yaesu's firmware.
