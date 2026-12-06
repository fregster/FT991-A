# dnr-guard: DNR output guard

Part of `dsp-final` since the DF fix (WS10). It was built as a diagnostic for the DF mute
(audio at |x| <= 2 for tens of seconds after DNR was switched on with NLMS, WIENER or AUTO,
through DNR off and WIDTH, CONTOUR and APF changes, while the S-meter kept moving). On the
bench (image 0ebfeeab…) the latch was gone: Wiener gave 18-35 ms dropouts every 3-5 s and
NLMS went silent for tens of seconds while the guard zeroed every block. So a bad DNR
sample is what latched the later stages, and the guard stays: any bad sample that remains
costs a short dropout, not a mute. The causes found are in `patches/dnr-v2b/README.md`
("WS10 DF fix").

Patch set: `dnr-guard.toml`. Code: `dsp/target/dnr_guard/dnr_guard.s`. Proof:
`tests/golden/test_dnr_guard.py`. Our own code (CLAUDE.md rule 5).

## What it does

After the DNR has written its 48-sample block and before contour (the next stage) reads it,
the guard checks every sample x:

- If the bits of |x| are not below those of 4.0, the sample is replaced by +0.0 and a flag
  is raised. This covers a NaN, either infinity, and |x| ≥ 4.0. The test is an unsigned
  integer compare of `x << 1` against `0x81000000`, so no floating-point operation is
  involved.
- Otherwise the sample is written back with exactly the bits it was read with.

If the flag is up, the guard puts dnr_v2b's state back to start and counts the event:

| write | effect |
|---|---|
| `in_wiener = 0` | Wiener re-initialises all of `wnr` on its next block (`dnr_v2b.c`, `noise_reduction`) |
| `lms_last = 2` | `select_lms` sees a kernel change on the next LMS or NLMS block and clears the 128 shared weights, `e_prev` and `nlms_power` |
| `dnf_reset_pending = 1` | `dnf_v2b` re-initialises WS5's DNF before its next block (the flag INT5 already uses) |
| `guard_count += 1` | sticky count of guard events. It is valid while `guard_magic` = 0x47554152; L2 is not cleared at power-on, so the first event writes the magic and sets the count to 1 |

Then the guard restores every register it used and branches to contour. B3, A4 and all
other registers are as they were at the call, so contour returns straight to the chain.

On the stock-DNR paths (LMS, and DNR off) the block passes the same way. The guard only
resets something when a bad sample appears. It costs about 0.75k cycles per block, out of
a budget of 1.47M.

There is **no second check after the low-cut.** The low-cut call (0x118092B8) takes two
buffers (A4 = SP+3656, B4 = SP+3080), and a copy loop follows it. Its input and output
roles have not been verified, and wrapping it safely would need that work. Checking at the
DNR output already stops a bad DNR sample before it reaches any later stage.

## Call site (verified)

The DNR call 0x11809294 belongs to dnr-v2b, and a build refuses two sets writing the same
bytes. The guard therefore takes the next call in the chain:

```
1180929c: 10118193  callp .S2 0x11811e8c,b3     ; contour
118092a0: 120302fc  || addaw .D1X b15,770,a4    ; A4 = &buf, the block the DNR just wrote
```

Both stock words are verified in the image, in `AH067_V0112.dat` V01.12 (SHA-256 56e94400…).
The fetch packet is 0x11809280, and the offset is 0x2303 words. The replacement
`0x1FFBF413` is `callp .S2 0x11807220,b3` with the parallel bit kept, so the `addaw`
still executes with it. Nothing runs between the DNR's return and this call: 0x11809294
is followed directly by 0x1180929C.

## Placement (verified)

The guard is 256 bytes (8 fetch packets) at 0x11807220–0x1180731F. This is inside the stock
DNF family (0x11806B00–0x1180779F) and directly after dnr-v2b-nlms's 1,824 bytes at
0x11806B00. With dnr-v2b, all three calls into the family are redirected (0x1180928C,
0x11804118, 0x11814FE8; NOTES 7.4), so this code is dead. The patch pins the 256 stock
bytes by SHA-256 (b8513239…). The test checks that the set composes with the DF sets and
that those sets redirect the three calls.

## State addresses (verified)

The addresses are taken from `dsp/target/dnr_v2b_nlms/dnr_v2b_nlms.layout`, the linker
map of the C image that dnr-v2b-nlms loads:

- `lms_last` is 0x11837CE0.
- `dnf_reset_pending` is 0x11837CEC.
- `in_wiener` is 0x11837CF0.
- That image's `.bss` ends at 0x11837CF4.
- `guard_count` (0x11837CF8) and `guard_magic` (0x11837CFC) lie in region B after it. They
  are reserved here and are free (NOTES 7.4).

## Register contract (verified in the emulator)

The guard writes only A0, A1, A3, A5, A6, A7, B0, B4 and B5. It saves all nine in a
ten-word frame below B15 and restores them, and B15 is back where it was before contour is
entered. B3 and A4 are never written. So the chain and contour see every register exactly
as the stock call left it, whatever they keep live across the call. That matters because
of the 4e2f52d lesson: the TI compiler keeps some scratch registers live across calls.
Memory writes are the block itself, the frame, and, only on a guard event, the five state
words.

## The image (`dsp-final`)

Stock DSP V01.12 + `dnr-v2b/dnr-v2b-nlms.toml` + `dnr-v2a/dnr-v2a-params.toml` +
`perf-idle/perf-idle.toml` + `perf-lms/perf-lms.toml` + `dnr-guard/dnr-guard.toml` gives:

`AH067_V0112.dat` SHA-256 `acdbe8d9e94fd1cd94139ebc8bc267c3bbab1fbd2c8bf936e6580988df5a5319`
(`release/products.toml`, `dsp-final`). The first dsp-final with the guard, `6f85894c…`,
still had three write hazards in `wnr_bins` (`patches/dnr-v2b/README.md`, WS10 DF fix).

It differs from the same four sets without the guard only in the four call-site bytes and
the 256 guard bytes (and the container checksums those change). The diagnostic image the
bench ran was `0ebfeeab…`, before the WS10 kernel fixes.

## How to read the bench result

Repeat the DF runs: WIENER, NLMS and AUTO in LSB and CW, DNR level 1.

| what you hear | meaning |
|---|---|
| A short dropout (with Wiener, about 40 ms of silence and a 4 ms fade-in; with NLMS, a click as the weights restart), then normal audio, possibly repeating every few seconds | **The DNR produced a non-finite or huge sample.** In DF that sample latched in a later stateful filter (contour, APF, high-cut, low-cut, or the ×8 upsampler, none of which these controls reset) and muted the radio. The guard catches it and restarts the DNR state. If it repeats at a steady interval, the state that goes bad rebuilds each time, which points to a slow estimate in the kernel. |
| The same permanent, exact silence as DF | **The guard is not what's missing.** Either the main loop has stopped or stalled (the meter, AGC and IF filtering run in the INT5 interrupt, so the S-meter would still move), or non-finite values arrive every block from upstream of the DNR in a state the guard does not reset, or something else silences the output. Next step: the S-meter versus WIDTH check during the mute (NOTES 10.1 and 13.2). |
| Normal audio and no fault over the usual times | Same reading as the first row: the guard recovered from the event too quickly to hear. |

`guard_count` cannot be read on the bench (it is in DSP RAM). It is there for an emulator
replay or a later diagnostic that exposes it.
