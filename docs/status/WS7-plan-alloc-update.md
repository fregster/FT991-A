# WS7 (coordinating): plan allocations updated after D7.7

- In review: the allocation table in `docs/plans/swr-and-cw-decode.md` now matches D7.7
  (#269):
  - SWR PROTECT flash 0x40900–0x40FFF, RAM 0xFFB700–0xFFB70F, menu 163;
  - the sweep moves to flash 0x41000–0x417FF (the old row overlapped SWR PROTECT) and
    RAM 0xFFB500–0xFFB6FF;
  - CW flash 0x41900–0x41CFF, RAM 0xFFB710–0xFFB75F, menus 164 and 165;
  - the `main-loop-ext` dispatcher at 0x41800 with 16 slots at 0x418C0.
- Next: WS7 registers the sweep row when D7.9 starts.
