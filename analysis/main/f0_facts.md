# SWR and CW static facts F0.1–F0.7 (WS3 D3.7)

Static analysis of MAIN V02-07 (`analysis/main/out/stock.bin`, disassembly
`analysis/cat/out/main_v0207_h8sx.dis`, both local only) for the plan
`docs/plans/swr-and-cw-decode.md` (items F0.1–F0.7). Nothing was executed, flashed or
sent to a radio.

Tags:

- **verified**: read from the bytes or the disassembly; addresses given.
- **inferred**: strong reasoning from verified code.
- **unverified**: not checked, or only checkable on the bench.

The SWR evidence this note builds on is in `swr_scan.md` and `swr_protect.md` (WS3 PR
#240, branch `ws3-swr-analysis`); the CW link design is in `analysis/dsp/cw_decode.md`
§3.3 (WS5 PR #241). Where this note corrects them, it says so.

Bench steps for the facts that static analysis cannot settle are in §8, written for WS9
to fold into bench round D (`docs/bench/`).

## TL;DR

| item | answer | tag |
|---|---|---|
| F0.1 | Stock writes bits 0–6 of 0xFFB445 only by copying the whole byte: the EEPROM load and save, both reset images (ROM byte 0x74DB = 0x00) and one service clone path that restores the 200-byte menu block from host data. Every instruction that names the byte touches bit 7 only. **Inverted bit 0 (1 = OFF) is safe**: every stock path gives 0 = ON, and the only way to a 1 (a foreign clone file or an EEPROM byte left by other firmware) gives OFF, which is stock behaviour. No reset-defaults patch is needed | verified (paths); inferred (no computed EEPROM write hits 0x25A) |
| F0.2 | Nine PTT-source bits mapped to writers and pins (§2.2). The TX sequencer is the state machine 0xFF2426 (0x35232): RF enable 0xFFFBA4 b2 rises about 21–38 ticks after PTT and the DSP's ACK of ID 0x10; at key-up it drops at once in most modes. **0x28324 is not the TX request** (it checks a repeater-offset frequency): P2's inhibit should hook 0x35AE4 instead | sequencer and pins verified; most source names inferred |
| F0.3 | The "external DAC" is a bit-banged chain of two serial 8-bit DACs (14-bit words: 6-bit address, 8-bit data, LSB first). 0xFF2429 is channel 8 and 0xFF242B channel 9 of the near device. Both are interpolated from the **same** effective power through one per-band alignment table, then **floored** (not capped) at the 5 W alignment point. Which channel is drive and which is the ALC reference stays unverified, and **P2 does not need it**: a cap at 0x31542 lowers both exactly as a lower RF PWR setting does | verified (code); roles unverified |
| F0.4 | One shared patch set, `main-loop-ext`, hooks the last main-loop call (0x2793C) once and runs a 16-slot table of stage pointers after the stock stage 0x511C. Each feature fills its own slot with a 4-byte section. Two sets cannot both patch 0x2793C (the build refuses overlapping entries), so this convention is required, not optional | verified (site, build rule); design |
| F0.5 | **0xFF3800–0xFF8FF3 is not free**: it is the CAT port-1 clone/service buffers (0xFF377C–0xFF6381 receive, 0xFF63B7–0xFF8FBE answer). Free RAM is above the stock data: proposed project row **0xFFB500–0xFFB7FF** (sweep 0xFFB500–0xFFB5FF, CW ring 0xFFB600–0xFFB64F, PROTECT 0xFFB650–0xFFB65F) | buffers verified; free row inferred (no reference found) |
| F0.6 | `FT3` is accepted in TX and moves the TX frequency to VFO-B. `FB` in TX retunes on the next update **without** the 0x28EBA recheck (that path is dial-only); the arbiter's 0x35BFC then drops RF enable if the new frequency is refused, about one loop pass later, and does not restore it. LPF relays can switch while keyed | code verified; carrier behaviour bench (B-F0.6) |
| F0.7 | The reply ISR stores the two reply bytes in 0xFF2D66/0xFF2D67 and routes on the query type in 0xFF2C25 at 0x6AAC. A new type 7 needs two small hooks: the classifier at 0x56B4 (8 bytes) and the router tail at 0x6AC8 (8 bytes). The ISR saves only er0, so the type-7 code must use r0 only or save what it uses. A reply whose first byte is 0x15 and that does not complete **restarts MAIN** | verified |

## 1. F0.1: 0xFFB445 (menu block byte 0x9F, EEPROM 0x25A)

### 1.1 Direct and indexed accesses [verified]

- **Absolute references:** nine, all bit 7 (menu 115): `bset`/`bclr` at 0x173AE, 0x17F64,
  0x1945E, 0x1DD06, 0x1DD12 and `btst` at 0x18A08, 0x1A276, 0x1EA78, 0x2F8C2. `bset` and
  `bclr` rewrite the byte with the other seven bits unchanged. The same nine sites and
  bytes are in the third-party image (`custom.bin`). No `@0xB445:16` form exists.
- **Pointer bases that could reach it:** no `mov.l #0xFFB445`. The neighbours are:
  - 0xFFB444 (`mov.l #0xffb444,er1` at 0x1755E, 0x18118, 0x18B86, 0x195D6): the menu
    case helpers 0x16D36 and friends do **byte** accesses through er1 (`mov.b @er1` /
    `mov.b r0l,@er1`);
  - 0xFFB442 (0x87F8 and the menu cases at 0x17568…): the save at 0x87F4 writes two
    bytes (0xFFB442–0xFFB443 → EEPROM 0x257); the word helper 0x170A0 writes
    0xFFB442–0xFFB443 only;
  - no `mov.w`/`mov.l` store to 0xFFB443 or 0xFFB444, and no `eepmov`/`movmd` anywhere in
    the image.
- **Walks over the block from 0xFFB3A6:** 0x150AC, 0x15116 and 0x1522C only **read**
  (`mov.b @er2+`) the first eight bytes (index < 8 or a running sum). They write nothing.
- **Block copies** (all `jsr 0x94B4`/`0x9594` call sites with a RAM base in 0xFFB3xx–
  0xFFB4xx were listed): only 0x8420 (save) and 0x8434 (load) span 0xFFB445, with the
  whole menu block 0xFFB3A6–0xFFB46D ↔ EEPROM 0x1BB–0x282. The general-settings load and
  save (0x8406, 0x841A) end at 0xFFB3A5.

### 1.2 Resets [verified]

| reset (operating manual p. 11) | boot entry | what reaches EEPROM 0x25A |
|---|---|---|
| Full reset (FAST + LOCK) | 0x151C → 0x82DE → 0x6EFC | 0x7070 writes ROM 0x73A6 (0x15E bytes) to EEPROM 0x125, so 0x25A ← ROM **0x74DB = 0x00** |
| Full reset except SETUP (F + power) | 0x15C4 → 0xA08 → 0x6EFC | the same 0x7070 write [entry-to-key mapping inferred] |
| Menu reset (MENU + power) | 0x1532 → 0x82EA | 0xC8 bytes from ROM 0x743C to EEPROM 0x1BB, so again 0x74DB = 0x00 |
| Memory reset (AM + power) | 0x153C → 0x8308 → 0x7574 | channel areas from EEPROM 0x3228 up; the menu block is not written |
| Blank or invalid EEPROM at boot | 0x6DEA (`jsr 0x834A`, `bne`) → 0x6EFC | as full reset |

- The post-reset fix-ups 0x7082 (0x70A0, 0x7224, 0x71D4, 0x71A2, 0x7176, 0x7142,
  0x7116) write 0xFFB464, 0xFFB314, 0xFFB3DC, 0xFFB3EB, 0xFFB3E6–E9, 0xFFB345–0xFFB350
  and their EEPROM bytes. None touches 0xFFB445 or EEPROM 0x25A.
- No immediate 0x25A appears anywhere in the image.
- Yaesu's update instructions require a full reset after every firmware update
  (`FT-991A_Firmware_Ver_Up_Manual` and the 2024 update notice). That rewrites 0x25A from
  the ROM image of the firmware just flashed. Our patch sets do not change 0x74DB.

### 1.3 Clone path [verified]

- A deny-listed service command (`cat_dispatch.md` §5) dumps the 200-byte menu block to the
  host, and its inverse restores it. Only the effect is recorded here:
  - the port-1 receive ISR collects the host's bytes at 0xFF377C (0x2523E, up to 0xE1
    bytes);
  - on a valid checksum, 0x24D40 copies 200 bytes into 0xFFB3A6–0xFFB46D, **inside the
    SCI4 receive ISR**;
  - it sets 0xFF202F bit 0, and the main-loop stage 0x1ECC8 then saves the block to EEPROM
    (0x8420).
- So after a clone, 0xFFB445 holds whatever byte the host sent. A file read from a stock
  radio carries 0 in bits 0–6. A file read from a patched radio carries that radio's
  SWR PROTECT state, which is the intended "clones carry the state".
- The second, larger service transfer (0x24E30, 0x2C01 bytes) goes to EEPROM 0x3228 up
  (channel memories). It does not touch the menu block.

### 1.4 Conclusion

**Inverted bit 0 is safe for default-ON SWR PROTECT; no reset-defaults patch is needed.**

- Every stock path that can change bit 0 either copies 0 from ROM (both resets, blank
  EEPROM) or preserves the stored bit (EEPROM load/save, `bset`/`bclr` of bit 7)
  [verified].
- A 1 can only come from outside stock V02-07: a clone file edited or made by other
  firmware, or an EEPROM byte last written by a different firmware version without the
  mandated full reset. The FT-991A firmware versions before V02-07 were not available, so
  their ROM default for this byte is **unverified**.
- That residual case is **fail-safe**: with the inverted encoding a stray 1 means OFF,
  which is exactly stock behaviour, and the menu shows OFF. It never produces a
  protection the user did not choose, and never hides one: the state is on screen.
- 94 single-byte EEPROM writes use computed addresses (`eeprom.md` §2). The ones read
  here are channel arrays far from 0x25A; that none can reach 0x25A is **inferred**, not
  proven. The fail-safe argument above covers it as well.
- If the maintainer wants ON even in that case, the alternative is the reset-defaults
  route: patch ROM 0x74DB and the new item's set-default case, and store ON as 1. That
  costs one byte patch, but a radio upgraded without a reset would then come up OFF, so
  the inverted bit is the better choice.
- **The same reasoning covers bits 1–6** for SWR PROTECT phase 2 (`swr_protect.md` §6),
  provided each field is encoded with 0 = default.

## 2. F0.2: PTT sources and key-up timing

### 2.1 Correction

`swr_scan.md` Q2 and `swr_protect.md` §5 call 0x282D6 / 0x28324 the TX request and
its permission check. **They are not.** 0x282D6 (one caller, the panel handler 0x10856)
sets 0xFF2024 bit 3, which the frequency maths reads at 0x27CB8, 0x27CCE and 0x27D4A: an
offset or reverse flag [code verified; "reverse" inferred]. 0x28324 only asks whether
that offset frequency may transmit. **P2 must not use 0x28324 as its inhibit.** The
inhibit belongs in the sequencer (§2.3) or in the arbiter's start condition.

### 2.2 Sources tested by the arbiter

Pins 0xFFFBA0/0xFFFBA1 are never written (pin-read registers); 0xFFFBA4 is an output
data register [verified; H8SX port names inferred].

| bit | writer | source | tag |
|---|---|---|---|
| 0xFF2012 b7 | 0x35D96, follows pin 0xFFFBA1 b7 (active low) | mic PTT | pin verified; name inferred |
| 0xFF2013 b1 | 0x35DD8, pin 0xFFFBA1 b4 (active low) | second hardware PTT, probably the rear DATA jack | pin verified; name inferred |
| 0xFF2012 b6 | CAT `MX` (0x22C5E/0x22C68), panel MOX 0xFBBE | MOX | verified |
| 0xFF2012 b5 | CW break-in machine 0x260E8–0x262A2; keyer state at 0x35A4E/0x35A58 | CW key-down | inferred, strong |
| 0xFF2015 b1 | 0x11110 (panel function 0x37, FM only; also clears CAT TX), cleared 0x15422; starts a tone via 0x32446 | T.CALL 1750 Hz | inferred |
| 0xFF2012 b4 | 0x3D774, cleared 0x3D602; voice-memory machine on 0xFF203B | voice-message playback | inferred |
| 0xFF202E b7 | CAT `TX` (0x241DA/0x241E4); cleared by every hardware source (0x35DA0, 0x35DE2, 0x35E24), VOX (0x30476) and the arbiter | CAT TX | verified |
| 0xFF2012 b1 | 0x3046E, pin 0xFFFBA0 b7, hang from 0xFFB3EE / 0xFFB442 (VOX DELAY / DATA VOX DELAY) | VOX | inferred |
| 0xFF2012 b3 | 0x35E1A, pin 0xFFFBA1 b6 | key line | inferred |

How the RTS/DTR PTT choices of the menu reach these bits was **not found**. In-TX abort
conditions: PLL unlock (0xFF200D b6 → 0xFF2011 b4) [verified]; ATU 0xFF2021 b7 and ATAS
0xFF204E b4 hold or end TX [verified code]; 0xFF2052 b0–2 and 0xFF2053 b3 [writers
unverified, not PA protection].

For the PROTECT latch-release rule ("all sources idle"), the full list to test is
0xFF2012 b7/b6/b5/b4/b3/b1, 0xFF2013 b1, 0xFF2015 b1 and 0xFF202E b7 [bits verified as
read by the arbiter; roles as tagged above].

### 2.3 The TX sequencer [code verified; output names inferred]

- State byte **0xFF2426**, switch at 0x35232 (states 0–12), main-loop stage 0x35202 at
  0x278FC, just before the radio update 0x27942. Timer 0xFF2427 counts down by
  0xFF23FA (helper 0x35C1E).
- **Key-down:** same pass (0x3546A): 0xFF200B b7 and b6 set; 0x35BFC tests the TX
  frequency (0x2834A → 0x2844A) and sets/clears 0xFF2011 b5; 0xFFFBA4 b0 cleared; DSP
  ID 0x10 = 1 queued; the update 0x27942 retunes and writes the band/TR latch. +4 ticks:
  0xFFFBA4 b1 set. Then a wait of 17–34 ticks (from 0x2640E + 5; skipped in CW
  break-in) **and** the DSP's ACK of ID 0x10 (0xFF2026 b2, cleared at 0x6A50). Then
  0x35AC4 sets **0xFFFBA4 b2 (RF enable, 0x35B92)**.
- **PTT to RF ≈ 21–38 ticks** plus the DSP round trip and loop latency [inferred from
  the code; 1 ms tick inferred from the QSK table 0x26436 = 15/20/25/30, matching menu
  061].
- **Key-up** (0x356CC → state 4): in most modes 0x357CE clears 0xFFFBA4 b2 at once; +4
  ticks: b1 cleared, 0xFF200B b6 cleared, ID 0x10 = 0, update in RX context; +5 ticks:
  b0 set, TX flag cleared, state 0. CW break-in holds RF for BK-IN DELAY (0xFF24D7);
  one mode class (0xFF206D & 0x38 = 0x18 or 0x20, unidentified) waits 171 ticks.
- A mode change while keyed blanks RF for 100 ticks (0xFF2428, 0x282A0 → 0x35A62).
- **0x35AC4** is re-evaluated from the arbiter (callers 0x35590, 0x355A2, 0x35700,
  0x35A8C, 0x35ABE): it **clears RF enable whenever 0x35BFC refuses the TX frequency**
  (0x35AE4 → 0x35B9C → 0x35BA6) [verified].
- **For PROTECT:** the SWR validity window is 0xFFFBA4 b2 (as `swr_protect.md` assumed);
  it rises ≥ 21 ticks after the PTT edge. An inhibit can be applied at 0x35AE4 (a hook
  on `jsr 0x35BFC` that returns carry clear while the trip latch is set): stock then
  drops RF enable through its own path every pass. This replaces the 0x28324 proposal
  [site verified; design inferred, needs the interpreter test].

## 3. F0.3: the serial DAC (0x31B3E) and 0xFF2429/0xFF242B

### 3.1 Device and wire format [verified code; device identity unverified]

- 0x31B3E calls 16 per-channel routines. Each compares a new value with its shadow byte
  (0xFF24E7–0xFF24F1) and, on a change or when the "apply" flag 0xFF200C bit 2 is set,
  jumps to the sender 0x32002 with r0l = channel and r1l = value.
- **Sender 0x32002:** `jsr 0x2B436` (port 0xFFFF5C bits 7–6 ← 10), clock low (0xFFFF5B
  bit 2), then two words, then the load pulse `jsr 0x2B486`:
  1. address 2 and the value 0xFF24F1;
  2. the channel in r0l and the value in r1l.

  Each word is 6 address bits (0x2B4F8: count 6) then 8 data bits (0x2B4F0: count 8).
  Both shifts set 0xFF200B bit 3 first, which selects `shlr` in the loop at 0x2B53A, so
  bits go **LSB first** on data 0xFFFF5B bit 3, clocked on 0xFFFF5B bit 2 (0x2B566/0x2B572).
  The load strobe is select code 5 on the port 0xFFFF59 low nibble (0x2B486 → 0x2B4AE).
- Two words per strobe means **two daisy-chained 8-bit DACs** [inferred]. The far device
  receives only address 2 (0xFF24F1, a frequency-dependent value from the tables at
  0x3209C/0x32164, routine 0x32036, which also sends its own pair through 0x32280). The
  near device receives channels 1–10.
- The part number is **unverified** (the board was not inspected; no service manual in the
  repository).

### 3.2 Near-device channel map [verified sources; roles inferred]

| ch | shadow | routine | value source |
|---|---|---|---|
| 1 | 0xFF24E7 | 0x31B80 | 0xFF24DE (mode-dependent), 0 in some TX/PTT states |
| 2 | 0xFF24E8 | 0x31C70 | ADC 0xFF24C4 with ±4 hysteresis (0xFF24D5), or 0xFF9764; a 10-tick step ramp (0xFF242C/0xFF242D) on changes of 0xFF200B bit 2 |
| 3 | 0xFF24E9 | 0x31E0A | constant 0 |
| 4 | 0xFF24EA | 0x31E24 | per-band byte 0xFFB222[0xFF23D8] |
| 5 | 0xFF24EB | 0x31E58 | 0xFFB23B or 0xFFB23C (by 0xFFFBA4 bit 1 and a mode test) |
| 6 | 0xFF24EC | 0x31EE4 | 0xFF24C1 |
| 7 | 0xFF24ED | 0x31F0C | per-band 0xFFB2B1[0xFF23D9], or 0xFF in one alignment step |
| **8** | 0xFF24EE | 0x31F48 | **0xFF2429**; in alignment step 9 (0x1818: service mode 0xFF201D bit 7 and item group 9) a forced table value (0xFF, or 0 for sub-item 7) |
| **9** | 0xFF24EF | 0x31F88 | **0xFF242B**; in AM (0xFF23D7 = 0x12) reduced by 5 with a floor at 0xFFB27B; forced to 0xA0 in alignment step 9 |
| 10 | 0xFF24F0 | 0x31FD2 | 0xFFB2B0 or 0xFFB2AF (by 0x9996) |

### 3.3 How 0xFF2429 and 0xFF242B are computed [verified]

1. 0x3149E gives the effective power in W (stored setting, then the TX MAX POWER cap
   0x31460; fixed values in service mode).
2. 0x3151E selects the band-group table: 0xFFB25B + 15·g for g < 5, 0xFFB2A3 + 12·(g − 5)
   otherwise (g = 0xFF23D9). It calls **0x31676 at 0x31542** (the 10 W tune override,
   the P2 cap point), then finds the segment for 5/10/20/50/100 W.
3. 0x312BA interpolates byte 0 of each 3-byte break point into **0xFF2429** and byte 2
   into **0xFF242B** (0x315E8). Below 5 W the lower end is 0.
4. Byte 1 of the same break points is a power-meter scale: 0x312E2–0x313AA interpolates
   it against the measured FWD (0xFF24CF, break points 0xFFB2E7/0xFFB2FF) into 0xFF242A
   and 0xFF976B (smoothed). That is the PO meter, not an output.
5. **0x3160E applies a floor, not a ceiling:** if 0xFF2429 is below the 5 W break point's
   byte 0 (0xFFB258 + 15·g, or 0xFFB2A0 + 12·(g − 5)) it is raised to it, and the same
   for 0xFF242B with byte 2 (0xFFB25A/0xFFB2A2). `swr_protect.md` §2 calls this a clamp
   to alignment maxima; that is corrected here (`cmp.b r0h,r0l; bcc` skips the store when
   the value is already ≥ the bound).

### 3.4 Conclusion for P2 and the sweep

- A cap applied at 0x31542 (after 0x31676) moves **both** channels down the same
  alignment curve, exactly as a lower RF PWR setting would. Which channel is drive and
  which is the ALC reference does not change that [verified data flow].
- **The cap cannot go below the 5 W alignment point**: the floor at 0x3160E holds both
  channels there. MIN POWER is therefore 5 W in effect, matching ADR 0013's lowest cap.
  A lower cap would need a patch to the floor and is not proposed.
- The values reach the DAC at the next ≥ 1-tick pass (0x300E0 → 0x31B3E), change-driven
  [verified]. Settling of the analogue ALC loop is a bench item (§8, B-F0.3).
- Channel roles: **unverified**. Identifying them would need probing the board, which is
  not proposed; nothing in P2 or W3 depends on it.

## 4. F0.4: main-loop stage chaining

### 4.1 Facts [verified]

- The main loop 0x278E8–0x27940 is 22 `jsr @abs:24` stages and `bra 0x278E8`
  (`code_placement.md` §5). No branch targets the inside of 0x2793C–0x2793F.
- The build refuses entries of two patch sets that overlap (`src/ft991a/build.py`), so
  two features that each patched 0x2793C could not be built together.
- No patch set on `integration` or on any WS7/WS8 branch hooks the main loop yet.
- Stages time themselves from 0xFF23FA, the ticks elapsed since the previous pass,
  written once per pass by 0x3236A. Example, the DSP 0xA2 poll 0x59A2: add 0xFF23FA to
  its own counter 0xFF2C1B; at ≥ 50, subtract 50 and act.
- **Stages added at 0x2793C run only in the main loop.** Some stock waiting loops call a
  subset of stages directly and never return to 0x278E8 while they wait: 0x8E0 (start-up
  wait), 0x1352, 0xA83C (calls 0x300A4, so the ADC and the power reference 0x31298 still
  run), and the special modes entered from 0x15A0/0x15AC/0x15B8 (0x6BB8, 0x2FEF0,
  0x3BDA2, which run 0xFFC, 0x3236A and 0x511C only). The PTT arbiter stage 0x35202 does
  not run in any of them [verified call lists]. A hook inside a stock routine (the P2
  cap at 0x31542) keeps working there; a stage does not.

### 4.2 Convention (design for WS7: `patches/main-loop-ext/`)

Modelled on `menu-ext` (`menu.md` §7):

1. **One hook, owned by one base set.** `main-loop-ext` replaces `5E 00 51 1C`
   (`jsr @0x511C`) at **0x2793C** with `jsr @mlx_run`. Every feature that adds a stage
   depends on this set; none patches 0x2793C itself.
2. **Dispatcher** `mlx_run` (about 30 bytes):

   ```
   mlx_run:
       jsr     @0x511C:24          ; the stock last stage, first and unchanged
       mov.l   er4,@-er7
       mov.l   #mlx_slots,er4
   1:  mov.l   @er4+,er0           ; slot value; N set if erased (0xFFFFFFFF)
       bmi     2f
       jsr     @er0                ; the stage
   2:  cmp.l   #mlx_slots+64,er4
       bne     1b
       mov.l   @er7+,er4
       rts
   ```

3. **Slot table:** 16 longwords; erased (0xFFFFFFFF) = empty. A feature set fills its
   slot with a 4-byte `[[section]]` holding its stage address, so two sets never write the
   same bytes. Slot order is call order.
4. **Proposed slots:** 0 `swr-protect`, 1 `swr-sweep`, 2 `cw-decode`, 3–15 free.
   PROTECT runs first so that the sweep sees a cap computed in the same pass.
5. **Stage contract:**
   - no arguments; may clobber er0–er3; must preserve er4–er6 and er7 (HEW,
     `code_placement.md` §2);
   - return with `rts`; never wait, never loop on hardware; target ≤ 0.5 ms per call,
     well under the WDT budget (`code_placement.md` §4);
   - time by accumulating 0xFF23FA, as 0x59A2 does; never read 0xFF23F8 directly;
   - do not change the interrupt mask (`ldc`/`orc` on CCR or EXR);
   - with its feature OFF, write no RAM except its own and call no stock routine, so that
     an OFF feature is identical to stock apart from the dispatcher's time.
6. **Golden test for the base set:** with every slot empty, run the stock and patched
   images through the H8SX interpreter from 0x2793C and check the same 0x511C effects,
   the same registers on return (er4 restored) and the same stack.
7. **Flash row (proposal, WS7 registers):** 0x41800–0x418FF `main-loop-ext`, dispatcher
   at 0x41800 and slot table at 0x418C0. This follows the plan's rows for
   `swr-protect` (0x40900), `swr-sweep` (0x40C00) and `cw-decode` (0x41400).

The per-pass cost with three filled slots is the dispatcher (about 16 instructions plus
16 loads) and each stage's own work. The main-loop period itself is unknown (bench item
B-F0.2c).

## 5. F0.5: RAM audit of 0xFF3800 and up

### 5.1 0xFF3800–0xFF8FF3 is not free [verified]

`code_placement.md` §6 found no absolute reference here. The region is in fact two CAT
port-1 buffers reached through bases just below it:

| path | writes | ends at |
|---|---|---|
| ordinary command receive (0xFF377C + index, index reset at ≥ 0x34) | — | 0xFF37AF |
| ordinary answer, 0x2042E | 0x3C bytes at 0xFF63B7 | 0xFF63F2 |
| service answer 0x248D2 (service mode) | 0x10A bytes | 0xFF64C0 |
| service receive 0x2518A (service mode) | `@(0xFF377F,idx)`, idx ≤ 0x104 | 0xFF3883 |
| menu-block clone receive 0x2523E / dump 0x24CEC / answer 0x24CE4 | ≤ 0xE3 bytes | 0xFF385C / 0xFF6499 |
| channel clone receive 0x25288 (`cmp.w #0x2C06`) / dump 0x24DD6 | ≤ 0x2C06 bytes | **0xFF6381** |
| channel clone answer 0x24DAE | 0x2C08 bytes at 0xFF63B7 | **0xFF8FBE** |

- Only port 1 reaches the large extents (port 2's index is a byte; its table sends the
  service codes to `?;`).
- Nothing clears these buffers after a transfer, and an aborted transfer leaves bytes.
- Other scans: no absolute operand (:8/:16/:24/:32) in the region; the only immediates
  are 0xFF63B7 and the 0xFF377x bases; no `eepmov`/`movmd`/`movsd`; the start-up init
  table 0xC7E targets only I/O; the EEPROM block helpers touch the region only at 0x1ECFE
  (clone save).
- Not excluded: about 35 calls of the copy helpers 0x2C41A/0x2C426 with register
  arguments the scan could not resolve [unverified].

Feature RAM inside the clone buffers would corrupt a clone in progress (and be
overwritten by it). **Do not allocate there.** Two small unreferenced gaps exist,
0xFF6382–0xFF63B5 (52 B) and 0xFF8FBF–0xFF8FF3 (53 B) [inferred], too small to be worth
the risk.

### 5.2 Free RAM above the stock data

- The highest stock write base is the bitmap 0xFFB482 (0x8FC4/0x8FCA, index r0l >> 3,
  no range check: worst case 0xFFB4A1) [verified site; bound inferred]. The EEPROM-image
  blocks end at 0xFFB491.
- **No absolute or immediate reference falls in 0xFFB483–0xFFB8FF** (full scan of the
  disassembly, including `@aa:16`) [verified]. The only computed accesses that can go
  higher are reads [inferred].
- 0x98A zeroes 0xFF2002–0xFFBFDF at start-up; nothing else clears this area [verified].
- **Stack:** SP is loaded only with 0xFFC000 (reset and restart paths 0x404, 0x5E8,
  0x66E, 0x6CC); no second stack and no stack frames [verified]. A call-graph bound gives
  about 130 B on the main path and about 550 B if every ISR nested, so SP stays above
  about 0xFFBD58 [inferred; 12 functions did not decode cleanly, ISR priorities not
  modelled].

### 5.3 Allocations (proposal; WS7 registers)

**Project RAM row 0xFFB500–0xFFB7FF (768 B)**, above the stock data by about 90 B and
below the inferred stack bound by about 1.3 KB, keeping the old "avoid 0xFFB800+"
advice:

| range | owner | use |
|---|---|---|
| 0xFFB500–0xFFB5FF | `swr-sweep` | 101 × (SWR, PO) + state and saved settings |
| 0xFFB600–0xFFB63F | `cw-decode` | 64-byte character ring |
| 0xFFB640–0xFFB64F | `cw-decode` | indices, `cw_rx0`/`cw_rx1`/`cw_flags`, poll counter, `C` shadow |
| 0xFFB650–0xFFB65F | `swr-protect` (recommended move, see below) | cap, flags, counters, ρ average |
| 0xFFB660–0xFFB7FF | free | |

All tags: **inferred free** (no reference of any kind found; indexed reads only).

**0xFF2D9C–0xFF2D9F** (the plan's PROTECT bytes): the dirty-bitmap accesses at 0x201F6
and 0x20204 loop r0l < 0x99 (byte ≤ 19) and 0x202BC/0x202C6 index by the menu cursor
0xFFB316, which run-time code wraps to 0–0x98 [verified]. But 0xFFB316 is loaded from
EEPROM 0x12B (0x841A) with no range check found, so a corrupt cursor ≥ 0xD0 would set bits
in bytes 26 and up [unverified]; the uncalled clear 0x2028C would also zero them.
These bytes are usable, but a corrupted trip latch could cap or refuse TX. **Recommend
moving PROTECT state to 0xFFB650–0xFFB65F**, or, if it stays, validate the bytes (for
example a check byte) in the stage.

## 6. F0.6: `FT3` + `FB` while keyed; filter and relay switching

### 6.1 `FT3` [verified]

`FT` (0x21AB0): `FT3` sets 0xFFB313 b4 (TX on VFO-B), `FT2` clears it; then 0x852C (save)
and 0x97E8 (update flag 0xFF200C b5). **No call to the gate 0x35BDE**, so it is accepted
while transmitting. The next update 0x27942 recomputes the TX frequency 0xFF23D0 from
VFO-B (0x2799C/0x279E4).

### 6.2 `FB` while keyed

- `FB` (0x21A2C): 0x976C (VFO-B to the working block), 0x8AB2, then 0x218F0 past the
  gate; 0x1343A → 0x1358E → 0x13508 write the frequency and band class 0xFF2072, VFO-B
  back (0x978E), and the full-update flag (0x97FE, 0xFF200C b7) [verified].
- **The CAT path does not reach 0x28DFA.** Its callers are only 0xB606, 0x28C98,
  0x28CF8 and 0x2BEFE (dial and panel paths), so the 0x28EBA recheck and the
  old-frequency restore described in `swr_scan.md` Q2 **do not apply to `FB`**
  [verified]. That corrects `swr_scan.md`.
- The protection that does apply is 0x35AC4: on the arbiter's next evaluation,
  0x35BFC checks the new 0xFF23D0 with 0x2844A, and if refused clears 0xFF2011 b5 and
  **RF enable 0xFFFBA4 b2** [verified]. The radio stays in TX state with no RF, and the
  refused frequency is **not** restored [inferred from the absent restore].
- **Exposure** [inferred from the stage order 0x35202 → 0x27942]: the retune happens in
  the update of one pass; the recheck in the arbiter of the next. So about one main-loop
  pass of carrier on a refused frequency is possible. The synthesiser writer (device 1,
  0x29ED8) has no TX gate [verified].
- The table checked is whatever 0x284C2 selects (`tx_limits.md`): with extended TX on, the
  wide table. **A firmware sweep (W3) must check each point against the region table
  itself before retuning**, as the ADR 0012 interlocks require.
- Whether the carrier really moves, its gap and transients: **bench B-F0.6**.

### 6.3 Filters and relays [verified code; effect inferred]

- 0x29CBE builds three latch bytes: 0xFF23DA = 0; 0xFF23DB = T/R and PA control by band
  class (b5, plus b4 when TX and permitted; pairs b2/b0, b3/b1); 0xFF23DC = LPF one-hot
  from the table at 0x29DC2 indexed by 0xFF23D7 (23 band slots onto 7 relays; 0 for
  VHF/UHF), b7 from 0xFF2023 b2.
- They are sent when they differ from the shadows 0xFF23DD–0xFF23DF or on the full-update
  flag, over the same bit-banged bus as the DAC (device select 9 on 0xFFFF59, 0x2B498),
  with software delays only.
- It runs from every 0x27942 update, in RX and TX; in TX 0xFF23D7 follows the TX
  frequency. **So the LPF relays can switch while keyed**, with no RF blanking (the
  100-tick blank is for mode changes only). A sweep must stay inside one LPF slot of the
  0x29DC2 table, or unkey around a slot change.

## 7. F0.7: DSP reply routing for a new query type

### 7.1 Stock path [verified]

- **Classifier** in the dequeue 0x5602, at 0x569C–0x56C2: r0h = ID (0xFF2D69); r0l =
  1/3/5/6 for 0xA1/0xA2/0xA5/0xF0, else 0; stored to **0xFF2C25** with `mov.b r0l,@…`,
  whose Z flag drives `beq 0x56DC` (0 = 3-byte write via the TXI ISR 0x6980; non-zero =
  query: only the ID byte goes to TDR 0xFFFF63).
- **RXI ISR 0x69EC** (vector 153) pushes **er0 only**, reads RDR 0xFFFF65 into r0l and
  clears the receive flag:
  1. DSP not ready (0xFF2026 bit 7 clear): a type-6 reply goes to the 2-byte path; a lone
     0x06 sets "ready" (bit 7) and the apply flag 0xFF200C bit 5.
  2. Write in flight (0xFF2026 bit 3) and byte 0x06: ACK. Clears bit 3 (and bit 2 if the
     message ID was 0x10), then the in-flight state.
  3. Anything else is a 2-byte reply: the first byte goes to **0xFF2D66** (sets 0xFF2026
     bit 4, inter-byte timer 0xFF2D65 = 5 ticks), the second to **0xFF2D67**; then
     `jsr 0x6AAC` and the in-flight state is cleared (0xFF2C25 = 0, bits 4 and 5).
- **Router 0x6AAC:** type 1 → running average into 0xFF2C26 (if 0xFF2008 bit 3); type 3
  → `jsr 0x59F2` with r0l/r0h = first/second; type 5 → 0xFF2C2B = first; type 6 →
  0xFFB1F1/0xFFB1F0 and "ready"; **any other type** → if the first byte is 0xC7, the
  unsolicited-message handler 0x6B3A (compares the second byte with 0xFF24B9-derived
  values and sets bits of 0xFF203B); else nothing.
- **Timeouts** (0x56F6/0x5722, from the link stage 0x55D2 every pass): the inter-byte timer
  drops a half reply after 5 ticks; the reply timer (0xFF2D64 = 15 ticks) marks the
  message for retry (bit 6), up to 3 sends (0xFF2D63; 0xF0 without limit).
- **Reset trap:** at the reply timeout, if the DSP is ready, a reply is half received
  (bit 4) and its first byte (0xFF2D66) is **0x15**, MAIN jumps to 0x6C2 and restarts
  (0x577C–0x5780). Also note that a non-0x06 byte while a *write* is in flight is taken
  as the first byte of a 2-byte reply (path 3).
- **Periodic query pattern** (0x59A2, 0xA2): every 50 ticks, only if the DSP is ready
  (0xFF2026 bit 7) and in receive (0xFF200B bit 7 clear) and a mode test passes, call
  `0x5786` with r0l = ID, r1 = 0. The 100-entry ring drops the oldest entry when full.

### 7.2 Hook design for type 7 (for WS7 C4)

Both sites have no stock branch into them [verified scan of every branch and call target].

1. **Classifier, 0x56B4–0x56BB** (`f8 06 a0 f0 47 02 f8 00`: `mov #6; cmp #0xF0; beq;
   mov #0`) → `jsr @cwq_class; nop; nop`.

   ```
   cwq_class:                     ; r0h = ID; returns r0l = type, never touches r0h
       mov.b   #6,r0l
       cmp.b   #0xF0,r0h
       beq     1f
       mov.b   #7,r0l
       cmp.b   #CW_Q,r0h          ; the query ID WS2 allocates, with bit 7 set
       beq     1f
       mov.b   #0,r0l
   1:  rts
   ```

   The next stock instruction (0x56BC, `mov.b r0l,@0xFF2C25`) sets Z from r0l, so the
   following `beq` sees the same flag as stock for every stock ID.
2. **Router tail, 0x6AC8–0x6ACF** (`cmp.b #0xC7,r0l; bne 0x6AD0; jsr 0x6B3A`) →
   `jmp @cwq_route; nop; nop`. Entered with r0h = type, r0l = first byte; the return
   address on the stack is 0x6A8E (from the `jsr 0x6AAC` at 0x6A8A).

   ```
   cwq_route:
       cmp.b   #7,r0h
       bne     2f
       mov.b   r0l,@cw_rx0:32     ; first byte
       mov.b   @0xFF2D67:32,r0l
       mov.b   r0l,@cw_rx1:32     ; second byte
       bset    #0,@cw_flags:32    ; "reply ready" for the task-level poller
       rts
   2:  cmp.b   #0xC7,r0l          ; stock behaviour for every other type
       bne     3f
       jmp     @0x6B3A:24         ; ends in rts back to 0x6A8E, as stock
   3:  rts
   ```

   It runs in the ISR, which saved only er0, so it uses r0 only.
3. **Poller and acknowledge (task level, in the `cw-decode` main-loop stage):** follow
   0x59A2. Every 50 ticks, if CW DECODE is ON, the DSP is ready and no `Q` is
   outstanding, enqueue `Q` (r1 = 0). When `cw_flags` bit 0 is set, clear it, push the
   character into the MAIN ring, and enqueue the `A` write with the sequence number.
   A `Q` that times out three times is dropped by stock; the poller simply asks again.
4. **Rule for the DSP side (WS2/WS6):** the first byte the DSP sends in a `Q` reply must
   never be 0x15. The safest form is to send the ASCII character (0x00 or 0x20–0x7E)
   first and the sequence number second. Which half of a DSP field goes first on the
   wire is a DSP-side fact (WS2 F0.8) [unverified here]; MAIN stores first → 0xFF2D66,
   second → 0xFF2D67 [verified].
5. RAM for `cw_rx0`, `cw_rx1` and `cw_flags` comes from the CW allocation in §5.

## 8. Bench steps for WS9 (round D)

Maintainer only. Stock firmware unless stated, 50 Ω dummy load, minimum power (PC005),
frequencies inside the region (stock) table, TOT (menu 036) set to 1 minute. These join
B0 `swr-scale` in the plan.

**B-F0.1 (SWR PROTECT default state; after P2 exists):**
1. Flash the patched image without a reset; open the menu and record SWR PROTECT.
2. Do the Yaesu full reset (FAST + LOCK); record it again. Expected ON both times.
3. Set OFF, power-cycle, record (expected OFF); menu reset (MENU + power), record
   (expected ON).

**B-F0.2 (key-up/key-down timing):**
1. Dummy load through a power sampler or RF detector to scope channel 1; channel 2 on the
   rear DATA-jack PTT (trigger).
2. FM, PC005. Key and release 20 times; record PTT→RF on, release→RF off, and the T/R
   relay click if audible or probeable.
3. Expected: on after about 21–38 ms; off within about 1 ms of release.
4. c) Main-loop period: not measurable from outside with stock firmware; record it in
   the first P2 test image (a stage that counts passes, read over CAT).

**B-F0.3 (cap response; after P2 exists):** with an in-line wattmeter, set RF PWR 100 W
and force a cap (test build) to 50, 20 and 5 W; record PO and the settling time. Confirms
that both DAC channels follow and that the 5 W floor holds.

**B-F0.6 (`FT3` + `FB` while keyed):**
1. VFO-A 14.100 MHz, VFO-B 14.200 MHz, FM, PC005. Send `FT3;` then `TX1;`; confirm the
   carrier on 14.200 MHz with an SDR or counter.
2. Send `FB014250000;`. Record whether the carrier moves, any gap, any `UL` or unkey, and
   `TX;` before and after. `TX0;`.
3. Repeat keyed, then `FB014360000;` (outside the band). Record on the SDR any burst at
   14.360 MHz and its length; check that `TX;` still reads 1 with no RF and that `FB;`
   reads 14.360 MHz. `TX0;`.
4. Keyed at 14.200 MHz, send `FB018100000;` (another LPF slot): listen for a relay click,
   watch the sampler for a dropout. `TX0;`.
5. Set VFO-B to another mode, key on VFO-A, send `FT3;`: expect about 100 ms with no RF.
   `TX0;`.

**Not proposed:** probing the DAC outputs to name the drive and ALC channels (needs the
radio opened; nothing depends on it).

## 9. What this note does not settle

- The tick period (1 ms, inferred twice) and the main-loop period.
- Channel roles of the serial DAC and its part number.
- RTS/DTR PTT routing; writers of 0xFF2052 b0–2.
- About 35 copy-helper calls with register arguments (RAM audit).
- Whether any computed EEPROM write reaches 0x25A (fail-safe either way, §1.4).
- The ROM default of 0xFFB445 in firmware before V02-07.
