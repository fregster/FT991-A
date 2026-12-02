# DSP no-op hook (`patches/dsp-noop-hook/`, WS6 D6.3)

**Status: diagnostic, NOT FOR RELEASE.** This patch set puts code compiled from our C
(`dsp/target/noop_hook/noop_hook.c`, GCC 16.2.0 for tic6x, ADR 0007) into the DSP audio
chain. The code does nothing audible. It exists to prove the integration on the bench
(`docs/bench/dsp-noop-hook.md`) before any real kernel depends on it:

- the boot loader accepts the grown `.dat` record;
- the code range is free at run time;
- compiled C returns correctly through the DNR call site.

It retargets the same call site as WS4's `dnr-v2a.toml`, so the two sets cannot be built
together (the build refuses overlapping entries).

## Design

1. **Call site.** The only call to `dnr_process`, `callp .S2 0x1180DA0C,b3` at 0x11809294
   (`93f10810`), becomes `callp .S2 0x1181EC00,b3` (`13302b10`). Only the 21-bit
   displacement changes (`analysis/dsp/NOTES.md` §8.4). The parallel `addaw` that sets
   A4 = &buf is untouched.
2. **Hook** at 0x1181EC00: `noop_hook(buf)` calls the stock `dnr_process(buf)`, then an
   empty `kernel(buf)`. A real stage-B kernel will have this structure: stock code first,
   then ours, on the same 48 samples in place.
3. **Placement.** The record that loads at 0x1181EAC4 (0x60 bytes, ending at 0x1181EB24)
   grows in address order: 220 zero bytes from 0x1181EB24, then the 96 hook bytes at the
   fetch-packet boundary 0x1181EC00. The record ends at 0x1181EC60 (0x19C bytes), and no
   record is added. The hook sits after the range WS4's v2a wrapper uses
   (0x1181EB24–0x1181EBFF), so a later set can keep both layouts.

## Machine code [verified: `dsp/target/build.sh noop_hook`, GNU binutils 2.43.1 objdump]

Built from `dsp/target/noop_hook/` with `dsp/target/build.sh`. It was built twice in
different directories, with identical bytes. The raw bytes disassembled at 0x1181EC00
match the linked ELF word for word. The SHA-256 of the 96 bytes is
`fcdc5f790b7617046cd79a83677e26b1293d231085c54118cec6d1e8b16aa7d8`, pinned in
`dsp/target/noop_hook/noop_hook.sha256`. `tests/golden/test_dsp_noop_hook.py` checks that
the patch set's section bytes have this hash. This is our code, not Yaesu's.

```
1181ec00: 07be09c2  sub .D2 b15,16,b15          ; noop_hook: 16-byte frame, SP stays 8-aligned
1181ec04: 01bc82f6  stw .D2T2 b3,*+b15(16)      ; save the return address (at the caller's *SP)
1181ec08: 1fddc193  callp .S2 0x1180da0c,b3     ; dnr_process(buf), A4 = buf on entry
1181ec0c: 023c62f4  || stw .D2T1 a4,*+b15(12)   ; save buf in the frame
1181ec10: 00000811  b .S1 0x1181ec40            ; tail call kernel(buf)
1181ec14: 023c62e4  || ldw .D2T1 *+b15(12),a4   ; A4 = buf
1181ec18: 01bc82e7  ldw .D2T2 *+b15(16),b3      ; B3 = audio_chain's return address
1181ec1c: 07800852  || addk .S2 16,b15          ; SP restored
1181ec20: 00006000  nop 4                       ; branch delay slots
1181ec24: …         (zero padding to 0x1181ec40, never executed)
1181ec40: 000c0362  b .S2 b3                    ; kernel: return to audio_chain
1181ec44: 00008000  nop 5
1181ec48: …         (zero padding to 0x1181ec60)
```

Call-site word: `0x102B3013` (file order `13302b10`) is the NOTES §8.4 formula for
W = 0x1181EC00; the same formula gives the stock word for 0x1180DA0C. Decoded in place, in
fetch packet 0x11809280 at slot 0x14, it is `callp .S2 0x1181ec00,b3`.

Convention checks against the call site (`analysis/dsp/NOTES.md` §8.2):

- A4 carries buf into `dnr_process` and into `kernel`.
- B3 is saved and restored around the call, and `kernel` returns through it straight to
  `audio_chain`.
- B15 is restored, and nothing is written below the new SP + 8 (`*SP` stays free).
- B14 and the callee-saved A10–A15/B10–B13 are never touched.
- No control register (CSR/GIE) is touched.
- Timing: the loads complete before use. The `ldw` of B3 at 0x1181EC18 is ready five
  cycles later, when `kernel` executes `b b3`.

Stack: 16 bytes more on the DNR path, which already runs past the nominal 4 KB stack
(NOTES §7.2). This is the same order as the v2a wrapper's 8 bytes. Cost: about 20 cycles
per block.

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0112.dat patches/dsp-noop-hook/dsp-noop-hook.toml -o build
```

Pin on stock V01.12 (SHA-256 `56e94400…3dc2c5`), tool `ft991a` 0.1.0. The same pin is in
`tests/golden/test_dsp_noop_hook.py`.

| set | output SHA-256 | size |
|---|---|---|
| `dsp-noop-hook.toml` (N) | `58956bb87205c7a08827ba827cbd64b279f1cedfc983d0ff1355373c1197cc99` | 124,288 |

Against stock, the loaded image changes only in the call word at 0x11809294 and in the
316 new bytes 0x1181EB24–0x1181EC5F, plus the container header (size and checksum).

## Release gate

Never released: it adds nothing for users. Its purpose is the bench run. When N passes
`docs/bench/dsp-noop-hook.md` steps 5.1–5.4 and the log is committed, two things are
established: the gap up to 0x1181EC5F is free at run time, and the boot loader accepts
the grown record. Both are **[inferred]** now; static evidence is in
`analysis/dsp/dnr_v2a.md` §4.5. DNR v2 stage B (D6.4) may then rely on them.
