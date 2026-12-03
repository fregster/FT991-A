# ADR 0010: The release bundle carries the pinned fonts its generated images draw with

- Status: accepted (2026-12-03, maintainer)
- Date: 2026-12-02
- Amends: [ADR 0008](0008-release-bundle.md) (what a bundle may hold)

## Context

ADR 0009 vendors Saira (SIL OFL 1.1) under `assets/fonts/` and pins each file by SHA-256
in `src/ft991a/fonts.py`. `ft991a build` reads the fonts a patch set's `[[generated]]`
records name from the repository checkout.

A release user has no checkout. They have the wheel, the bundle and their own stock
files (ADR 0008). The wheel does not hold the fonts, and the bundle could hold only
`.toml`, `.md` and `.json` files. So `ft991a release build` built with no fonts, and any
product with a `[[generated]]` record, such as WS8's New layout, failed with
`font 'saira-italic' is not one of none loaded`.

There were two options:

1. **The bundle carries the fonts.** `release bundle` adds each pinned font a product's
   patch sets draw with, together with its licence and README. `release build` reads them
   from the bundle.
2. **The tool takes them in.** Either the wheel ships the fonts as package data, or
   `release build` gets a `--fonts <dir>` option and the user downloads them separately.

## Decision

Option 1.

- **Manifest.** Each product entry in `release-manifest.json` gets a `fonts` list of
  `{name, path, sha256}`, one per pinned font its patch sets draw with, sorted by name.
  The key is left out when there are none, so existing manifests are unchanged.
- **Bundle.** It holds each recorded font at its pinned path (`assets/fonts/...`),
  together with `OFL.txt` and `README.md` from the same folder. `.txt` joins the allowed
  text types for the licence.
  - The only binary allowed is a `.ttf` that is byte for byte a pinned font, stored at
    its pinned path.
  - Anything else that is binary is still refused.
  - Fonts are about 115 KB each, under the 256 KiB per-file limit.
- **Build.** `release build` accepts only fonts whose `{name, path, sha256}` is exactly a
  pin in the tool it runs. It reads the font from the bundle, checks it against that pin
  (`fonts.parse`) and passes the fonts to the build.
- **Interface for patch-set authors (WS8).** Nothing changes. A `[[generated]]` record
  names a font that is pinned in `fonts.py`. The release tooling works out which fonts a
  product needs from its patch sets; `products.toml` does not list them.

## Consequences

- A bundle on its own builds every product, including generated images. The golden test
  `tests/golden/test_release_bundle_builds.py` builds New layout from a bundle made by
  the release code, with the real stock file.
- Redistribution meets the OFL: the font ships unmodified, with its licence and the
  README that gives its copyright and source. A built image holds rendered bitmaps, not
  Font Software (ADR 0009).
- Because the font is pinned twice (in the manifest and in the tool), a bundle can only
  be built by a tool that pins the same font. A new face or a change of version needs a
  tool release first, which is already true for any new pin.
- The firmware guard is unaffected. Fonts are not firmware and are already committed.
- Option 2 was rejected. Fonts in the wheel would be a second copy outside `assets/`,
  and `--fonts` would add a download step that the hash check would then have to defend.
