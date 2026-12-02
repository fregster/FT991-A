- Done: New-layout scope toggle, design and host model (`analysis/tft/scope_layouts.md`
  §7.13, §7.7 row colour table, §7.11 rows). SPLIT (40 + 71) and SPECTRUM ONLY (113 rows)
  both fit the verified-writable buffers A+B and C. The model has `buffer_map`,
  `power_on_scope` and `after_scope_tap`, plus an `rx-spectrum` preview. No PR yet. #155 and #141
  have landed; integration is merged in once it is green again.
- Next: PR 2, run-time drawing: the split-column painter with the row colour table, the
  per-sub-state scroll hook, the extra blits and descriptor rewrites, the record and painter
  blocks, and the bench procedure.
- Blocked: PR 2 waits for #151 (freed-tail tooling) and the engine's c2 piece. Reusing
  descriptor/cell 0x0C37D2A4 is inferred until PR 2's differential emulation against
  hash-pinned stock (maintainer-approved) proves it, with static checks and build diffs
  as well. Ignoring bit 6 is approved by the coordinator.
