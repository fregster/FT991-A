- Done: menu 162 DNR ALGORITHM gains value 3 `NLMS` (#192): EX162 0–3, the dial stops at
  NLMS, DSP ID 0x7B carries 3; AUTO is "Wiener on voice, NLMS on CW/data" with WS2's
  `dnr-v2b-nlms` DSP (#223). `YN3;` selects it (YN 3 <-> menu 3). Verified in the H8SX
  interpreter (every case for all 256 setting values; the senders). `main-final` re-pinned.
- Next: D7.4 bench for the DNR menus with the NLMS DSP, once WS2/WS9 add `dnr-v2b-nlms` to
  `dsp-final`.
- Bench: `menu-dsp` 5.2 step 4 and `round-c-main` 5.3 step 5 list NLMS; `cat-dnr` adds `YN3;`.
