# DNR v2 stage A (`patches/dnr-v2a/`, WS4)

**Status: complete, NOT FOR RELEASE yet.** These files run the FT-991A's stock LMS noise
reduction with the complete FTDX10 IFDSP V01.20 DNR parameter set. That includes the fixed
−10 dB input / +10 dB output scaling, written as our own wrapper.

The specification is `analysis/dsp/dnr_v2a.md` (WS4 D4.1). Every parameter is checked
against both radios' firmware by `analysis/dsp/scripts/dnr_v2a_check.py`.

| file | what | use |
|---|---|---|
| `dnr-v2a.toml` | the complete set, spec rows 1–17. Rows 1–15 are the 15 parameter entries. Row 16–17 is the call-site retarget at 0x11809294 (`93f10810` → `13182b10`) and the wrapper: record 0x1181EAC4 grows by 28 zero bytes, then by the wrapper at 0x1181EB40, a locked `asm` value | the release candidate (bench image **V**) |
| `dnr-v2a-params.toml` | rows 1–15 only (the "table-only" variant) | diagnostic only (bench image **P**). **Never release it**: the FTDX10 tables assume the input scaling |

Both names carry `not-for-release`, so every `manifest.json` built from them says so.

## Release gate

**Gate (maintainer decision, 2026-12-02): relative to stock.** It replaces "no divergence at
full-scale input". WS5 showed that the stock DNR also diverges at full scale, so no leaky
LMS on this code path can meet an absolute gate. DNR v2 stage A must have **at least
stock's headroom at every level 1–15 on every test signal, in the WS5 model and on the
bench.**

The `not-for-release` names stay until **both** of these are resolved:

1. **Evidence rule.** A release patch may rely only on verified facts. The wrapper range
   0x1181EB24–0x1181EBFF has verified static evidence: an exhaustive scan finds nothing
   that refers to, computes or branches into it (spec §4.5, `scripts/gap_scan.py`). Run-time
   freedom is still **[inferred]**, because the resident boot loader is not in the image.
   Bench step 5.1 (V boots, and DNR off is identical to stock) promotes it.
2. **The relative gate on the bench.** The model half passes. The bench half is
   `docs/bench/dnr-v2a.md` §5.3: V must be no worse than stock at the same level and signal.

| item | state |
|---|---|
| builds reproducibly, differs from stock only at the declared bytes, pinned golden test | **done**: `tests/golden/test_dnr_v2a.py` |
| locked `asm` value re-assembles to the same bytes | **done**: `tools/toolchain/assemble.py check` (GNU binutils 2.43.1) |
| headroom ≥ stock, every level and signal, **model** | **passes**. WS5 measured a worst-signal headroom of −19.5 to −9.1 dBFS RMS for stage A, against −31.0 to −22.8 for stock: 9.8 to 12.0 dB to spare (`lab/reports/d5.2-dnr-lms-evaluation.md`, PR #34) |
| headroom ≥ stock, every level and signal, **bench** | pending (bench §5.3) |
| wrapper range free at run time; boot loader accepts the grown record | static evidence verified; run-time **[inferred]**; promoted by bench step 5.1 |
| bench procedure run and logged | pending |

**Possible separate fix, not in these sets:** the FT-991A shifts a 127-float DNR history
where the FTDX10 shifts 128. WS5 shows this is not a stability issue. A fix would change
one word and belongs in its own reviewed change.

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0112.dat patches/dnr-v2a/dnr-v2a.toml -o build
```

Pins on stock V01.12 (SHA-256 `56e94400…3dc2c5`), tool `ft991a` 0.1.0. The same pins are
in `tests/golden/test_dnr_v2a.py`.

| set | output SHA-256 | size |
|---|---|---|
| `dnr-v2a.toml` (V) | `f7bbffbfcfbd75f8d1052a7bfd32ff483705dd19aac04f70dbd6acc034e47072` | 124,192 |
| `dnr-v2a-params.toml` (P) | `e94e94af4ada224e817149d81390bb21fac99155cc2d7ea716ccb64e4f5ac9ac` | 123,972 |

For V, the manifest records the assembler (`GNU assembler (GNU Binutils) 2.43.1`) and the
grown record: 0x1181EAC4, from 96 to 124 to 316 bytes. Against stock, the loaded image
changes only:

- in the 16 declared words (12 table floats; the immediates at 0x1180DBE4, 0x1180DC34 and
  0x1180DDB0; the call at 0x11809294);
- in the 220 new bytes 0x1181EB24–0x1181EBFF.

The container header (size and checksum) changes too.

## The wrapper

The source is the `asm` string of the last `[[section]]` in `dnr-v2a.toml`. It is linked at
0x1181EB40 with `dnr_process = 0x1180DA0C`, and the assembler pads it to whole 32-byte fetch
packets (0xC0 bytes). Re-check it with:

```sh
uv run python tools/toolchain/assemble.py check patches/dnr-v2a/*.toml
```

The spec gives the details:

- §4.2: the behaviour (at level 0 it only calls the stock DNR, so DNR off is bit-exact with
  stock);
- §4.3: the decoded listing and the timing checks (also checked in the built image with
  `tic6x-elf-objdump`);
- §4.4–§4.5: the placement and its evidence.
