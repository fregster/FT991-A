- Done: menu 162 DNR ALGORITHM gains value 3 `NLMS` (#192): EX162 0–3, the dial stops at
  NLMS, DSP ID 0x7B carries 3; AUTO is "Wiener on voice, NLMS on CW/data" with WS2's
  `dnr-v2b-nlms` DSP (#223). `YN3;` selects it (YN 3 <-> menu 3). Verified in the H8SX
  interpreter (every case for all 256 setting values; the senders). `main-final` re-pinned.
- Next: the bench run of the DNR menus and YN/YL in round C (`dsp-final` already carries
  `dnr-v2b-nlms`).
- Bench: `menu-dsp` 5.2 step 4 and `round-c-main` 5.3 step 5 list NLMS; `cat-dnr` adds `YN3;`.
