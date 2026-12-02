# Vendor CAT command YI (`patches/cat-build-id/`, WS7 D7.2)

**Status: spike, not for release until the bench run passes** (`docs/bench/cat-build-id.md`).

`YI;` answers `YI01CATID001;`: vendor command-set revision `01`, build identifier
`CATID001`. A stock radio answers `?;`. The grammar and the registry entry are in
[ADR 0006](../../docs/adr/0006-vendor-cat-namespace.md) and
[`docs/cat/vendor-commands.md`](../../docs/cat/vendor-commands.md).

This is the project's first new MAIN code. It proves three things before anything larger
depends on them:

1. `ft991a build` can place code in unused flash (MAIN `[[section]]`).
2. The official updater programs records beyond the stock end.
3. A new handler plugs into the stock CAT dispatcher.

## What changes

| address | stock | new | what |
|---|---|---|---|
| 0x20638 | `BG` | `YI` | slot 9 of the 113-code string at 0x20626 |
| 0x20486 | 0x00020BD0 | 0x0003E000 | port-1 handler, slot 9 (table at 0x20462) |
| 0x25542 | 0x00020BD0 | 0x0003E000 | port-2 handler, slot 9 (table at 0x2551E) |
| 0x3E000–0x3E02F | erased | 48 bytes | the handler and its answer text, as new S-records |

BG was a stub: its handler at 0x20BD0 is a single `bra 0x203FA`, which answers `?;`. No
newer Yaesu radio uses BG (ADR 0006). After the patch, `BG;` matches no code and the
dispatcher answers `?;`, as it did before. The stub's own 4 bytes stay in place, unused.

## The handler

It follows the stock handler contract (`analysis/main/cat_dispatch.md` §3):

- On entry, r3l is the parameter length. Anything other than 0 jumps to the stock `?;`
  routine 0x203FA.
- With length 0, it copies `01CATID001;` into the work buffer at 0xFF8FF6, after the two
  code letters already at 0xFF8FF4. Then it jumps to the stock answer routine 0x2040C
  with r0l = 13. That routine sends the answer back to the port the command came from.
- It uses only er0–er2, which are scratch, and only instruction forms that stock MAIN code
  also uses. It does not touch the stack, interrupts or the watchdog, and runs in a few
  microseconds.

The handler is assembled, not written in C. Its only "formatter" is a fixed string, and
the host checks below cover it. A C toolchain for the H8SX is not needed yet.

## Checks

| check | where |
|---|---|
| the locked `asm` value re-assembles to the same bytes | `uv run python tools/toolchain/assemble.py check patches/cat-build-id/*.toml` |
| builds reproducibly into the pinned image; only the declared bytes change | `tests/golden/test_cat_build_id.py` |
| host model of the dispatcher: YI in slot 9 on both ports, BG gone, every other code's handler unchanged | `tests/golden/test_cat_build_id.py` |
| answer text equals the registry entry; the length passed to 0x2040C matches it | `tests/golden/test_cat_build_id.py` |
| evidence links resolve to verified sections | `tests/test_patch_set_files.py` |
| on the radio | `docs/bench/cat-build-id.md` (maintainer) |

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/cat-build-id/cat-build-id.toml -o build-B
```

Expected `output.sha256`: `ba9be8c7b0ad57e8c92e2f2dad14f3efb2b9fe187c68d05c857a9ddf52f66be4`.
