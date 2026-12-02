# Symbol tables: `re/symbols/{main,dsp}.toml`

A symbol table names what the reverse engineering has found in one stock image, and pins
each finding to the stock bytes by SHA-256. Drift tests re-hash every symbol, so a fact a
patch relies on is checked by machine on every run. If Yaesu ships new firmware, or an
address is wrong, the failure shows which facts moved.

| File | Image | Owner |
|---|---|---|
| `re/symbols/dsp.toml` | DSP V01.12 | WS2 |
| `re/symbols/main.toml` | MAIN V02.07 | WS3 |
| `re/schema/` (this format) | — | WS1 |

The validator is `src/ft991a/symbols.py`, which is authoritative. For editors there is also
the JSON Schema [`symbols.schema.json`](symbols.schema.json).

## Format (version 1)

```toml
format = 1
target = "dsp"                     # "main" or "dsp"
base = "56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5"  # pinned stock file

[[symbol]]
name = "dnr_leak_table"            # lower case, digits, underscores; unique in the file
address = 0x1181E8A8               # CPU address
size = 0x44                        # bytes
kind = "data"                      # "code", "data" or "variable"
sha256 = "92b53bb0…"               # SHA-256 of the stock bytes; omitted only for variables
evidence = "verified"              # "verified", "inferred" or "unverified" (CLAUDE.md rule 6)
note = "DNR bank A: leak factor per level 0..16, f32 LE (analysis/dsp/NOTES.md section 3)."
```

Rules:

- **`base`** must be pinned in `known_files.py` as a Yaesu file of the same target.
- **Symbols may not overlap.** If one symbol needs to sit inside another, record the inner
  part only, or split the outer one.
- **`variable`** means RAM. It has no stock bytes, so it has no `sha256`. Its address and
  size are still validated, and the evidence tag still applies.
- Unknown keys are errors.

## Checking and getting hashes

```sh
uv run ft991a symbols re/symbols/dsp.toml path/to/AH067_V0112.dat
```

This prints every mismatch with the actual SHA-256, then `N/M hashed symbols match`. It
exits with 1 on any drift. To add a symbol, write it with any 64-hex placeholder hash and
run the command. Copy the reported hash into the file **only after confirming that the
range is right**.

The golden test `tests/golden/test_symbol_drift.py` runs the same check on every
`re/symbols/*.toml` file, and on the reference tables in `tests/golden/symbols/`. It needs
the stock files (`FT991A_FIRMWARE_DIR`).
