# ADR 0008: Release bundle: tools and patch sets, built by the user from their own stock files

- Status: accepted (2026-12-02, maintainer)
- Date: 2026-12-02

## Context

`SAFETY.md` and ADR 0001 forbid redistributing Yaesu firmware, Yaesu flashers or any image
that contains Yaesu code. A user therefore cannot download a ready image: they must build
it on their own PC, from the stock files they downloaded from Yaesu, and flash it with
Yaesu's own updater. WS9 D9.4 asks for a release pipeline whose assets are tools and patch
sets only, with semantic versions, a changelog, signed tags and build provenance.

Three things must hold for a user who is not a developer:

1. they get exactly the patch sets the maintainer bench-tested, not whatever is on a
   branch;
2. the image they build is byte-identical to the image the maintainer flashed on the
   bench, and the tool tells them so before they flash;
3. the way back to stock is the official updater with the official file, as in the bench
   procedures.

The repository already has the pieces: `ft991a build` (deterministic, refuses a wrong
base), `manifest.json`, the hash-pinned bench procedures, the firmware guard, and bench
logs in `docs/bench/logs/`.

## Decision

### What a release is

A **product** is one image a user can build: a target chip, an ordered list of patch
sets, the SHA-256 of the image they produce from the pinned stock file, and the bench
procedures whose passing logs make it releasable. Products are listed in
`release/products.toml` (WS9 owns it; a product's owner workstream proposes its entry).

```toml
[[product]]
name = "dnr-v2a"
version = "1.0.0"                    # semantic version of the product, not of the tool
description = "DNR v2 stage A: FTDX10 parameters and scaling on the stock LMS"
target = "dsp"
patch_sets = ["patches/dnr-v2a/dnr-v2a.toml"]
output_sha256 = "f7bbffbf…"           # the image bench-tested in dnr-v2a
bench = ["dnr-v2a"]                   # procedures that must have a PASS log
requires = []                         # products that must ship in the same release
```

`requires` encodes pairings the maintainer has decided: extended TX's MAIN product
requires the TFT product that draws its indicator (`SAFETY.md`: no release without the
indicator).

### What a user downloads

One release on GitHub has these assets, and nothing else:

| asset | what |
|---|---|
| `ft991a-<ver>-py3-none-any.whl` | the tool (standard library only; `[cat]` extra optional) |
| `ft991a-patches-<ver>.zip` | the bundle: `release-manifest.json`, the patch sets of every product, their READMEs, `SAFETY.md` and the user guide |
| `SHA256SUMS` | the SHA-256 of the two files above |
| provenance attestations | GitHub build-provenance attestations for the wheel and the bundle |

`ft991a release bundle` writes the zip deterministically (fixed timestamps and order) and
refuses any file the firmware guard flags, and any file that is not `.toml`, `.md` or
`.json` (amended by [ADR 0010](0010-bundle-carries-fonts.md): also `.txt` licences, and the
pinned fonts that generated images draw with). A release can only contain products whose bench procedures have a committed log
with `Result: PASS` (`ft991a release check`), and whose `requires` are in the same
release.

### How a user builds and checks an image

```sh
ft991a release build release-manifest.json dnr-v2a --stock AH067_V0112.dat -o out
```

The command refuses unless the stock file's SHA-256 is the product's base, and unless
every patch set in the bundle has the SHA-256 recorded in the manifest. It then builds
and refuses again unless the image's SHA-256 equals `output_sha256`. It prints that hash
so the user can compare it with the release notes before flashing. The user flashes with
the official updater, following the bench procedure's flash steps that ship in the user
guide; the rollback is the official stock file through the same updater.

`ft991a release build` does not check evidence links (the bundle does not carry the
`analysis/` notes); that was done when the maintainer built the release, and the patch
set hashes tie the user's files to that check.

### Versions, changelog, tags and provenance

- The tool keeps its semantic version in `pyproject.toml`; each product has its own
  semantic version in `products.toml`. A change to a product's patch sets or its
  `output_sha256` needs a new product version.
- release-please writes the changelog and the release pull request from Conventional
  Commits, and creates the version tags. **Tags are GitHub-signed** (maintainer,
  2026-12-02): release-please creates them through the GitHub API, and no personal key is
  used. Together with the build-provenance attestations, this ties every release asset to
  the workflow run and the commit that built it.
- The release workflow runs on a version tag: it builds the wheel and the bundle, runs
  `ft991a release check`, writes `SHA256SUMS`, attests provenance, and publishes the
  release. It never sees firmware: `output_sha256` values come from the golden tests,
  which build every product from the real stock files.

## Consequences

- A user can only build what the maintainer bench-tested, byte for byte, and is told so
  before flashing.
- Every product's `output_sha256` is pinned twice (bench procedure and `products.toml`);
  a golden test keeps them equal.
- A product with no passing bench log cannot ship, so today's `products.toml` holds
  candidates only.
- The workflow (`.github/workflows/release.yml`) is a shared file and comes in its own PR.

## Decisions taken with this ADR (maintainer, 2026-12-02)

- **Signed tags:** GitHub-signed tags created by release-please, plus build-provenance
  attestations. No personal key.
- **Dry run:** the D9.4 gate needs a tagged dry run in a fork or test repository. Where it
  runs is still being decided; the workflow must not depend on it.
