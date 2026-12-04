# FT-991A MAIN CAT dispatcher (WS3 D3.3)

Static analysis of MAIN V02-07. Nothing was executed and nothing was sent to a radio. Every
claim is tagged **verified**, **inferred** or **unverified**. This note covers the
mechanics: receive queue, dispatch, handler conventions, answer formatter and port routing.
The command catalogue and the deny-list are in `analysis/cat/` (`commands.yaml`, `NOTES.md`).

`scripts/cat_reconcile.py MAIN.bin analysis/cat/commands.yaml` checks the dispatcher
constants and prints one row per firmware code: handler, port-2 handler and class.

## TL;DR

- **Reconciliation passes** [verified]:
  - 113 codes in firmware;
  - all **91 documented commands map to a real handler**, with none missing;
  - 15 `?;` stubs and 7 undocumented real handlers, matching `analysis/cat/NOTES.md`.
- **Same handlers on both ports.** Port 2 differs only in that AI and the five deny-listed
  service codes (SP, JP, ZZ, E0, E8) map to its `?;` routine. [verified]
- **Answers go back to the port the command came from.** A flag selects the transmit path
  inside the shared answer routine 0x2040C. [verified]
- **Handler contract** [verified]:
  - the command is in a work buffer at 0xFF8FF4;
  - r3l holds the parameter length;
  - the handler validates the parameters and either jumps to 0x203FA (`?;`) or builds the
    answer in place and jumps to 0x2040C with r0l = answer length.
- **Port 1 (SCI4) is the USB Enhanced COM port** [inferred, strong]: the DSP-update bridge
  uses it (see `dsp_link.md` §1). Port 2 is SCI0, presumably the rear CAT jack
  [unverified].

## 1. Receive path

- **Port 1** is SCI4, RXI ISR 0x24F62 on vector 161. It runs a per-character state
  machine (state 0xFF3779; the first two characters go to 0xFF377A/7B) and arms an
  inter-character timeout. [verified]
  - The timeout comes from a table at 0x24FFE indexed by `0xFFB3BE & 3`: 10, 100, 1000 and
    3000 ticks. These are the CAT TOT menu values (10/100/1000/3000 ms), so the tick is
    probably 1 ms here [inferred].
  - A few codes switch the state machine into fixed-length or binary transfer states.
    These are the bulk-transfer and service commands; deliberately not documented here
    [verified existence].
- **Queue.** Completed commands go into a ring of 30 records of 60 (0x3C) bytes at
  0xFF9033 (count 0xFF9031, read index 0xFF9032). The last byte of a record (+0x3B) is the
  parameter length. [verified]
- **Flow control.** 0x202D0 drives port pin 0xFFFF52 bit 1 high when 28 or more records
  are queued and low otherwise. This is probably RTS/CTS towards the PC [inferred].
- **Port 2** is SCI0, vectors 144–146, with the same structure: queue at 0xFF3066, count
  0xFF3064, read index 0xFF3065, length byte 0xFF3063. [verified]

## 2. Dispatch [verified]

- **0x20340** (port 1, called from the main loop):
  1. Dequeues one record into the **work buffer 0xFF8FF4** (0x3B bytes) and saves the
     length byte in 0xFF9030.
  2. Linearly scans the code string at 0x20626 for the two letters in 0xFF8FF4/5
     (`cmp.w #0xFFFF` rejects an empty slot). The count is 0x71 = 113.
  3. If nothing matches → `?;`. On a match it stores the index (0xFF3778) and sets "busy"
     (bit 6 of 0xFF202E).
  4. Calls 0x2044E, which loads **r3l = parameter length** and switches through
     0x2C38E (inline table at 0x20462, max index 0x70).
- **0x2540E** (port 2) is the same, but:
  - it scans with count 0xE2 (226);
  - its table is at 0x2551E;
  - it sets **bit 1 of 0xFF202D** for the duration of the handler call. That flag is the
    port selector (§4).
- **The port-2 over-scan is harmless** [verified]:
  - The count 0xE2 reads 113 pairs past the code string.
  - None of those 113 extra byte pairs is a pair of uppercase letters or digits, so no real
    command can match there.
  - Even if one did, its index would exceed 0x70 and the switch helper returns without an
    answer.
- The switch helper 0x2C38E takes the return address of its `jsr` as the table base:
  a word holding the maximum index, then longword targets. An out-of-range index
  returns.

## 3. Handler contract [verified unless tagged]

| item | value |
|---|---|
| entry | r3l = number of parameter characters after the two-letter code, excluding `;` (for example `RL0;` → 1, `RL015;` → 3) |
| input | 0xFF8FF4/5 = code, 0xFF8FF6… = parameters (ASCII) |
| reject | `bra 0x203FA`: writes `?;` at 0xFF8FF4 with length 2 and falls into the answer routine |
| answer | write the answer in place, keeping the code at 0xFF8FF4/5; the parameters start at 0xFF8FF6 and end with `;`. Then `bra 0x2040C` with r0l = total length. Example: `RL` read answers `RL0nn;` with r0l = 6 |
| acknowledge | 0x203F6 sends `A;` (0x41). Used by service subcommands |
| set path | validate → update settings RAM → call 0x978E / 0x96A0 (VFO record copy-back, EEPROM dirty bits) and 0x97E8 (apply flag), then `rts` with no answer. Set commands produce no reply |
| registers | handlers clobber er0–er3 freely. Results in CCR carry are used by the helpers below |

Parameter helpers used across handlers:

| address | function |
|---|---|
| 0x20ABC | `@er2+` is an ASCII digit → carry set; otherwise carry clear |
| 0x294DE / 0x294E2 / 0x294E6 | packed BCD in r0 → binary in r3, with 1, 2 or 3 bytes of BCD |
| 0x2C3B0 | binary r0 → packed BCD r1 (table at 0x293AA, `daa`) |
| 0x2C41A | copy: `er1` → `er2`, r0h bytes. 0x2C426 copies in the opposite direction |

## 4. Answer formatter and port routing [verified]

- **0x2040C**:
  - If bit 1 of 0xFF202D is set (the command came from port 2) → jump to 0x254DC.
  - Otherwise it stores the length (0xFF3774), copies 60 bytes from 0xFF8FF4 to the port-1
    transmit buffer **0xFF63B7**, clears the TX index (0xFF3772), sets "sending" (bit 5 of
    0xFF202E) and enables SCI4 TIE (bit 7 of 0xFFFE92). The TXI ISR (vector 162, 0x25384)
    then drains the buffer.
- **0x254DC** does the same for port 2: length 0xFF2DA4, buffer 0xFF2EE8, index 0xFF2DA2,
  SCI0 TIE (bit 7 of 0xFFFF82).
- **Auto-information (AI)** answers are produced by the same handlers when the radio
  state changes [inferred; the AI emitter was not traced].
- **One answer per command.** The buffer is single and is overwritten by the next answer.
  The "sending" flag (bit 5 of 0xFF202E) gates the port-1 dequeue (0x2034A), so a new
  command is not processed until the previous answer has gone out. [verified for port 1]

## 5. Reconciliation with `analysis/cat/commands.yaml`

Output of `cat_reconcile.py` on stock V02-07 [verified]:

- **91 documented** codes, each with a non-stub handler. None is missing from firmware.
- **15 stubs**: AN BG DP DS EM EN FK FR KC MK RF RO SF VF VS. Each handler is a single
  `bra 0x203FA` (bytes `58 00 xx xx`).
- **7 undocumented real handlers**: PE, VE, SP, JP, ZZ, E0, E8.
  - SP, JP, ZZ, E0 and E8 are **deny-listed**: only code, handler and risk class are
    public (see `analysis/cat/NOTES.md` §3).
  - PE and VE are accepted on both ports.
- **Port 2** rejects with `?;`: AI, SP, JP, ZZ, E0 and E8. Every other code uses the same
  handler as on port 1.
- **Round trips to other CPUs** (the brief's open question):
  - `VE` reads 0xFFB1F0/1, which holds the DSP's reply to MAIN's 0xF0 start-up query. The
    version answer therefore includes cached DSP data and needs **no live round trip**
    [verified read; content inferred].
  - No CAT handler was found to wait on a DSP or TFT reply. Meter-type answers read values
    that MAIN refreshes periodically (`dsp_link.md` §2) [inferred; not every handler was
    traced].

## 6. Free code space for vendor commands

- **Y\*, W\* and H\* are unused** in FT-991A V02-07 [verified].
- They are **also unused in FTDX10 MAIN V01-15** [verified]. The FTDX10 code string sits at
  image offset 0x27CF2 and holds 126 codes. Compared with the FT-991A it adds
  AO AV BM CF EO FD FN KT MB SS ST SY VT and keeps the same service set.
- **FTX-1, FT-710 and FTDX101 were not checked** [unverified].
- To add a command, see `analysis/cat/NOTES.md` §4. The code string, both handler tables and
  both scan counts are packed in fixed-size blocks:
  - **Reuse a stub slot** (for example VF): rewrite its two code letters and its
    port-1/port-2 table entries. This needs no relocation, but it changes a code the
    manual does not document, which is acceptable [inferred].
  - **Relocate** the three tables to free flash (D3.6), then patch the pointers at
    0x203A8, 0x25468 and the two inline switch tables.
  - **Extend** (chosen for D7.3, §6.1): keep the stock tables, and search a vendor table
    after the stock scan fails.

### 6.1 Vendor table hook sites [verified]

The stub slots run out after BG, FK and KC (ADR 0006). `patches/cat-ext/` adds a small vendor
table that both dispatchers search **only after** the stock scan has failed. This replaces
the relocation plan above, so the 113 stock codes and both handler tables stay exactly where
they are.

- **Port 1.** The scan loop 0x203C2–0x203D7 ends with `dec.b r0h; bne 0x203C2` at
  0x203D4/0x203D6 and `bra 0x203FA` (`?;`) at 0x203D8 (`1a 00 46 ea 40 20`). The code
  stays in r3 (r3h, r3l loaded at 0x203B0/0x203B6) and is not changed inside the loop. On a
  match 0x203DA sets busy (bit 6 of 0xFF202E) and calls 0x2044E, which loads r3l from
  0xFF9030, clears bit 0 of 0xFF202E and jumps through 0x2C38E to the handler. 0x203EC
  clears busy and 0x203F4 returns to the main loop.
- **Port 2.** Same shape: loop 0x25482–0x25497, `dec.b r0h; bne 0x25482; bra 0x254CA` at
  0x25494–0x25499 (`1a 00 46 ea 40 30`). On a match it sets busy and bit 1 of 0xFF202D (the
  port selector, §4) and calls 0x25512, which loads r3l from 0xFF3063 and jumps through
  0x2C38E. Then it clears both bits and returns.
- **0x2C38E** pops its return address as the table base and ends with `jmp @er1`, so the
  handler runs with the caller's return address on the stack. A handler ends in 0x203FA or
  0x2040C, which return with `rts`.
- No branch targets 0x203D4–0x203D9 or 0x25494–0x25499, and no 32-bit literal in the image
  equals any of those addresses.
- The match index (0xFF3778 for port 1, 0xFF2DA6 for port 2) is written at 0x203DA and
  0x2549A and never read through an absolute address anywhere in the image. The vendor path
  leaves it unchanged [verified for absolute addressing; register-indirect reads not ruled
  out, and they would only see the last stock index].
- A received code of 0xFFFF is rejected before the scan (0x203BC, 0x2547C), so an erased
  vendor slot (0xFFFF) can never match.

### 6.2 Entry points for the YN and YL aliases [verified]

`patches/cat-dnr/` makes two vendor commands continue in stock handlers after rewriting the
work buffer. These are the facts that relies on (static listing of V02-07; the golden test
`tests/golden/test_cat_dnr.py` also runs both paths in the H8SX interpreter against stock).

- **RL, 0x23A42** (same entry in the port-1 and port-2 tables).
  1. `cmp.b #0x30` on 0xFF8FF6: P1 must be `0`, else `?;`.
  2. `jsr 0x9746`: loads the current VFO record into 0xFF206A–0xFF20C9 (0x60 bytes). The
     record is 0xFF20CA, or 0xFF212A when bit 7 of 0xFFB313 is set; bit 3 of 0xFF200C
     records which.
  3. r3l = 1 is the read: the low nibble of 0xFF2070, as two decimal digits at
     0xFF8FF7/8, `;` at 0xFF8FF9, r0l = 6, `bra 0x2040C` (`RL0nn;`).
  4. r3l = 3 is the set: three digits checked with 0x20ABC, P2P2 converted with 0x294DE,
     `?;` unless 1–15. The value goes into the low nibble of 0xFF2070 (high nibble kept);
     then `jsr 0x978E` (record copy-back), `jsr 0x96A0` (EEPROM dirty bits), `jsr 0x97E8`
     (apply flag) and `rts` with no answer.
  5. Any other length: `?;`. The handler reads only 0xFF8FF6–0xFF8FF8 of the buffer, never
     the code letters 0xFF8FF4/5.
- **EX, 0x21854** (same entry on both ports).
  1. Three digits at 0xFF8FF6–8 (0x20ABC), converted with 0x294E2; `?;` unless 1–153
     (the bound is the `menu-ext` hook at 0x21896, `menu.md` §7.1).
  2. r3l = 3 is the read (switch 0x1E0A6). Otherwise `jsr 0x1C948`: the length check against
     the digit count, then the set switch 0x1C968, whose case reads its own parameter (from
     0xFF8FF9) and returns carry.
  3. Carry clear: `?;`. Carry set: `jsr 0x8420` (writes the 200-byte menu block to EEPROM),
     `bset #7` of 0xFF2008, `bset #7` of 0xFF200C (the flag that runs the apply routine
     0x27966, `patches/menu-dsp/README.md`), `bset #4` of 0xFF2027, `rts` with no answer.
     The code letters are not read.
- **Buffer readers.** Absolute reads of 0xFF8FF4/5 occur only in the dispatch path
  (0x2037A dequeue, 0x203B0/0x203B6 scan, 0x20420 answer copy) and in six routines at
  0x24654–0x247DC that take 0xFF8FF4 as a pointer. The RL and EX handler bodies call none
  of them [verified]. Their callees were not all listed by hand, but the interpreter runs
  every one of them except 0x8420 (the EEPROM write) on the real bytes, and the YL and YN
  runs end with the same RAM, answer and return as the `RL0`/`EX162` runs they stand for
  [verified for the inputs the test runs]. Routines from 0x1F136 on write code
  letters into the buffer (a front-panel path that builds commands) [verified writes;
  purpose inferred].

## 7. Open questions

- The AI emitter and its triggers.
- Whether the receive path upper-cases letters: the manual calls codes case-insensitive,
  but the dispatcher compares bytes exactly [unverified].
- The physical port behind SCI0.
