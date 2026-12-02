# Workstreams: how director agents operate

The program (`docs/PROGRAM.md`) is split into workstreams. Each one is run by a
**director**: an agent that owns the workstream end to end. A director may start its own
sub-agents for parallel or narrow tasks, but it stays accountable for the result.

## Starting a director

Give the agent this prompt, with `<N>` filled in:

> You are the director for workstream WS<N> of the FT-991A firmware project in
> `<path to your checkout or worktree>`. Read `CLAUDE.md`, `docs/PROGRAM.md`,
> `docs/workstreams/README.md` and `docs/workstreams/WS<N>-*.md`, then deliver the next
> unfinished deliverable in your brief. Work on a `ws<N>-<slug>` branch and open a PR
> into `integration` (not `main`) when the deliverable meets its gate. Add a status note under `docs/status/`
> in the same PR (never edit the shared Status sections or bench tables directly). Report what you delivered, what is verified, and what is blocked.

A workstream can be started when **every dependency listed in its brief is met**, or
when the deliverable you are asking for is marked "can start now".

## Index

| WS | Name | Phase | Can start now? | Depends on |
|---|---|---|---|---|
| [WS1](WS1-toolchain-and-builds.md) | Toolchain, patch format and builds | 1 | **yes** | — |
| [WS2](WS2-dsp-map.md) | FT-991A DSP map | 2 | **yes** | — |
| [WS3](WS3-main-map.md) | FT-991A MAIN map | 2 | **yes** | — |
| [WS4](WS4-dnr-v2-stage-a.md) | DNR v2 stage A (FTDX10 parameters) | 3 | partly (spec) | WS1 patch format; WS2 DNR hook |
| [WS5](WS5-dsp-algorithm-lab.md) | DSP algorithm lab (Wiener NR, DNF, AGC, contour, APF) | 3 | **yes** | — |
| [WS6](WS6-dsp-integration.md) | DSP integration (C on the C674x) | 3 | partly (toolchain spike) | WS1, WS2, WS5 |
| [WS7](WS7-cat-and-menu.md) | CAT and menu, including extended TX | 4 | partly (design) | WS3; CAT catalogue |
| [WS8](WS8-scope-and-display.md) | Scope, TFT and audio spectrum | 3–4 | partly (D8.1 selection) | WS1; WS3; WS2 for audio spectrum |
| [WS9](WS9-validation-and-release.md) | Validation, bench tests and release | 5 | **yes** (harness) | — |
| [WS10](WS10-performance.md) | Performance: bit-identical speedups, idle, responsiveness | 3–4 | after firmware access (D10.0) | WS1; WS6 hook; WS8 for TFT items; WS9 |
| [WS11](WS11-dsp-features.md) | DSP features: NLMS DNR, three-section APF, Wiener + LMS, manual notch | 3 | **yes** (lab and analysis) | WS5; WS6 stage-B image; WS7; WS10 D10.1 method, D10.9 for BOTH; WS9 |

```mermaid
graph LR
  WS1[WS1 toolchain & builds] --> WS4[WS4 DNR v2 stage A]
  WS2[WS2 DSP map] --> WS4
  WS1 --> WS6[WS6 DSP integration]
  WS2 --> WS6
  WS5[WS5 algorithm lab] --> WS6
  WS3[WS3 MAIN map] --> WS7[WS7 CAT & menu]
  WS2 --> WS8[WS8 scope & display]
  WS3 --> WS8
  WS4 --> WS9[WS9 validation & release]
  WS6 --> WS9
  WS7 --> WS9
  WS8 --> WS9
  WS6 --> WS10[WS10 performance]
  WS8 --> WS10
  WS10 --> WS9
  WS5 --> WS11[WS11 DSP features]
  WS6 --> WS11
  WS10 --> WS11
  WS11 --> WS9
```

## Rules of engagement

1. **Ownership.** Each brief lists the paths the workstream owns. Write only there.
   Shared files are `src/ft991a/known_files.py`, `pyproject.toml`, `docs/PROGRAM.md`,
   `CLAUDE.md`, `.pre-commit-config.yaml` and `.github/`. Change them only in a small,
   separate PR that says why. This keeps parallel PRs free of conflicts.
2. **Cross-workstream requests.** Open a GitHub issue titled `[WS<from>→WS<to>] <ask>`.
   Do not edit another workstream's files or brief.
3. **Branches and PRs.** Use `ws<N>-<slug>` branches, with one PR per deliverable into
   the `integration` branch, CI green and the template checklist filled in. Base every
   PR on `origin/integration`; never stack PRs on each other. The coordinator batches `integration` into `main`. Directors never merge; the maintainer,
   or the coordinating agent with the maintainer's authorisation, reviews and merges.
4. **Status.** Each PR adds a note to `docs/status/` (what is done, what is next, what is
   blocked). The coordinator folds the notes into the `## Status` section of each brief
   once per batch; that section is what other directors read to learn your progress.
5. **Evidence.** New firmware facts go into the right `analysis/*/NOTES.md`, tagged
   verified, inferred or unverified. Facts a patch depends on must be verified, and
   machine-checked where possible (see WS1's symbol drift tests).
6. **No hardware.** Anything needing the radio becomes a written procedure in
   `docs/bench/` (WS9 owns the format) for the human to run. Results come back as a
   committed log.
7. **Escalate decisions.** Licensing, scope or safety questions, and anything that would
   change an ADR, go to the human maintainer as a question. Do not decide them alone.

## Brief template

Every `WS<N>-*.md` has these sections: **Goal, Why, Inputs, Owns (paths),
Depends on, Deliverables (each with a gate), Approach notes, Risks and open questions,
Status.**
