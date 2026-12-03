# WS1: Toolchain, patch format and builds

## Goal

Make firmware changes **declarative, verified and reproducible**: a patch-set format, a
`ft991a build` command with a build manifest, a symbol database with drift tests, codecs
for every Yaesu file format we meet, and reproducible disassembler toolchains for
everyone else.

## Why

Every feature workstream (WS4, WS6, WS7, WS8) ships patch sets. Without one trusted
build path, each would invent its own, and none could be audited.

## Inputs

- `src/ft991a/` (codecs, models, guard, CLI) and `tests/` (synthetic, property and
  golden tests).
- ADR 0001 (no vendor binaries), 0002 (toolchain), 0003 (gates).
- The newer `.SFL` format: `analysis/ftdx10/NOTES.md` and `analysis/ftx1/NOTES.md`. The
  header is 0x240 bytes, the body is shifted by the same key from 0x240, and the
  checksum is CRC-32 over the encoded body plus a 4-byte salt that differs per model.
  The exploratory decoders are in `analysis/{ftx1,ftdx10}/scripts/sfl2_*.py`.
- Disassembler build notes: `analysis/ftx1/scripts/README_tools.txt` and
  `analysis/dsp/scripts/README_build_disassembler.txt`.

## Owns

`src/ft991a/` (except `known_files.py`, which is shared), `tests/`, `patches/README.md`,
`patches/schema/`, `tools/toolchain/`, `re/schema/`.

## Depends on

Nothing.

## Deliverables

| ID | Deliverable | Gate |
|---|---|---|
| D1.1 | **Patch-set format and `ft991a build`.** TOML patch sets under `patches/<feature>/`. Each names its base by SHA-256; each entry has address, `expected` bytes, `replacement` bytes, `reason` and `evidence` (a link to a verified note). The build writes the image plus `manifest.json` (base hash, patch-set hashes, output hash, tool version). | Refuses: unpinned or unverified bases; any `expected` mismatch; overlapping patches; writes outside declared regions. Each refusal has a test. Building twice gives identical hashes (tested). The golden test rebuilds the third-party DNR image from a patch set. |
| D1.2 | **Typed values in patches:** `f32_le`, `u16_le`, `u32_le`, `u32_be`, and instruction bytes produced by the GNU assembler for `tic6x` or `h8300 -msx`, with the assembler version recorded in the manifest. | Round-trip tests. Assembler output is checked against a disassembler in tests when the toolchain is present (skipped otherwise). |
| D1.3 | **DSP container: new sections.** Add `DspFirmware.add_section()` (needed by WS6), keeping the L2 and size checks. | Tests: validation edge cases; a stock image plus one empty-region section re-parses. |
| D1.4 | **Symbol database and drift tests.** Format `re/symbols/{main,dsp}.toml`: name, address, size, kind, a SHA-256 of the stock bytes, evidence tag and note. Golden tests assert every symbol's bytes still match stock. | Schema-validated. A deliberately wrong entry fails the test. |
| D1.5 | **Newer `.SFL` codec** (FTDX10 and FTX-1 family) in `src/ft991a/sfl2.py`, with decode, encode and CRC-32 checks, and per-model salts as data. Pin the FTX-1 and FTDX10 files in `known_files.py` (shared-file PR) under new `model` metadata. Builds must still accept only FT-991A bases. | Synthetic and property tests. The golden test validates every FTX-1 and FTDX10 file. |
| D1.6 | **`tools/toolchain/`:** scripts that build pinned GNU binutils (tic6x, h8300, rx, arm, xtensa with the HiFi4 config) into `~/.cache/ft991a-toolchains`, with source tarball SHA-256 checks. Optionally, a Ghidra headless import wrapper. | Fresh-machine run documented. Scripts pass shellcheck (add the hook). Nothing is vendored into the repo. |

## Approach notes

- Keep `MainFirmware` and `DspFirmware` immutable. A build is a fold over patch entries.
- `evidence` must point to a heading in a NOTES file or a symbol. A CI check that every
  link resolves is cheap and worth adding.
- Raise the mutation threshold if new tests allow it.

## Risks and open questions

- The TI AIS container (FTDX10) and the NXP boot image (FTX-1) are analysis-only. Do not
  build them.

## Status

- **D1.1 done:** merged in #15, with #11's commit squashed in. That covers the patch-set
  format, `ft991a build`, the manifest, the evidence resolver, the golden rebuild of the
  third-party DNR file, the import layers, the schema hook and the mutation ratchet to
  96. The mutation-gate fix is #13 (merged).
- **D1.2 done:** merged in #23.
  - Typed values: `f32_le`/`f32_be`/`u16_*`/`u32_*` (`src/ft991a/values.py`).
  - Locked `asm` values for `tic6x` and `h8300-sx`, produced and re-checked by
    `tools/toolchain/assemble.py`. Assembler versions are recorded in the manifest.
  - The assembler checks skip when the toolchain is absent (as in CI). They ran locally
    against binutils 2.43.1.
- **D1.3 done:** merged in #27. `DspFirmware.add_section()` checks L2 bounds, overlaps,
  the 256 KiB limit and word alignment, and adds a `file_size` property.
- **Issue #24 done:** merged in #32. `[[section]]` in patch sets, for WS4's DNR v2a wrapper and
  later WS6.
  - With `extends`, the named record grows; it must end exactly at the new address,
    which pins its length. Without it, a new record is added.
  - `DspFirmware.extend_section()` is new.
  - Build refusals and manifest `sections` entries (record, old and new size) are
    documented in `patches/README.md#new-sections-dsp-main-and-the-display`.
  - Golden test: record 0x1181EAC4 (0x60 bytes) grows into the gap at 0x1181EB24, and
    every other record is unchanged.
  - WS4 golden test (`tests/golden/test_dnr_v2a.py`): every `patches/dnr-v2a/*.toml`
    must be pinned. It builds to the output SHA-256 in that README, and changes only the
    bytes it declares.
- **D1.4 in review** (PR #30): symbol database and drift tests.
- **D1.5 done** (#70): the newer `.SFL` codec (`src/ft991a/sfl2.py`): decode, encode,
  ID-line layout and salted CRC-32 checks, with the FTDX10, FTX-1 and SPA-1 salts as data.
  `ft991a verify` reads the newer files. The FTDX10 and FTX-1 files are pinned under a new
  `model` field (shared-file PR #68) with provenance not yet re-verified. `build`, the
  symbol tables and preflight G1 refuse every model but the FT-991A. The golden test validates and
  re-encodes all ten files byte for byte.
- **Pre-flight command in review:** `ft991a preflight` (`src/ft991a/preflight.py`) re-checks
  a built image before a bench flash and prints a Markdown report for the log. It runs the
  checks in `docs/bench/flash-{main,dsp,tft}.md` section 4, and those procedures now call it.
  Per the maintainer's decision of 2026-12-02, a new TFT literal in 0x00000000–0x03FFFFFF
  is a warning listed for review, not a failure (`analysis/tft/display_options.md` §12).
- **Derived TFT images in review** (for WS8's layouts): `src/ft991a/tft_images.py`.
  - Codec for image types 1, 3 and 10. It re-encodes every stock type-1/3/10 image byte for
    byte.
  - `[[repack]]` and `[[image]]` patch records: recipes plus hashes, never image bytes.
  - A first-fit allocator (`ft991a layout`), and preflight T7.
  - Guard refusals for hex-encoded bytes and binary patch files.
  - Evidence: `analysis/tft/images.md`.
- **Generated TFT images in review** (ADR 0009, for WS8's New layout, issue #82):
  `[[generated]]` records draw images at build time from committed parameters.
  - `glyph-strip` uses vendored Saira (OFL 1.1, pinned by hash in `src/ft991a/fonts.py`).
  - `arc-scale` draws an arc-meter scale. The build enforces WS8's layout rules: labels and
    ticks 1 px inside the art, needle ends inside, no overlapping labels.
  - The TrueType reader and rasteriser are our own stdlib code (`src/ft991a/glyphs.py`),
    deterministic on every platform.
- **Rebuild check in review:** the `Rebuild` workflow builds and caches the pinned
  binutils and GCC for tic6x, rebuilds every `dsp/target` image against its pin,
  re-assembles every `asm` value, and refuses any other `[[section]]` that is not a rebuilt
  image or zero fill (`tools/toolchain/rebuild-check.sh`). The three MAIN menu-ext slot
  tables became `.long` `asm` values for this. Not yet a
  required check; the coordinator makes it one once it is green on integration.
- Issue #17 (WS3): golden test pinning the stock TX-limit selection, merged in #20.
