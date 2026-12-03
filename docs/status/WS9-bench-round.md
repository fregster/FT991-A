- In review: the bench is one round (maintainer decision): A stock, B release 1, C final,
  one session per chip each, one merged checklist per image (`docs/bench/round-*.md`,
  `docs/bench/PLAN.md`). 9 flashes for the whole round; C flashes TFT first and MAIN last,
  so extended TX only goes in with the TFT indicator in the radio.
- `release/products.toml`: release 1 (`main-bundle`, `dsp-bundle`, `tft-bundle`) and final
  (`main-final`, `dsp-final`, `tft-final`), each gated on `round-a-stock` and its own
  round checklist. Single-feature and release-2 products are gone (never flashed in the
  round). Final pins are from the parts merged so far; PLAN.md lists the parts still to land.
- Final pins today:
  - `main-final` adds `tile-keys` (#131), `po-in-tx` (#172), SPECTRUM ONLY (#164), the
    ext-TX label bit (#186), menu items 155–157 (`menu-waterfall`, #171) and the AGC/NB/DNR
    state bits (`rx-state-bits`, #185).
  - `tft-final` adds the `EXT TX` label (#187), so round C's extended-TX step is a real
    check now. It also adds the tap cycle state 1 → 2 (Compact) → 5 (SPECTRUM ONLY) (#189,
    #199), with `scope-layout` 5.6's writability gate in C-T.
  - `dsp-final` is the folded Wiener build (#135, #183).
- `scope-layout` 5.9 (Classic states 1–5 in transmit) is C-M's last transmit step, because
  it needs `tx-status-bit` in MAIN.
- WS10 performance sessions P1 (DSP) and P2 (MAIN, stock) are in PLAN.md, in their own
  table outside the round (#188).
- Release bundles carry the pinned fonts (#180, ADR 0010), so `new-layout` joins
  `tft-final` once its drawing lands.
- D1 sign-off and the M1 and T1 flashes count as smoke evidence only (`round-a-stock`).
- The D9.4 dry run passed (#161). Attestation was accepted as unproven (#190).
