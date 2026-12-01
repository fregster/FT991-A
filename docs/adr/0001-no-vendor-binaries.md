# ADR 0001: No vendor or third-party binaries in the repository

- Status: accepted
- Date: 2026-12-01

## Context

The project modifies Yaesu firmware. The repository is public. Yaesu's firmware images
and flashers are copyrighted and are not ours to redistribute. The same applies to
third-party modified images, and to derivatives that contain Yaesu code (decoded flat
images, full disassembly listings and patched builds).

We still want a full git audit trail of what we change relative to stock.

## Decision

1. No firmware, flasher, decoded image or full disassembly is ever committed.
   `.gitignore` excludes them by path and extension, and the pre-commit hook
   `ft991a-guard` blocks them by content (PE header, `.SFL` banner, DSP container
   signature, pinned SHA-256, size). CI runs the same hook.
2. Each stock file is pinned by SHA-256 in `src/ft991a/known_files.py`. Every build
   starts from a pinned Yaesu file and fails on anything else.
3. Changes are recorded as declarative patches: the address, the expected original
   bytes, the new bytes and a rationale. This gives the audit trail: each change against
   stock is a reviewable diff of a text file in git.
4. Releases ship tools and patch definitions only. Users build images locally.
5. Tests that need real firmware are marked `firmware`. They locate the files by hash
   under `$FT991A_FIRMWARE_DIR` and skip when the files are absent. CI coverage comes
   from synthetic fixtures alone.

## Consequences

- Anyone can audit exactly what changes from stock, without the repository hosting
  Yaesu code.
- Contributors must download the official files themselves.
- The `.SFL` de-obfuscation key (43 bytes) is published as part of the codec, for
  interoperability. It is needed to verify and rebuild images, and the project does not
  use it to redistribute firmware.
