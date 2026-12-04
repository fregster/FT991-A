# WS7 (coordinating): plan for SWR PROTECT, the SWR sweep and the CW decoder

- In review: `docs/plans/swr-and-cw-decode.md`, approved by the maintainer
  (2026-12-04). It covers F0, the allocations, P1–P5, W1–W5 and C1–C7, with a new bench
  round D.
- Briefs updated: WS2 D2.6, WS3 D3.7, WS5 D5.6–D5.7, WS6 D6.5, WS7 D7.6–D7.11,
  WS8 D8.5–D8.6, WS9 D9.5–D9.7.
- Decided: D8.6 is one shared panel for CW text and the sweep plot, built after the W4
  and C6 benches.
- Updated from WS3 D3.7 (#252):
  - the inhibit hook is 0x35AE4;
  - 0xFF3800+ is not free RAM, and the project RAM area is proposed at
    0xFFB500–0xFFB7FF;
  - default-ON storage is safe;
  - `FB` while keyed cuts RF, so W3 retunes itself.
- Wave 1 PRs: #248 (D7.6), #250 (D5.6), #252 (D3.7); D2.6, D8.5 and D9.5 still running.
