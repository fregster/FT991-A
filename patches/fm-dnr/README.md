# DNR in the FM modes (`patches/fm-dnr/`, WS11)

Stock MAIN refuses DNR in FM, DATA-FM and C4FM: the DNR key does nothing there and CAT `NR`
answers `?;`. This is why DNR seems to be missing on VHF/UHF, where FM is the usual mode.
SSB, CW and AM on 2 m and 70 cm already have DNR as on HF: nothing gates it by band.

With this set the DNR key and CAT `NR` work in the three FM modes exactly as in SSB. The DNR
level (MULTI knob, CAT `RL`) and menu 162 (DNR algorithm) then apply in FM too.

## How it works [verified]

Evidence: `analysis/main/rx_state.md` §4.1 (MAIN) and §4.2 (DSP).

- **Only the controls refuse.** The DNR level sender 0x5E1C sends ID 0x45 (DNR on ? level :
  0) in every mode, and the DSP calls its DNR (0x1180DA0C) in every mode, FM included. So
  the set changes only the two places that refuse.
- **DNR key.** Its mode switch (inline table at 0xF8D4, read by the stock helper 0x2C38E)
  sends modes 5, 10 and 11 to the exit 0xF93E. The set points those three entries at 0xF906,
  the path every other mode takes. That path is not mode-specific: the first press assigns
  the MULTI knob to DNR level for the mode's slot (FM and DATA-FM 0xFFB339, C4FM 0xFFB33A) if
  it is not already, and the next press toggles DNR. The MULTI dispatcher and the level
  handler 0x148E8 have no mode test.
- **CAT `NR`.** The handler calls the FM test 0x9A5C and rejects on a match (`beq 0x203FA` at
  0x22E26) for both the read and the set. The branch becomes two NOPs. The Z flag it tested
  is dead: the next instruction, `cmp.b #1,r3l`, sets it.
- No new code and no RAM. Composes with every other MAIN set (no region overlaps).

## What stays as stock

- AGC in FM is still fixed FAST (`rx_state.md` §4.1). Selectable AGC in FM is a separate
  change.
- The DNR on/off bit is stored per VFO, not per mode, as in stock. No code clears it on a
  change to FM, so DNR switched on in USB should stay on in FM on the same VFO [inferred;
  bench step 1]. On stock it then cannot be switched off in FM; with this set it can.
- The New layout's DNR tile (WS8, `patches/rx-state-bits/`) shows the DNR bit in every mode;
  with this set that bit is now meaningful in FM too.

## Bench procedure (maintainer) [unverified until run]

Run step 1 first on a **stock** radio: if DNR is audible in FM there, the DSP side is proven
before any image is flashed.

1. **Stock check.** Stock firmware. Tune a weak, noisy FM signal on 2 m (a distant repeater
   or a signal generator at about 0.2 µV), squelch open. In USB on the same VFO, press DNR
   until it is on, set the level to about 8, then change the mode to FM. Listen, then go back
   to USB, switch DNR off, return to FM and listen again. Record whether the background
   hiss differs. Expected: DNR audible in FM (`rx_state.md` §4.3).
2. **Patched image.** Build with `uv run ft991a build <AH067_V0207.SFL> patches/fm-dnr/fm-dnr.toml
   -o build/fm-dnr` and flash MAIN (the DSP and TFT stay as they are). In FM:
   - press DNR: the first press assigns the MULTI knob to DNR level if needed, the next
     switches DNR on; the DNR indicator lights and the MULTI knob changes the level 1–15;
   - press again: DNR off;
   - repeat in DATA-FM and C4FM (C4FM needs a digital signal or just the mode selected);
   - CAT (maintainer only): `NR0;` answers `NR00;` (off) or `NR01;` (on) in FM; `NR01;`
     and `NR00;` switch DNR on and off;
   - change back to USB, LSB, CW, AM: the DNR key behaves as on stock.
3. **Regression.** The smoke test (`docs/bench/smoke-test.md`) on the patched image.

## Pin

`tests/golden/test_fm_dnr.py` builds the set on stock V02.07 into a pinned image and runs
both sites in the H8SX interpreter, stock against patched: the key switch for every mode
nibble, and the CAT `NR` branch with the FM test matched and not, for both lengths.
