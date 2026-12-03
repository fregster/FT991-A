# WS8 status: preflight T7 on S2 and tft-final

- Done: T7 failed on scope-layout-s2 (and so on tft-final) since #199 with 8 words that are false positives. 7 are painter sprite pointers at the pixel data of S2's derived 20-row waterfall sprites, and 1 is four row-map bytes. Fix: T7 accepts a derived image's pixel-data address and skips the words of a `kind = "bytes"` section, refusing one that holds a known address (commit for WS1 review). S2's row and column maps moved into such a section, with no byte change. tests/golden/test_products_preflight.py runs preflight on every product in release/products.toml.
- Next: PR 4, the menu 158 start state (parked).
- Blocked: none.
- Bench: none (no image changes; every pin is unchanged). Preflight is now tested on every release product.
