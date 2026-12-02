# DNR v2 stage A (`patches/dnr-v2a/`, WS4)

**Status: NOT FOR RELEASE.** These files run the FT-991A's stock LMS noise reduction with
the complete FTDX10 IFDSP V01.20 DNR parameter set. Only the first half can be built today.

The specification is `analysis/dsp/dnr_v2a.md` (WS4 D4.1). Every value is checked against
both radios' firmware by `analysis/dsp/scripts/dnr_v2a_check.py`.

| file | what | builds today? |
|---|---|---|
| `dnr-v2a-params.toml` | spec rows 1–15: leak A for levels 1–8, step B for levels 1–4, fast-start 24000 → 15000 (both MVK sites), fade-in 1e-4 → 5e-5 per sample (one MVKH) | yes, 15 guarded entries |
| `wrapper.s` | spec rows 16–17: our own −10 dB / +10 dB scaling around `dnr_process`, at 0x1181EB40, plus the call-site retarget at 0x11809294 (`93f10810` → `13182b10`) | **no**: `ft991a build` cannot write into unloaded L2 yet ([#24](https://github.com/fregster/FT991-A/issues/24)) |

## Why there is no release yet

**Do not flash `dnr-v2a-params.toml` on its own, except as the bench procedure's labelled
"params-only" step.** That patch set is the "table-only" variant: the FTDX10 tables assume
the 10× gentler adaptation that the input scaling gives. It already differs from the
third-party backport, which is this set minus levels 2 and 6, and minus the fast-start and
fade-in changes. The patch-set name says `not-for-release`, so it shows in every
`manifest.json` built from it.

The release patch set will add the wrapper and the call-site retarget, and will drop the
`not-for-release` name. Release gate (spec §5):

| item | state |
|---|---|
| rows 1–15 build reproducibly and differ from stock only at the 15 declared words | **done** (below) |
| rows 16–17 build: growing DSP record 0x1181EAC4 by 0xC8 bytes | **blocked**: WS1, issue #24 |
| WS5 float32 model: no divergence at full-scale input at any level, with and without the input scaling | **pending**: WS5 |
| golden test for this patch set (`tests/` is not a WS4 path) | **pending**: asked in #24 |
| the boot loader accepts the grown record | **unverified**: WS6 no-op hook bench test, and the bench procedure |
| bench procedure `docs/bench/dnr-v2a.md` run and logged | pending |

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0112.dat patches/dnr-v2a/dnr-v2a-params.toml -o build
```

Expected on stock V01.12 (SHA-256 `56e94400…3dc2c5`), with tool `ft991a` 0.1.0:

- output `AH067_V0112.dat`, 123,972 bytes, SHA-256
  `e94e94af4ada224e817149d81390bb21fac99155cc2d7ea716ccb64e4f5ac9ac`;
- two builds give byte-identical images and manifests;
- compared with stock, the loaded image changes only inside the 15 declared words (12 table
  floats; the 16-bit immediates at 0x1180DBE4, 0x1180DC34 and 0x1180DDB0). The container
  header checksum changes too.

## The wrapper

`wrapper.s` is assembled with GNU binutils 2.43.1 (`tic6x-elf-as -march=c674x
-mlittle-endian`) and linked at 0x1181EB40 with `dnr_process = 0x1180DA0C`. The command
lines are in the file header. The decoded listing, the timing checks and the placement are
in spec §4.3–§4.4. Until WS1 D1.2 assembles patch sources in the build, the release patch
set will carry the 0xAC code bytes as hex, preceded by 28 zero bytes from 0x1181EB24, and
will record the assembler version.
