# ADR 0009: Generated TFT images: a vendored OFL font and a stdlib rasteriser

- Status: Proposed (not yet accepted by the maintainer)
- Date: 2026-12-02

## Context

The New layout (`analysis/tft/scope_layouts.md` §7.4–§7.5, issue #82) needs images that
come from no stock image:

- VFO-A and VFO-B digits and a small label font, in Saira (SIL OFL 1.1);
- arc-meter scale artwork: arc, ticks and labels, inside 126×50.

Derived images (`[[image]]`, PR #96) start from a stock image, so they cannot make these.
Two things need deciding:

1. where the font comes from;
2. what draws it.

Hard rule 1 forbids committing Yaesu or third-party *firmware*. It does not cover fonts.
ADR 0001 is about vendor binaries we must not execute. A font file is data, and nothing
executes it.

The production package is standard-library only (ADR 0002, ADR 0004), with no network
access (import-linter).

### Font source: options

1. **Vendor** the font files and their licence in the repository, each pinned by SHA-256.
2. **Fetch** them at build time from a pinned URL and hash. The package may not open
   sockets, so this needs a separate tool step and a cache. Builds are no longer offline,
   and the build would depend on a third-party URL staying up.
3. **Commit pre-rendered glyph bitmaps** as text. This is reviewable, but it is a
   generated artefact that is out of date as soon as a size changes. Bitmaps of 25 px
   glyphs also run into the guard's 512-byte hex rule.

### Rasteriser: options

1. **Pillow plus FreeType** as a runtime dependency. This breaks the stdlib-only runtime
   (ADR 0002) for one feature.
2. **Pillow in `lab/`**, with images rendered there and committed. This runs into the
   same objection as option 3 above.
3. **A small TrueType reader and anti-aliased scan-line rasteriser in `src/ft991a/`.**
   It needs only `glyf`/`loca`/`cmap` format 4/`hmtx`, quadratic outlines and the
   non-zero winding rule, and is held to every production gate.

## Decision

**Font: option 1 (vendor).**

- The files are `assets/fonts/saira/Saira-Italic.ttf` (digits) and
  `assets/fonts/saira/Saira-Medium.ttf` (labels), with `assets/fonts/saira/OFL.txt` and a
  README giving:
  - the upstream (googlefonts/Saira, commit 1916f2a5, the same as Omnibus-Type/Saira);
  - the file paths;
  - the SHA-256 of each file.
- The files are about 110 KB each and unmodified. OFL 1.1 allows redistribution with the
  licence. Saira declares no Reserved Font Name.
- `src/ft991a/fonts.py` pins each font by SHA-256. A build refuses a font file whose hash
  differs.
- The fonts are git data files, not part of the wheel. The build takes the repository
  root, as it already does for evidence links.
- Rendered bitmaps in a built image are output of the font, not Font Software, so the OFL
  puts no condition on them (OFL FAQ 1.1–1.3). The built image is never committed anyway.

**Rasteriser: option 3.**

- `src/ft991a/glyphs.py` reads TrueType outlines (simple and composite glyphs) and
  rasterises them with 4×4 supersampled coverage. The result is blended between a
  foreground and a background RGB565 colour.
- It uses floating point only for curve flattening and coverage, and it is deterministic:
  IEEE-754 double arithmetic in a fixed order. Tests pin the SHA-256 of rendered output,
  so a platform difference would fail CI.

**Record kind `[[generated]]`.** It has the same placement, `sha256`, `slot`/`retarget`,
`encoding` and `key` keys as `[[image]]`, but `generator` and `params` replace `source`
and `transforms`. There are two generators:

- `glyph-strip`:
  - `params`: font, pixel height, characters, foreground and background colours,
    optional cell width; the background may be `"key"` (transparent, keyed-rle, with
    optional `matte` for anti-aliased edges), as WS8 asked for text on tiles and badges;
  - output: one image of fixed-width cells, left to right, so code finds glyph i at x =
    i × cell width.
- `arc-scale`:
  - `params`: art size, centre, radius, start and end angle, arc thickness and colour,
    ticks (values and lengths), labels (text and value), label font and size, and the
    needle's inner and outer radius.
  - The generator also returns the geometry it drew: label and tick bounding boxes, and
    the needle end points at both extremes.

**WS8's layout rules** (`scope_layouts.md` §7.5) are checked by the build and by a host
test, not only by a test:

- every label and tick lies inside the art with at least 1 px margin;
- the needle ends stay inside at both sweep extremes;
- no two label boxes overlap.

A record that breaks a rule is refused with the offending label named.

## Consequences

- About 230 KB of font data enters the repository. The guard's 256 KiB per-file limit
  still holds. The guard and the gitleaks configuration accept `assets/fonts/**/*.ttf`,
  and only files whose hash is pinned in `fonts.py`.
- The rasteriser's anti-aliasing will not match FreeType's hinting. At 11–25 px the
  difference is visible only side by side; WS8 judges it on the bench photo.
- A new font, weight or generator needs a PR: the hash pin, the licence file, tests and a
  README entry. Changing fonts needs no new ADR as long as the licence is OFL 1.1 or more
  permissive.
- If Saira is ever withdrawn upstream, nothing changes for us, because the files are
  vendored.
