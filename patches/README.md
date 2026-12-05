# Patch sets

Every firmware change this project makes is a **patch set**: a TOML file under
`patches/<feature>/` that lists byte changes to one pinned stock file. `ft991a build`
applies patch sets and writes the image plus a `manifest.json`. Nothing else produces
firmware.

The format is checked by `src/ft991a/patchset.py` (authoritative) and described for
editors by [`schema/patch-set.schema.json`](schema/patch-set.schema.json).

## Format (version 1)

```toml
format = 1
name = "dnr-v2a"                       # lower-case letters, digits, hyphens
description = "What the patch set does, in one or two sentences."
target = "dsp"                         # "main" (H8SX .SFL), "dsp" (C674x .dat) or "display" (SH-2A TFT .bin)
base = "56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5"  # SHA-256 of the stock file

[[region]]                             # where this patch set may write; at least one
name = "dnr-tables"
start = 0x1181E8A8                     # CPU address (DSP: L2 address; MAIN: flash address)
size = 0x90
evidence = "analysis/dsp/NOTES.md#3-dnr-code"

[[patch]]                              # one guarded change; at least one
address = 0x1181E8AC
expected = "f2417f3f"                  # bytes the stock file must hold here (file order)
replacement = "9eef7f3f"               # bytes to write; same length as expected
reason = "Leak A, DNR level 1: 0.9971 -> 0.99975"
evidence = "analysis/dsp/NOTES.md#4-patch-assessment"
```

- **Bytes** (`expected`, `replacement`) take one of three forms; see
  [Values](#values).
- **`expected` is capped at 32 bytes.** A patch set must not carry a stock function, or
  any long run of stock bytes (`CLAUDE.md` rule 1). For a longer replacement, give
  `expected_sha256` instead of `expected`: the lower-case hex SHA-256 of the stock bytes the
  replacement overwrites (as many as it has). The build hashes the base's bytes at
  `address` and refuses a mismatch. Give exactly one of the two keys. The firmware guard
  also refuses an `expected` line that spells out more than 32 bytes as hex.

  ```toml
  [[patch]]
  address = 0x0C001400
  expected_sha256 = "38723a2e…"   # the 128 stock bytes this replaces
  replacement = { u16_be = [0x0000, 0x0001, …] }
  ```
- **Addresses** are CPU addresses, not file offsets. TOML hex integers (`0x…`) are fine.
- **Regions** may not overlap each other. Every entry must lie wholly inside one region.
- **Evidence** is `<repo-relative path>.md#<heading anchor>` (GitHub's anchor for the
  heading). The section it names (that heading up to the next heading) must be tagged
  verified, as the evidence rule in `CLAUDE.md` requires. Symbol references arrive with
  the symbol database (WS1 D1.4).
- Unknown keys are errors, so a typo cannot silently drop a field.

## New sections (DSP, MAIN and the display)

`[[patch]]` changes bytes the stock file already has. If code or data must go where the
stock file has nothing (L2 memory the DSP `.dat` does not load, or MAIN flash no S-record
covers), use `[[section]]` instead. A patch set needs at least one `[[patch]]`,
`[[section]]`, `[[image]]`, `[[generated]]` or `[[repack]]` (the last three are for the
TFT; see [Derived TFT images](#derived-tft-images) and
[Generated TFT images](#generated-tft-images)). DSP sections are described first;
[MAIN sections](#main-sections) and [display sections](#display-sections) follow.

```toml
[[section]]
address = 0x1181EB24      # first byte the new data loads at; must be inside a [[region]]
extends = 0x1181EAC4      # optional: grow the record that loads here instead of adding one
data = "…"                # any value form: hex, typed or asm (assembled at `address`)
reason = "DNR v2a: -10/+10 dB wrapper"
evidence = "analysis/dsp/NOTES.md#71-layout-of-l2-0x118000000x1183ffff-256-kb"
```

- **With `extends`**, the record that loads at `extends` in the base must end exactly at
  `address`. That pins its length (here 0x60) as a guard: a base with a different record
  is refused. The record count is unchanged.
  - WS2 recommends this for the gap at 0x1181EB24 (`analysis/dsp/NOTES.md` §7.3).
- **Without `extends`**, a new record is appended (`DspFirmware.add_section`).
- **Either way**, the new bytes must be word-aligned in address and length, stay inside
  L2, not overlap any loaded byte or any `[[patch]]`, and keep the file within the
  flasher's 256 KiB.
- **Run-time safety is not checked.** The container cannot show whether the range is
  really free at run time. Take it from WS2's memory map. Whether the boot loader accepts
  longer or extra records is [unverified] until the WS6 no-op hook bench test.
- **Order:** sections are applied after all entries, in address order, so several
  sections can grow the same record one after another.

### MAIN sections

On MAIN, a section places new bytes (typically new code at 0x3E000 and up, see
`analysis/main/code_placement.md`) in flash that no stock S-record covers:

```toml
[[section]]
address = 0x3E000         # must be inside a [[region]]; no `extends` on MAIN
data = { arch = "h8300-sx", asm = "...", bytes = "...", assembler = "..." }
reason = "Vendor CAT command handler"
evidence = "analysis/main/code_placement.md#1-free-flash-verified-unless-tagged"
```

- The bytes become new data records in the stock geometry: at most 16 bytes per record,
  never crossing a 16-byte boundary, `S1` below 0x10000 and `S2` above. They are inserted
  among the data records in address order, so they follow the last stock record and the
  terminator stays last (`MainFirmware.add_section`).
- The build refuses a section that overlaps any stock data record or leaves the range the
  header `CHECK SUM` covers (0x00000–0x5FFFF); the recomputed sum includes the new bytes.
- **Run-time safety is not checked.** The file cannot show whether the flash is really
  unused: take the range from WS3's verified free-flash map (`code_placement.md` §1). That
  the official updater programs records beyond the stock end is [unverified] until the
  first MAIN section is bench-tested.
- In the manifest, a MAIN section's `record` is its own address and `record_size` is
  `[0, size]`.

### Display sections

On the display (TFT), a `[[section]]` places **our own** code or tables in the space a
`[[repack]]` frees. Use it when the image's pad is full. A `[[patch]]` cannot go there: its
`expected` bytes would be the stock pixels, and the build refuses any patch inside a repack
block.

```toml
[[section]]
address = 0x0C0B2000      # inside a [[region]] and inside a repack's freed space
data = { arch = "sh2a", asm = "...", bytes = "...", assembler = "..." }
reason = "Scope layout engine: state-2 tables"
evidence = "analysis/tft/images.md#5-frame-image-block-0x0c098a20-to-0x0c0e3f80-verified"
```

- The build writes display sections **after** the repack, so they replace part of its zero
  fill. A section that is not inside the freed space of a repack in the same build is
  refused. So is one that overlaps the packed images or a derived image (no `extends`).
- `data` must be an `asm` value (`arch = "sh2a"`: code, or `.long`/`.word` tables), never
  raw hex, so the Rebuild check re-assembles every byte (`tools/toolchain/rebuild-check.sh`).
- These bytes are code and tables that the image **reads** or runs. Nothing here makes the
  freed space writable at run time; that is unverified (`analysis/tft/scope_layouts.md`
  §7.4).
- Preflight T7 checks that each section holds its bytes. It accepts a reference into freed
  space that lands on a derived image's cell, header or pixel data (the
  cell + 4, where the builder places it, as stock painters keep sprite data addresses in
  their literal pools; T7 fails if the header's +16 word says otherwise), or anywhere inside a declared section. Any other reference fails.
- `kind = "bytes"` (optional) marks a section of byte tables, such as row and column maps,
  that holds no addresses. T7 does not read its words as pointers, so four map bytes that
  happen to spell an address in freed space do not fail. To keep it from hiding a real
  pointer, T7 fails if any aligned word in it equals a derived image's cell, header or
  pixel-data address or a section's start, and its PASS line reports, per bytes section,
  how many words read as freed-space addresses and were not checked. T6 likewise does not
  read its halfwords as `mov.l` loads, and its line reports, per bytes section, how many
  `mov.l`-shaped halfwords were not checked; the same halfword in any other section still
  warns. So bytes sections are exempt from T6 and T7 only. Put code and pointer tables in
  sections without `kind`.
  **A bytes section is never written by hand.** Its bytes must be the output of a model
  (for example `tools/display/layouts.py`), and a test must regenerate and compare them:
  `tests/test_patch_set_files.py` holds the allow-list of every bytes section (patch-set
  file and address) with its generator, so a new one cannot land without that pin.
- The manifest lists them under `images.sections`.

## Derived TFT images

Compacted or recoloured Yaesu artwork is derived from Yaesu files, so it must never be
committed (hard rule 1). A TFT patch set therefore commits a **recipe**: a stock image
index, named transforms with our own parameters, and the SHA-256 of the result. `ft991a
build` re-derives the bytes from the user's stock file every time. The facts behind this
(image table, header, row-RLE format, frame block) are in `analysis/tft/images.md`.

```toml
[[repack]]                       # free space first
images = [825, 826, 827, 828, 829, 830, 831, 832]
start = 0x0C098A20               # the frame block, analysis/tft/images.md §5
size = 0x4B560
reason = "raw spectrum frames re-encoded as row-RLE: same pixels, about 284 KB freed"
evidence = "analysis/tft/images.md#5-frame-image-block-0x0c098a20-to-0x0c0e3f80-verified"

[[image]]
name = "meter-30"
source = 136                     # stock image index; the original stays in place
transforms = [
  { op = "row-map", rows = [0, 1, 2, 3, 37], bands = [{ start = 0, end = 40, rows = [0, 1, 2, 4, 37] }] },
  { op = "crop", x = 0, y = 0, width = 314, height = 5 },
  { op = "recolour", pairs = [[0x0000, 0x0841]] },
]
encoding = "rle"                 # optional: rle, keyed-rle or raw (default: the source's)
address = 0x0C09E9DC             # from `ft991a layout`
slot = 1019                      # optional: an empty table entry; or retarget = <used entry>
sha256 = "…"                     # of the encoded data, from `ft991a layout`
reason = "…"
evidence = "analysis/tft/images.md#1-image-table-verified"
```

- **`[[repack]]`** re-encodes stock images that tile `start`..`start+size` exactly as
  row-RLE and packs them from `start`. Raw (type 3) and type-1 images become opaque row-RLE
  (type 1), type-10 images stay keyed; every image keeps its pixels and its table index. The
  build refuses if the images do not tile the block, do not shrink enough to fit, or if any
  aligned word outside image pixel data, other than their table entries and data pointers,
  points into the block. The rest of the block is zeroed and becomes free space.
  - **Shared repacks.** Several sets may carry the same `[[repack]]` (same `images`,
    `start` and `size`), so that each set builds alone. In one build these count as one
    repack, applied once and listed once in the manifest under the first set that names
    it; the result depends only on the base and those three fields, so the bytes are the
    same. The same holds for a `[[repack]]` repeated within one set: it is silently
    applied once. Preflight T7 checks and counts a shared repack once too. Repacks that
    differ in any of these fields and overlap are still refused.
- **`[[image]]`** decodes stock image `source`, applies `transforms` in order and encodes
  the result. Transforms:
  - `row-map`: output row *i* is source row `rows[i]` (drop, repeat or reorder rows).
    Optional `bands` give a column range `start`..`end` its own `rows` (same count), for
    example a label column that keeps different rows from the scale beside it;
  - `crop`: the `width` x `height` rectangle at (`x`, `y`);
  - `recolour`: `pairs` of `[old, new]` RGB565 values, applied at once (so swaps work).

  `encoding = "raw"` stores plain RGB565 rows (type 3, flags 0, as 8 stock type-3 images
  have), for rows that code copies at run time; what the type-3 flags mean is unverified.
- The derived image is laid out at `address` as a 4-byte **cell** holding its header
  address, then the data, padding and header. The draw routine 0x0C025A00 takes a pointer to
  such a cell, so code can draw the image through `address` without using a table slot.
  `slot` also fills an empty table entry (1019 to 1023 are empty in V02-00); `retarget`
  points a used entry at it instead. The stock original is never overwritten, so a layout
  can switch between the stock and derived images at run time.
- Every derived image must lie inside a declared region **and** inside space a `[[repack]]`
  in the same build freed. The regions must also cover the table entries the records write.

- `sha256` pins the encoded data, so a different stock file or a changed transform is
  caught at build time. Image hashes are fine to commit; image bytes are not, and the
  `ft991a-guard` hook refuses 512 or more bytes written as hex, and `.ips`/`.bps`/`.ups`
  files. Our own code is exempt: an assembly record's `bytes`, and a `[[section]]`'s
  `data` in a `patches/**/*.toml` (compiled C, ADR 0007) up to 32 KiB per section.

To fill in `address` and `sha256`, write the records with placeholders (any address inside
a region, 64 zeros) and run:

```sh
uv run ft991a images path/to/<stock TFT file>          # index, type, size, data sha256
uv run ft991a layout path/to/<stock TFT file> patches/<feature>/<set>.toml
```

`layout` fits the images first-fit, in file order, into the freed space and prints the
`address` and `sha256` for each. The manifest lists every repack (block and freed range) and
every derived image (cell, header, data, hash, table slot).

The image format notes were mapped with the help of M0OAI's
[FT991A-Waterfall-Envy](https://github.com/M0OAI/FT991A-Waterfall-Envy) (MIT), used as a
reference only: every fact was re-derived from our own disassembly, and none of its code or
patches is used.
## Run-time reservations (DSP)

New DSP code usually needs RAM at run time: filter state, buffers, flags. That memory is
not loaded by the image, so neither `[[patch]]` nor `[[section]]` describes it, and
nothing would stop two patch sets from putting their state at the same address. Declare
it with `[[reserve]]`:

```toml
[[reserve]]
address = 0x11835FC0      # first reserved byte; must be inside a [[region]]
size = 0x4D0              # bytes; address and size word-aligned
reason = "DNF kernel state (dnf_state)"
evidence = "analysis/dsp/NOTES.md#73-free-space-totals"
```

- DSP only. A reserve alone is not a change: the set still needs a `[[patch]]` or
  `[[section]]`.
- The build refuses a reserve that leaves L2, overlaps any byte the built image loads
  (stock records and new sections), or overlaps any patched byte, section or other
  reserve, in this or any other patch set built with it.
- The manifest lists every reserve under `reserved`.
- As with sections, run-time freedom of the range is not checked; take it from WS2's
  memory map.

## Generated TFT images

A `[[generated]]` record draws an image at build time from committed parameters, rather than
deriving it from a stock image (ADR 0009). Its placement keys are the same as an
`[[image]]` record's: `name`, `address`, `sha256`, `encoding` (default `rle`), `key`
(default 0x00FF00FF for `keyed-rle`), `slot` or `retarget`, `reason` and `evidence`.
`generator` and `params` replace `source` and `transforms`.

```toml
[[generated]]
name = "vfo-a-digits"
generator = "glyph-strip"
params = { font = "saira-italic", size = 34, chars = "0123456789.-", fg = 0xFFFFFF, bg = 0x000000 }
encoding = "raw"
address = 0x0C09E9E0
sha256 = "..."
reason = "New layout: VFO-A digits"
evidence = "analysis/tft/scope_layouts.md#7-layout-engine-plan-s2-s3"
```

- **`glyph-strip`** draws the characters of a pinned font at `size` pixels per em in
  fixed-width cells, left to right, so code finds glyph `i` at `x = i * cell_width`.
  `cell_width` defaults to the narrowest width that holds every glyph. `ft991a layout`
  prints the cell width, the strip size and the baseline row next to `address`.
  `bg = "key"` (with `encoding = "keyed-rle"`) leaves the background transparent, so one
  strip draws over any fill or badge colour. Edge pixels then take `fg` when at least half
  covered and stay transparent otherwise; give `matte = <colour>` to blend them over a
  known fill instead. The build refuses a strip that would draw a pixel in the key colour.
- **`arc-scale`** draws an arc-meter scale: an arc of `radius` and `arc.thickness` around
  (`cx`, `cy`) from `start` to `end` (degrees from vertical, negative to the left), `ticks`
  (`at` from 0 to 1 along the sweep, `length` in pixels inwards), and `labels` (`text`
  centred on `label_radius` at `at`, in `label_font` at `label_size`). The needle is drawn
  by code at run time; `needle.inner` and `needle.outer` are the radii it uses, so they can
  be checked.
- **The build refuses an arc scale that breaks a layout rule** of
  `analysis/tft/scope_layouts.md` §7.5, and names what breaks it:
  - a label or tick that is not at least 1 px inside the art;
  - a needle end outside the art at either end of the sweep;
  - two labels whose boxes overlap.
- **Fonts** are vendored under `assets/fonts/` with their OFL licence and pinned by SHA-256
  in `src/ft991a/fonts.py`: `saira-italic`, `saira-medium`, `saira-semicondensed-italic` and
  `saira-condensed-italic`. `build`, `layout` and `preflight` read them under `--root`
  (default `.`, the repository root).
- Drawing is our own code (`src/ft991a/glyphs.py`): TrueType outlines filled with 4 x 4
  anti-aliasing and no hinting. It uses only IEEE-754 arithmetic in a fixed order, so the
  `sha256` is the same on every platform.

## Values

`expected` and `replacement` must come out the same length (`expected_sha256` covers as many
bytes as `replacement` has). Each one is written in one of
these forms:

| Form | Example | Bytes |
|---|---|---|
| Hex, in file order (spaces between bytes allowed) | `"f2 41 7f 3f"` | `f2 41 7f 3f` |
| Typed: exactly one key, either one number or a list | `{ f32_le = 0.9971 }` | `f2 41 7f 3f` |
| | `{ u16_be = [0x1234, 0x5678] }` | `12 34 56 78` |
| Assembled instructions (locked) | `{ arch = "h8300-sx", asm = "\tjsr @hook:24\n", symbols = { hook = 0x284E8 }, bytes = "5e0284e8", assembler = "GNU assembler (GNU Binutils) 2.43.1" }` | `5e 02 84 e8` |

- **Types:** `f32_le`, `f32_be`, `u16_le`, `u16_be`, `u32_le`, `u32_be`. The DSP (C674x) is
  little-endian and MAIN (H8SX) is big-endian, so there is no default byte order.
  - Integers must fit the unsigned width.
  - Floats must be finite, and are rounded to the nearest float32.
  - Use hex where you need exact float bits.
- **Assembled instructions** are produced by `tools/toolchain/assemble.py`, using the
  pinned GNU binutils (`tools/toolchain/README.md`):
  - `arch` is `tic6x` for the DSP, `h8300-sx` for MAIN or `sh2a` for the display (TFT).
  - The source is linked at the entry's address, so PC-relative branches are correct.
  - Absolute targets are named in `symbols`.
  - `bytes` and `assembler` are the locked output. The build uses `bytes` as they are and
    never runs an assembler (the package may not start processes). The manifest records
    every `assembler` version.
  - The tests re-assemble each locked value and compare it, whenever the toolchain is
    installed.
  - On the C674x, `.text` is padded to whole 32-byte fetch packets, and that padding is
    part of `bytes`.
  - The first byte of `asm` must land at the entry's address. An `.align` stricter than
    the address (for example `.align 2` at an address that is 2 mod 4 on the SH-2A) would
    make the linker pad in front of the code, so `snippet` and `check` refuse it (issue
    #140). Start such code at an aligned address, or pad with an explicit `nop`.

  ```sh
  uv run python tools/toolchain/assemble.py snippet --arch h8300-sx --address 0x3D808 \
      --symbol hook=0x284E8 'jsr @hook:24' 'rts'      # prints the TOML value to paste
  uv run python tools/toolchain/assemble.py check patches/<feature>/*.toml
  ```

## Building

```sh
uv run ft991a build path/to/AH067_V0112.dat patches/<feature>/<set>.toml [more sets…] -o build
```

`build/` then holds the image, under the stock file name the official updater expects,
and `manifest.json`. Both are local only: never commit built images (`build/` is
git-ignored).

The build **refuses**, with exit status 2 and a message, when:

| Refusal | Checked by |
|---|---|
| The base is not pinned in `known_files.py`, is not Yaesu firmware, or its provenance is not verified | build |
| The base file's SHA-256 differs from the patch set's `base`, patch sets name different bases, or the `target` does not match the base | build |
| An entry's `expected` bytes, or the SHA-256 of the base's bytes under `expected_sha256`, are not what the base holds | build |
| Two entries or sections overlap (in one patch set or across several) | build |
| A section's `extends` record is missing, or does not end exactly at `address`; a section overlaps loaded bytes, leaves L2, is not word-aligned, or makes the file exceed 256 KiB | build |
| A reserve leaves L2, or overlaps loaded bytes, a patched or new byte, or another reserve (in any patch set) | build |
| A reserve is outside every declared region, not word-aligned, empty, or not in a DSP patch set | patch-set parser |
| A **display (TFT)** entry writes the reset vectors or the dead NOR-flash driver, or leaves a 32-bit word pointing into the flash window 0x20000000–0x23FFFFFF or the driver, or a `bra`/`bsr` landing in the driver (`src/ft991a/display_fw.py`, evidence `analysis/tft/display_options.md` §12) | build |
| A MAIN section overlaps a stock data record or leaves the header `CHECK SUM` range | build |
| A section is outside every declared region, targets the display, names `extends` on MAIN, or names `extends` at or above `address` | patch-set parser |
| An entry lies outside every declared region, or regions overlap | patch-set parser |
| Any key is missing, unknown or of the wrong type; `expected` and `replacement` differ in length or are identical; `expected` is over 32 bytes; neither or both of `expected` and `expected_sha256` are given, or `expected_sha256` is not a lower-case hex SHA-256 | patch-set parser |
| An `expected` line in `patches/**/*.toml` spells out more than 32 bytes as hex | firmware guard (pre-commit) |
| An evidence link points to a missing file or heading, outside the repository, or to a section not tagged verified | `ft991a build` (resolved against `--root`, default `.`) |

Builds are reproducible: the same base and patch sets always give byte-identical images
and manifests. Entries are applied in address order, so the order of patch sets on the
command line does not matter.

## Manifest

```json
{
  "assemblers": ["GNU assembler (GNU Binutils) 2.43.1"],
  "base": {"name": "AH067_V0112.dat", "sha256": "56e944…", "version": "V01.12"},
  "format": 1,
  "output": {"name": "AH067_V0112.dat", "sha256": "…", "size": 123972},
  "patch_sets": [{"entries": 9, "name": "…", "sha256": "<SHA-256 of the TOML file>"}],
  "sections": [{"address": "0x1181EB24", "patch_set": "…", "record": "0x1181EAC4",
                "record_size": [96, 324], "size": 228}],
  "reserved": [{"address": "0x11835FC0", "patch_set": "…", "size": 1232}],
  "target": "dsp",
  "tool": {"name": "ft991a", "version": "0.1.0"}
}
```

Keys are sorted and there are no timestamps or paths, so the manifest is reproducible too.

## Before flashing: `ft991a preflight`

```sh
uv run ft991a preflight build/<image> --stock path/to/<stock file> \
    --manifest build/manifest.json patches/<feature>/<set>.toml [more sets…]
```

Run this on every built image before a bench flash (`docs/bench/flash-{main,dsp,tft}.md`,
section 4). It writes nothing and prints a Markdown report for the bench log: one row per
check, the input hashes and the changed byte ranges. Exit status 0 means every check
passed (warnings allowed), 1 that a check failed, 2 that the inputs could not be read.

It does not trust the build. It identifies the stock file, rebuilds the image and compares
it byte for byte, checks the manifest, checks that every changed byte is inside a declared
region, and then checks the image against stock for its target: the `.SFL` structure,
preamble, records and vectors for MAIN; the container, entry point and sections for the
DSP; and, for the TFT, the size, the vectors, the flash driver and a census of new
pointers, branches and `mov.l` literals (`docs/bench/flash-tft.md` section 4 step 3). The
flash-window and low-window literal censuses (T5, T6) skip `mov.l`-shaped halfwords inside
image pixel data and headers, including derived images' cells, data and headers, which are
not code. `ft991a build` likewise writes repacked and derived image bytes as data: their own
halfwords are not read as instructions, while the pointer-word check still applies. T7
covers derived images: every repacked image must decode to its stock pixels, every
`[[image]]` and `[[generated]]` image must decode to what the build derives or draws
(preflight reads the fonts under `--root`), its table entry
must be set, and every reference into freed space must land on a derived image's cell or
header.

## Where patch sets live

| Directory | Owner |
|---|---|
| `patches/dnr-v2a/` | WS4 |
| `patches/dnr-v2b/`, `patches/dsp-*/` | WS6 |
| `patches/dnr-guard/` (diagnostic, not for release) | WS10 |
| `patches/cat-*/`, `patches/menu-*/`, `patches/ext-tx/` | WS7 |
| `patches/scope-*/`, `patches/tft-*/` | WS8 |
| `patches/README.md`, `patches/schema/` | WS1 |

`tests/golden/patchsets/` holds reference patch sets that rebuild known third-party files
for the golden tests. They prove the build path; they are not features.
