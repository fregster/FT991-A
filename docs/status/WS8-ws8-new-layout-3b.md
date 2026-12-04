- Done (local, PR 3b): the kind-3 proof. `tests/golden/test_new_layout_kind3.py` runs a
  differential emulation of the stock scope routine 0x0C01584C. SPLIT borrows 0x0C37D2A4
  [verified]. SPECTRUM ONLY must borrow 0x0C37D2A8, because 0x0C37D2A4 is the SPECTRUM path's
  own main cell (the test pins that failure) [verified]. `scope_layouts.md` §7.13 is corrected.
- Design (option E, approved). The engine grows to 7 state indices: New SPLIT = 5, New
  SPECTRUM ONLY = 6.
  - The NEW test reads bit 3 of 0x0C31CFC9 directly. 0x0C019D02(0x21) always copies those 19
    bytes and returns 0x0C31D920, never null [verified, disassembly]. It is the same bit as
    byte 0x52 bit 3 in #222.
  - The S2 tail 0x0C0B2000-0x0C0B2B80 is full. So the New tables go in Classic's reserve
    0x0C0C8B9C-0x0C0CBFFF, and each hook switches its table base when NEW. Classic's data
    bytes stay unchanged.
  - The path routine forces WATER FALL for SPLIT and SPECTRUM for SPECTRUM ONLY.
  - The S1 tap rule under NEW toggles the state byte between 0 and 4. It does nothing in TX.
  - Under NEW, menu 158 also applies: this removes #222's NEW exclusion, so 158 = 5 powers
    on in SPECTRUM ONLY. NEW -> CLASSIC re-applies 158.
- Waiting on: #219 and #222 merging into integration. 3b is based on integration after
  both.
- Next (3c): tiles with tap-to-toggle, the memory tag, the §7.11 TX parity rows, and the
  bytes-section move after #216.
