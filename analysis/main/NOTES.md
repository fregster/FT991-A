# FT-991A MAIN-CPU `.SFL` format + TX-unlock patch — analysis notes

Static analysis only. No `.exe` was executed and nothing was flashed. All
conclusions below are reproducible with the scripts in `scripts/`.

Target CPU: Renesas **H8SX/1653** (`R5F61653RN50FPV`), big-endian.
Firmware: FT-991A MAIN **V0207**, R-code **YR**.

## WS3 map documents

Later WS3 findings live in their own files next to this one:

- [`dsp_link.md`](dsp_link.md): the MAIN→DSP UART link, message format, parameter IDs and the
  DNR level traced end to end (D3.1).
- [`cat_dispatch.md`](cat_dispatch.md): the CAT receive queue, dispatcher, handler contract,
  answer formatter and port routing, reconciled with `analysis/cat/commands.yaml` (D3.3).
- [`code_placement.md`](code_placement.md): free flash above 0x3D815, calling convention,
  interrupt context, watchdog and a main-loop hook for new code (D3.6).
- [`menu.md`](menu.md): menu tables, storage, defaults, item 116 (scope span) traced, and
  how to extend or add an item (D3.2).
- [`tx_limits.md`](tx_limits.md): the transmit-limit selection and tables, to the depth needed
  for the opt-in extended-TX menu flag (D3.5).
- [`eeprom.md`](eeprom.md): the SPI settings memory (very probably FRAM), driver, partial block
  map, write triggers and where new settings should live (D3.4, partial).
- [`f0_facts.md`](f0_facts.md): SWR and CW static facts F0.1–F0.7: 0xFFB445 and resets,
  PTT sources and the TX sequencer, the serial DAC, main-loop stage chaining, the RAM audit,
  `FT3`/`FB` while keyed, and the DSP reply ISR (D3.7).

## TL;DR

* The `.SFL` is a **character-shifted Motorola S-record file** with a `;` text
  header. Each printable line is a real S-record whose every character has been
  offset by a value drawn from a **43-entry rolling key** (a permutation of
  1..43). The decoder lives in `YFSW024.exe` at VA `0x48492c`.
* Decoder validated as **exact** by reproducing the header `CHECK SUM` for
  **both** files: stock `036D3CAE`, custom `036D3C80`
  (32-bit byte sum over image `0x00000–0x5FFFF`). Encoder round-trips both
  files bit-for-bit.
* The TX-unlock patch is **10 bytes** in the decoded image: two region-gate
  `BEQ` branches turned into `NOP;NOP`, plus two frequency-limit table entries
  widened (30→50 MHz and 54→56 MHz upper edges).

## 1. The `.SFL` encoding (verified)

### File shape
* `CRLF`-terminated lines. Nine `;`-comment header lines (metadata +
  `CHECK SUM 036D3CAE(00000-5FFFF)`), one blank line, then data lines.
* Characters are all in `0x31..0x7E`.
* Data-line lengths: first line 32 (the `VS` version record), then 4096 lines
  of 42 chars (`S1` records, 16-bit address, 16 data bytes → `2+2+4+32+2`),
  then 11648 lines of 44 chars (`S2` records, 24-bit address, 16 data bytes →
  `2+2+6+32+2`), then a 28-char partial record and a 10-char `S9` terminator.

### The transform (from `YFSW024.exe` @ `0x48492c`)
For each data line, the updater does, character by character:

```
decoded_char = encoded_char - K[k]           (byte subtraction)
k = (k == 42) ? 0 : k + 1                     (advance AFTER each char)
```

* `K` is a 43-byte table at VA `0x48cb38` (max index `[0x48cb34] = 42`):
  `30 39 27 18 11h… = [30,39,27,18,17,22,25,23,36,37,41,28,13,11,6,4,3,1,2,5,
  7,12,14,15,24,29,32,34,42,43,8,9,10,16,19,20,21,26,31,33,40,35,38]`
  — a permutation of 1..43.
* `k` is a **global** (`[obj+0x390]`) that runs **continuously across the whole
  file** (it is not reset per line); it only wraps after index 42. It starts at
  0 for the first decoded character.
* Special first record: a line beginning `VS` is emitted as an `S0` record —
  the `VS` is dropped, the literal `S0` is prepended, and decoding of the
  shifted payload begins at the 3rd character (the skipped `VS` does not advance
  `k`). Decoded `S0` payload = `HEW    mot` (Renesas HEW toolchain `.mot`).
* The updater then parses the resulting text as ordinary S-records:
  `StrToInt('$' + Copy(line, 2*i+1, 2))` per byte (VA `0x4896dc` / `0x489b14`),
  loading them into a `0x80000` (512 KiB) image pre-filled with `0xFF`.

### Checksum (acceptance test — PASSED)
Header `CHECK SUM nnnnnnnn(00000-5FFFF)` = **32-bit sum of the decoded image
bytes over `0x00000..0x5FFFF` inclusive**, taken low-32-bits. The image is
0xFF-filled, and real data only spans `0x00000..0x3D808`, so the `0x3D808..
0x5FFFF` gap of `0xFF` bytes contributes to the sum.

| file   | computed | header   | match |
|--------|----------|----------|-------|
| stock  | 036D3CAE | 036D3CAE | yes   |
| custom | 036D3C80 | 036D3C80 | yes   |

(The updater separately computes a different "`(PC)`" checksum over the full
`0x80000` image — `056B3CAE` stock — shown as `CHECKSUM \n %8.8x (PC)`. That is
the program's own sanity figure, not the header value.)

## 2. Memory map / vectors (observed)

* Reset vector @ `0x00000000` = `0x000006CC` (initial PC). Vectors at `+4`/`+8`
  = `0x00000400`. H8SX exception-vector table at the base of flash, as expected.
* Code/data begin at `0x0000`; real content ends at `0x3D808`. Region checked
  by the header is `0x00000–0x5FFFF`. 512 KiB image buffer overall.

## 3. The TX-unlock patch (verified by checksum; instruction decode by hand)

Raw `.SFL` differs in **25 bytes** across lines 8 (the header `CHECK SUM`),
10331, 10332, 10337 (1-based). Decoded, this is **10 image bytes** in 4 runs,
all within one small routine + its frequency-limit table:

```
0x284f0  47 1a      -> 00 00     BEQ +0x1a  ->  NOP ; NOP
0x28502  47 08      -> 00 00     BEQ +0x08  ->  NOP ; NOP
0x28552  01 c9 c3   -> 02 fa f0  (part of a 4-byte Hz value)
0x2855b  37 f9 7f   -> 56 7d ff  (part of a 4-byte Hz value)
```

### (a) Two branch gates NOP'd  — HIGH confidence
`0x47` is H8 `BEQ` (8-bit disp); `0x00` is `NOP`. Surrounding (hand-decoded,
no H8 disassembler was installed — framing is MEDIUM confidence, branch bytes
HIGH):

```
0x284e8  MOV.B @0xFF2005, R0l     ; read a config/region byte
0x284ee  BTST  #7, R0l
0x284f0  BEQ   +0x1a              ; PATCH #1  -> NOP;NOP
0x284f2  MOV.L #0x0002854C, ER2   ; pointer toward limit table A
0x284f8  BRA   +0x28
0x284fa  MOV.B @0xFF2005, R0l
0x28500  BTST  #3, R0l
0x28502  BEQ   +0x08              ; PATCH #2  -> NOP;NOP
0x28504  MOV.L #0x0002855E, ER2   ; pointer toward limit table B
0x2850a  BRA   +0x16
```

Removing the two `BEQ`s defeats the config/region test on `0xFF2005` so the
widened limit path is always taken. The two loaded pointers (`0x2854C`,
`0x2855E`) bracket the frequency table modified below.

### (b) Frequency-limit table widened — HIGH confidence
4-byte **big-endian Hz** entries; upper edges stored as `edge − 1 Hz`:

```
0x28552  29,999,999 Hz (29.999999 MHz)  ->  49,999,999 Hz (49.999999 MHz)
0x28556  50,000,000 Hz (50.000000 MHz)  ->  unchanged      (6 m lower edge)
0x2855a  53,999,999 Hz (53.999999 MHz)  ->  55,999,999 Hz (55.999999 MHz)
```

Net effect: the HF/general-coverage TX upper edge is pushed from 30 MHz up to
50 MHz (closing the 30–50 MHz gap), and the 6 m TX upper edge from 54 MHz to
56 MHz. Together with the NOP'd region gates this is a general-coverage /
"MARS-CAP"-style **TX expansion**.

> Legality note: transmit-expansion mods remove factory band limits; using them
> outside your licensed privileges is illegal in most jurisdictions. This is a
> format/patch analysis only.

## 4. Building our own images (reverse direction)

`scripts/sfl_encode.py` is the exact inverse and round-trips both stock and
custom `.SFL` byte-for-byte:

1. Produce standard S-records from the 512 KiB image (keep the original record
   geometry: `S1` for `<0x10000`, `S2` above, `S9` terminator, 16 bytes/record,
   uppercase hex).
2. First record is the `S0 … HEW mot` header → emit as `VS` + encoded payload.
3. `encoded_char = srec_char + K[k]`, same continuous `k` (start 0, wrap at 42).
4. Recompute header `CHECK SUM` = 32-bit byte sum over `0x00000–0x5FFFF` and
   write it into the `;`-header line (format `%8.8x`).

## 5. Open questions / unverified

* The exact `BTST` bit numbers and the `MOV.L`/`BRA` framing around the two
  branches are reasoned from the H8SX opcode map, not from a real H8
  disassembler (none available on this host). The `BEQ→NOP` identification is
  solid; the precise semantics of the `0xFF2005` test are inferred.
* `0xFF2005` is assumed to be a config/region input (I/O or RAM-shadowed config)
  but was not traced to its source.
* Whether the 6 m ceiling is truly 56 MHz vs a 60 MHz hardware limit, and the
  full extent of other band tables, were not exhaustively mapped — only the two
  changed entries were decoded.
* The second `(PC)` checksum algorithm over `0x80000` is noted but not
  cross-checked against any UI display.

## Files

* `scripts/sfl_decode.py` — `.SFL` → 512 KiB flat image (+ checksum).
* `scripts/sfl_encode.py` — image/S-records → `.SFL` (round-trip self-test).
* `scripts/pe_find.py`, `scripts/disas.py` — PE string/xref + capstone disasm
  helpers used to find the decoder.
* `out/stock.bin`, `out/custom.bin` — decoded flat images (0x80000 bytes).
* `out/stock.srec`, `out/custom.srec` — decoded S-record text.
* `out/decoded_diff.txt`, `out/patch_disasm.txt` — the 10-byte diff and the
  hand disassembly around it.
