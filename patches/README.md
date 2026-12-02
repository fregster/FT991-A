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
- **Addresses** are CPU addresses, not file offsets. TOML hex integers (`0x…`) are fine.
- **Regions** may not overlap each other. Every entry must lie wholly inside one region.
- **Evidence** is `<repo-relative path>.md#<heading anchor>` (GitHub's anchor for the
  heading). The section it names (that heading up to the next heading) must be tagged
  verified, as the evidence rule in `CLAUDE.md` requires. Symbol references arrive with
  the symbol database (WS1 D1.4).
- Unknown keys are errors, so a typo cannot silently drop a field.

## New sections (DSP and MAIN)

`[[patch]]` changes bytes the stock file already has. If code or data must go where the
stock file has nothing (L2 memory the DSP `.dat` does not load, or MAIN flash no S-record
covers), use `[[section]]` instead. A patch set needs at least one `[[patch]]` or
`[[section]]`. DSP sections are described first; [MAIN sections](#main-sections) follow.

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

## Values

`expected` and `replacement` must come out the same length. Each one is written in one of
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
| An entry's `expected` bytes are not what the base holds | build |
| Two entries or sections overlap (in one patch set or across several) | build |
| A section's `extends` record is missing, or does not end exactly at `address`; a section overlaps loaded bytes, leaves L2, is not word-aligned, or makes the file exceed 256 KiB | build |
| A reserve leaves L2, or overlaps loaded bytes, a patched or new byte, or another reserve (in any patch set) | build |
| A reserve is outside every declared region, not word-aligned, empty, or not in a DSP patch set | patch-set parser |
| A **display (TFT)** entry writes the reset vectors or the dead NOR-flash driver, or leaves a 32-bit word pointing into the flash window 0x20000000–0x23FFFFFF or the driver, or a `bra`/`bsr` landing in the driver (`src/ft991a/display_fw.py`, evidence `analysis/tft/display_options.md` §12) | build |
| A MAIN section overlaps a stock data record or leaves the header `CHECK SUM` range | build |
| A section is outside every declared region, targets the display, names `extends` on MAIN, or names `extends` at or above `address` | patch-set parser |
| An entry lies outside every declared region, or regions overlap | patch-set parser |
| Any key is missing, unknown or of the wrong type; `expected` and `replacement` differ in length or are identical | patch-set parser |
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
pointers, branches and `mov.l` literals (`docs/bench/flash-tft.md` section 4 step 3).

## Where patch sets live

| Directory | Owner |
|---|---|
| `patches/dnr-v2a/` | WS4 |
| `patches/dnr-v2b/`, `patches/dsp-*/` | WS6 |
| `patches/cat-*/`, `patches/menu-*/`, `patches/ext-tx/` | WS7 |
| `patches/scope-*/`, `patches/tft-*/` | WS8 |
| `patches/README.md`, `patches/schema/` | WS1 |

`tests/golden/patchsets/` holds reference patch sets that rebuild known third-party files
for the golden tests. They prove the build path; they are not features.
