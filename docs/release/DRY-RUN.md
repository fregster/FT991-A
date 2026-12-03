# Release dry run (WS9 D9.4 gate)

This procedure exercises the whole release workflow (`.github/workflows/release.yml`,
ADR 0008) once, end to end, in a throw-away repository, before the project's first real
release. Agents wrote it; it needs a maintainer account, because it pushes to a new
repository and merges a pull request there.

## The repository

| | |
|---|---|
| dry-run repository | `fregster/FT991-A-release-test`: private, created empty for this purpose |
| never used | `fregster/FT991-A-firmware`. It holds stock files for the golden tests. It is never given a release workflow run, a release, or a write token; the workflow refuses to run there |

Rules for the dry-run repository:

- **No firmware, ever.** Nothing from `firmware/`, no image, flasher or decoded file. Push
  only from a **fresh clone of GitHub**, never from a working copy that has stock files in
  it (step 2). The release workflow needs no firmware: product hashes are pinned in
  `release/products.toml` and the golden tests check them in this repository's CI.
- Only this procedure pushes to it, and only after the release-workflow pull request is
  merged into `integration` and reviewed.

## 1. Before you start

1. The release-workflow pull request is merged into `integration`. Note the commit:
   `git rev-parse origin/integration`.
2. In the dry-run repository's settings, Actions → General:
   - Actions are allowed;
   - **Allow GitHub Actions to create and approve pull requests** is ticked. release-please
     needs it to open the release pull request.
3. In the dry-run repository's settings, Secrets and variables → Actions → Variables, add:
   - `RELEASES_ENABLED` = `true`. The workflow is dormant without it; it is how the public
     repository stays dormant until this dry run passes;
   - `ALLOW_UNATTESTED` = `true`, **in this repository only**. It lets the attestation
     step fail without stopping the job, in case private repositories on this plan cannot
     store attestations. Step 5 records whether attestation worked.
4. No branch protection is needed in the dry-run repository.

## 2. Push the code (no firmware can come along)

From an empty temporary folder, **not** from your working copy:

```sh
git clone --branch integration https://github.com/fregster/FT991-A.git dry-run
cd dry-run
git ls-files | grep -iE '\.(sfl|dat|bin|exe|hex)$'      # expect: no output
git ls-files -z | xargs -0 uv run ft991a-guard           # expect: no output, exit status 0
git push https://github.com/fregster/FT991-A-release-test.git HEAD:refs/heads/main
```

A fresh clone holds only tracked files, and the firmware guard has checked every one of
them on every commit. **Record** the commit pushed.

## 3. The release pull request

1. In the dry-run repository, Actions: the `Release` workflow runs on the push to `main`.
   **Expect:** the `release-please` job passes and the `assets` job is skipped.
2. Pull requests: release-please has opened `chore(main): release <version>`.
   **Expect:**
   - a new `CHANGELOG.md`. The first run lists the whole history; that is expected;
   - the version raised in `pyproject.toml`, `src/ft991a/__init__.py`, the `ft991a` entry
     of `uv.lock` and `.release-please-manifest.json`, all to the same version. The
     `uv.lock` update is [unverified] until this run. If it is missing, `uv sync --locked`
     fails in step 4: record it.
   **Record:** the pull request number, the version and the four files it changed.
3. Merge the release pull request (squash or merge, either works).

## 4. The release

1. Actions: the `Release` workflow runs on the merge.
   **Expect:** both jobs pass. The `assets` job prints `bundling the ready products: none`,
   because no product has a passing bench log yet, so this is a tools-only release.
2. Releases: `v<version>` exists. **Expect exactly three assets:**
   - `ft991a-<version>-py3-none-any.whl`;
   - `ft991a-patches-<version>.zip`;
   - `SHA256SUMS`.

   Any other file, or any `.bin`, `.SFL`, `.dat` or `.exe`, is a failure.
3. **The tag.** `gh api repos/fregster/FT991-A-release-test/git/ref/tags/v<version>`.
   release-please creates the tag through the GitHub API. **Expect:** it points at the
   merge commit of the release pull request, and that commit shows as **Verified**
   (signed by GitHub) on its page.

## 5. Check the assets as a user would

In a new empty folder, download the three assets
(`gh release download v<version> --repo fregster/FT991-A-release-test`), then:

| check | command | expect |
|---|---|---|
| checksums | `sha256sum -c SHA256SUMS` (macOS: `shasum -a 256 -c SHA256SUMS`) | both `OK` |
| provenance, wheel | `gh attestation verify ft991a-<version>-py3-none-any.whl --repo fregster/FT991-A-release-test` | verified, built by `.github/workflows/release.yml` at the release tag |
| provenance, bundle | the same for `ft991a-patches-<version>.zip` | verified |
| bundle contents | `unzip -l ft991a-patches-<version>.zip` | only `.toml`, `.md` and `.json` files: `SAFETY.md`, `docs/release/README.md`, `release-manifest.json` |
| manifest | `unzip -p ft991a-patches-<version>.zip release-manifest.json` | `"version": "<version>"`, `"products": []` |
| tool | `python -m venv v && v/bin/pip install ft991a-<version>-py3-none-any.whl && v/bin/ft991a --version` | `ft991a <version>` |
| refusal | `v/bin/ft991a release build ft991a-patches-<version>.zip dnr-v2a --stock SHA256SUMS` | exit status 2, `no product 'dnr-v2a'` |

**Attestations in a private repository.** GitHub's documentation says artifact
attestations in private repositories need GitHub Enterprise Cloud [inferred, not checked
on this account]. The workflow attests **before** it uploads. In this repository
`ALLOW_UNATTESTED=true` lets the job go on to the upload if the attestation step fails;
the job's annotations then show the failed step. Record whether attestation worked, and
the message if it did not. In the public repository that variable is never set, so a
failed attestation stops the job and nothing unattested is published. Attestations are
available for public repositories on every plan.

**Maintainer decision (2026-12-03): attestation is accepted as unproven.** The dry run
could not prove it, because a private user-owned repository cannot store attestations
(`logs/dry-run-2026-12-02-2.md`). Releases may be enabled without a proven attestation
run; **the first real release is where attestation is checked**. `ALLOW_UNATTESTED`
stays unset in the public repository, so if attestation fails there, the job stops
before the upload and nothing unattested is published. After that first release, run
the two `gh attestation verify` checks from step 5 against `fregster/FT991-A` and record
the result.

## Known limits to note in the log

- **The release pull request does not trigger CI.** release-please opens it with the
  workflow's `GITHUB_TOKEN`, and GitHub does not start other workflows for events caused
  by that token. In the dry-run repository this does not matter. In the public repository,
  if `main` requires status checks, the release pull request needs one of:
  - a manual re-run of the checks, for example by closing and reopening the pull request;
  - later, a GitHub App token for release-please (a new decision and a workflow change).
- **The first changelog lists the whole history.** Before the first real release, the
  maintainer can set `"bootstrap-sha": "<commit>"` in `release-please-config.json`, so
  that the first changelog starts at that commit.

## 6. Afterwards

- Leave the dry-run repository private. Delete the release and tag only if the
  maintainer wants to repeat the run.
- Write the log (below) and commit it in this repository through a pull request into
  `integration`.
- **Only after the log says PASS**, the maintainer sets `RELEASES_ENABLED=true` in the
  public repository, and never `ALLOW_UNATTESTED` there. A PASS with attestation unproven
  counts (maintainer decision, 2026-12-03); the first real release checks attestation.

## Log

Copy into `docs/release/logs/dry-run-<YYYY-MM-DD>.md`. No personal data: write "maintainer"
or a handle, not a name.

```
# Release dry run <YYYY-MM-DD>

Procedure:             docs/release/DRY-RUN.md at commit <short hash>
Run by:                <role or handle>
Dry-run repository:    fregster/FT991-A-release-test (private)
Commit pushed:         <hash> (origin/integration)

| step | result | notes |
|---|---|---|
| 2 fresh clone, guard clean | | |
| 3.1 release-please job on push | | |
| 3.2 release PR: number, version, files changed (uv.lock?) | | |
| 4.1 both jobs on merge; "ready products: none" | | |
| 4.2 exactly three assets | | |
| 4.3 tag points at the merge commit; commit Verified | | |
| 5 checksums | | |
| 5 attestation step: worked / failed (message) | | |
| 5 attestation, wheel | | |
| 5 attestation, bundle | | |
| 5 bundle contents and manifest | | |
| 5 wheel installs; --version | | |
| 5 release build refusal | | |

Variables set:         RELEASES_ENABLED=true, ALLOW_UNATTESTED=true (dry-run repository only)
Result:                PASS / FAIL
Problems found:        <none / list, with the workflow run URL>
```
