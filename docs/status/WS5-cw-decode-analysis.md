# WS5: CW decoder feasibility note

- In review: `analysis/dsp/cw_decode.md`. The stock FT-991A decodes nothing. The note
  covers the CW-only DSP audio tap, the pitch path, the 12-character header text field
  usable from MAIN alone, the capacity budget (cycles are no problem; DSP memory placement
  is the limit) and a staged plan. It corrects the FTDX10 note's "FT-991A has decoders".
  The same error in the Icom note is on the open WS5 icom7300mk2 branch.
- Next: S0 static facts (MAIN reply ISR, RAM audit, DSP ID allocation), then the lab host
  model with gates frozen before tuning.
- Blocked: DSP memory placement needs a WS6 decision.
