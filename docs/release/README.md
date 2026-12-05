# Using a release

A release of this project contains **tools and patch sets, never firmware images**. You
build the image yourself, on your own PC, from the official files you download from
Yaesu, and you flash it with Yaesu's own updater. The design is in
[ADR 0008](../adr/0008-release-bundle.md). Read [`SAFETY.md`](../../SAFETY.md) first; it
ships in the bundle too.

Radio owners: the step-by-step [install guide](../user/INSTALL.md) covers the same steps
in plain English, with the flashing order and the way back to stock.

## What you download

From the release page on GitHub:

| file | what |
|---|---|
| `ft991a-<version>-py3-none-any.whl` | the `ft991a` tool (Python 3.12 or newer) |
| `ft991a-patches-<version>.zip` | the bundle: `release-manifest.json`, the patch sets, this guide, `SAFETY.md`, and the pinned OFL fonts that generated display images draw with, plus their licence ([ADR 0010](../adr/0010-bundle-carries-fonts.md)) |
| `SHA256SUMS` | the SHA-256 of the two files above |

From the FT-991A product page on yaesu.com (Files tab), the official firmware and
updater for the chip you want to change. Keep them: they are also your way back.

## Which products

You flash one image per chip, so **choose one product per chip**. For most users that is
the bundles:

| product | chip | release | what it holds |
|---|---|---|---|
| `main-bundle` | MAIN | 1 | scope spans 5/10/20 kHz, vendor CAT `YI`, the menu extension (no new item yet) |
| `dsp-bundle` | DSP | 1 | DNR v2 stage A: the FTDX10 DNR parameters and −10/+10 dB scaling |
| `tft-bundle` | TFT | 1 | 64-step waterfall, full-range window, averaged trace |
| `main-final` | MAIN | final | release 1 plus DNR/DNF menus, display menus, scope settings, opt-in extended TX, New-layout tile keys, PO in TX |
| `dsp-final` | DSP | final | DNR v2 stage B (Wiener NR for voice) and the new DNF |
| `tft-final` | TFT | final | release 1 plus the scope layouts and the extended-TX indicator |

The release-1 bundles are safe with the stock image or a release-1 bundle in the other
two chips. The three final products go together: install all three, or none.

## 1. Check the download

```sh
sha256sum -c SHA256SUMS                    # Linux; macOS: shasum -a 256 -c SHA256SUMS
gh attestation verify ft991a-patches-<version>.zip --repo fregster/FT991-A
gh attestation verify ft991a-<version>-py3-none-any.whl --repo fregster/FT991-A
```

On Windows, compare `Get-FileHash -Algorithm SHA256 <file>` with `SHA256SUMS` by eye.
The attestation shows that GitHub's release workflow built the file from this
repository. If any check fails, stop.

## 2. Install the tool

```sh
python -m pip install ft991a-<version>-py3-none-any.whl
```

## 3. Check your stock file

```sh
ft991a identify <your stock file>
```

It must name the file the product needs: MAIN `AH067_V0207.SFL` (V02.07), DSP
`AH067_V0112.dat` (V01.12) or TFT `TFT_AH067M_V02-00.bin` (V02.00). The products list
in `release-manifest.json` gives each product's `base_sha256`.

## 4. Build the image

```sh
ft991a release build ft991a-patches-<version>.zip <product> --stock <your stock file> -o out
```

The tool refuses, and writes nothing, unless:

- your stock file has the SHA-256 the product was made for;
- every patch set in the bundle has the SHA-256 the manifest records;
- every font the product draws with is in the bundle and is the file the tool pins;
- the image it builds has exactly the SHA-256 of the image the maintainer tested on the
  bench (`output_sha256`).

It prints that SHA-256. Compare it with the release notes. `out/` then holds the image,
with the stock file's name, and `manifest.json`.

## 5. Flash it

Flash **one chip at a time**, with the official updater, as in the project's bench
procedures `flash-main`, `flash-dsp` or `flash-tft` (`docs/bench/` in the repository).
Before flashing, check the updater's own SHA-256 against those procedures, save your
memories and settings (a MAIN update resets them), use a stable 13.8 V supply, and never
interrupt a write. After flashing, run the ten-minute `smoke-test` procedure.

## 6. Roll back

Flash the **official stock file** for that chip with the same official updater, the same
way. That returns the chip to stock. Do this at once if the audio is distorted or drops
out, the display, menus or CAT behave strangely, or the radio does not boot normally
(`SAFETY.md`).

## For the maintainer: making a release

```sh
uv run ft991a release check                         # which products are ready
uv run ft991a release bundle <products> --version <version> -o dist
```

Normally the release workflow (`.github/workflows/release.yml`) does this: release-please
keeps a release pull request open on `main`; merging it creates the GitHub-signed tag and
the release, and the workflow attaches the wheel, the bundle of the **ready** products
(`release bundle --ready`; none ready gives a tools-only release), `SHA256SUMS` and
build-provenance attestations. [`DRY-RUN.md`](DRY-RUN.md) runs that flow once in a test
repository.

Two repository variables (Settings → Secrets and variables → Actions → Variables) control
the workflow:

| variable | where | effect |
|---|---|---|
| `RELEASES_ENABLED` | the dry-run repository; the public repository **only after the dry-run log says PASS** | both jobs run only when it is `true`. Without it, the workflow is dormant: a merge into `main` opens no release PR and creates no tag |
| `ALLOW_UNATTESTED` | the private dry-run repository only, **never** the public one | `true` lets the attestation step fail without stopping the job (private repositories may need GitHub Enterprise Cloud for attestations). Without it, a failed attestation stops the job before the upload, so unattested assets are never published |

`release check` lists every product in `release/products.toml` as ready or blocked, and
why: a patch set that is missing or invalid, a bench procedure without a committed log
saying `Result: PASS`, or a required product left out. `release bundle` refuses unless
the products named are ready, checks every evidence link, and writes a reproducible zip
that holds only `.toml`, `.md`, `.json` and `.txt` text files plus pinned fonts. A
font goes in only as the exact pinned `.ttf` at its pinned path (ADR 0010).

### The bundles

Each product ships only when the stock baseline (`docs/bench/round-a-stock.md`) and its
own round checklist (`round-b-<chip>` or `round-c-<chip>`) have a log that says
`Result: PASS`. `docs/bench/PLAN.md` runs them as one round: stock, release 1, final.
Release 1 does not wait for the final round.
