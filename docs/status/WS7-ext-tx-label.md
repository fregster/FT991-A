# WS7 status: ext-tx-label (branch `ws7-ext-tx-label`)

- Done: `ext-tx-menu` writes frame byte 37 bit 5 = (0xFFB468 == 0xA5), both ways, in the
  status-block builder (hook 0x2D1CA, helper 0x3F9A0), as WS8 asked on #53. PR #186.
  `docs/bench/ext-tx.md` section 2 says that X sets the bit; image X is now `ff45a255…2836`.
  Golden test runs the hook against stock for every flag value and byte pattern.
- Next: WS8's TFT label PR; then the ext-tx bench session together with `ext-tx-label`.
- Blocked: nothing.
- Bench: `docs/bench/ext-tx.md` (hash of X changed); no new procedure.
