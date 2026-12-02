# FT-991A TFT V02-00: image table, image formats and the frame-image block

This note is the evidence base for `src/ft991a/tft_images.py` and for derived-image patch
records (`[[image]]`, `[[repack]]` in `patches/README.md`). All addresses are CPU addresses
in TFT V02-00 (load address 0x0C000000). Method: static disassembly with GNU objdump 2.43.1
(`-b binary -m sh2a -EB --adjust-vma=0x0C000000`) plus a census of every table entry,
run locally on the user's stock file. No image bytes or disassembly are committed.

Credit: M0OAI's [FT991A-Waterfall-Envy](https://github.com/M0OAI/FT991A-Waterfall-Envy)
(MIT) documents the image table, the row-RLE format and the frame-image block in its
`docs/firmware-notes.md`. We used it as a map only: every fact below was re-derived from our
own disassembly, and we never applied its `.ips` or ran its code. Two points differ from
that document; they are listed in §6.

## 1. Image table [verified]

- 1024 big-endian 32-bit entries at **0x0C0F34F8** (to 0x0C0F44F8). Each non-zero entry is
  the address of an image header [verified: all 1018 non-zero entries point at headers whose
  fields are consistent; see §2].
- The only literal-pool reference to 0x0C0F34F8 is in the lookup routine **0x0C037354**:
  index 0 returns NULL, otherwise `&table[index]` (index is unsigned 16-bit, no upper
  bound check) [verified].
- The generic draw routine **0x0C025A00** takes that pointer-to-entry (`r5`), loads the
  header from it and dispatches on the header type [verified]. Because it takes a pointer to
  a cell holding the header address, any 32-bit cell holding a header address works, not
  only table entries [verified code; the derived-image cell relies on this].
- Empty entries in the stock file: 0 and 1019 to 1023 [verified census].

## 2. Header layout [verified]

| offset | size | field |
|---|---|---|
| +0 | u16 | type |
| +2 | u16 | width |
| +4 | u16 | height |
| +6 | u16 | bits per pixel (0x10 in every stock header; the decoder uses `(bpp+7)>>3` bytes per pixel) |
| +8 | u16 | flags; for types 1 and 10 bit 0 selects 16-bit (set) or 32-bit (clear) row offsets |
| +10 | u16 | 0 in every stock header |
| +12 | u32 | size of the pixel data in bytes |
| +16 | u32 | address of the pixel data |
| +20 | u32 | **types 10 and 12 only**: colour key as 0x00RRGGBB |

- Types 1 and 3 have 20-byte headers. Types 10 and 12 have 24-byte headers [verified: in the
  stock layout the next image's data starts at header + 20 after a type 1 or 3 and at
  header + 24 after a type 10 or 12, for every pair].
- Stock layout of each image: data, zero padding to a 4-byte boundary, then the header
  [verified: data + size rounded up to 4 equals the header address for every image of
  types 1, 3, 10 and 12; the padding bytes are zero].
- Stock types: 527 × type 10, 347 × type 1 (one of them the empty image 1, 0 × 0 with no
  data), 124 × type 12, 16 × type 3, 4 × type 26 [verified census].
- Stock keys of type-10 images: 0x00FF00FF (504) and 0x00666666 (23). In RGB565 these are
  0xF81F and 0x632C [verified: the encoder rule in §4 reproduces every row only with these
  keys as pixel values]. The decoder reads +20 and, when a context flag is 1, converts it with
  0x0C055A54 before comparing [verified code; that 0x0C055A54 converts RGB888 to RGB565 is
  inferred].

## 3. Decoders [verified]

The draw path calls a type dispatcher whose `braf` jump table at **0x0C064574** is indexed by
`type - 1` (types 1 to 27) [verified]:

- types 1, 5, 10 and 14 → **0x0C068B94**, the row-RLE decoder;
- types 3, 7, 9, 12 and 16 → 0x0C069CC4 (raw pixels);
- other targets for types 2, 4, 6, 8, 11, 13, 15, 17, 26 and 27.

Row-RLE, as 0x0C068B94 reads it [verified code]:

- The data starts with a table of `height` row offsets, big-endian, 16-bit when flags bit 0 is
  set and 32-bit when it is clear. Each offset is relative to the data address.
- A row is a sequence of tokens. Byte `b`:
  - `b == 0` ends the row;
  - `b & 0x80`: a run of `b & 0x7F` copies of the one pixel that follows;
  - otherwise: `b` literal pixels follow.
- A pixel is `(bpp+7)>>3` bytes, big-endian (2 for RGB565).
- Types 10 and 14 skip pixels equal to the key (transparent); types 1 and 5 take the other
  branch at 0x0C069082, which never reads the key (opaque) [verified: no use of the key's
  stack slot in that branch].
- Offset 0x00FF has no special meaning to this decoder [verified code], and 10 stock rows of
  non-empty 16-bit-offset images start at offset 0x00FF [verified census].

## 4. The stock encoder rule [verified]

Every row of all 873 non-empty type-1 and type-10 stock images (22 346 rows) is reproduced
byte for byte by this rule, and every image's data is exactly the row-offset table followed by
its rows in order, with no shared rows [verified: `tests/golden/test_tft_images_real.py`]:

1. Split the row into groups of equal adjacent pixels.
2. A group of 3 or more is written as runs of at most 127. After splitting, a remainder shorter
   than 3 is treated like a short group.
3. A group shorter than 3 joins the current literal, except that a group of the key colour
   (type 10 only) is always written as a run, even of length 1 or 2. This exception applies
   only to the first chunk of a key group; a key-coloured remainder after a 127 run joins the
   literal like any other.
4. Literals are written in chunks of at most 127 (no stock literal exceeds 92).
5. The first row starts directly after the offset table; flags bit 0 is set (16-bit offsets)
   in every non-empty stock image.

## 5. Frame-image block 0x0C098A20 to 0x0C0E3F80 [verified]

- Images 825 to 832 are type 3 (raw), 316 × 61, 38 552 bytes of data each. Their data and
  20-byte headers tile the block exactly, in the address order 825, 827, 828, 829, 830, 831,
  832, 826 [verified].
- References into the block: the 8 table entries (0x0C0F41DC to 0x0C0F41F8) and the 8
  headers' data-pointer fields. No other aligned 32-bit word outside image pixel data holds an
  address in the block, so no code literal, `.data` pointer or other header points into it
  [verified census]. An address computed at run time cannot be seen by this census
  [unverified, and the reason preflight review still applies].
- Use: the code at 0x0C015866 to 0x0C015924 picks one of 825 to 832 from a settings nibble (`movi20 #825..#832`), looks
  it up with 0x0C037354 and draws it with 0x0C025A00 at (2, 137), 316 × 61 [verified]. No
  `movi20` or `mov.w` literal elsewhere in the code (0x0C000800 to 0x0C06EE4C) holds 825 to 832
  [verified census]. Because drawing dispatches on the header type, rewriting them as type 1
  (opaque row-RLE) draws the same pixels [verified code path; on-screen result unverified until
  a bench flash].
- Re-encoded as type 1, the eight frames take about 24.5 KB, which frees about 284 KB of the
  308 576-byte block [verified by the encoder on the stock file].

## 6. Differences from the M0OAI notes

- Their notes give a 20-byte header for every type. Types 10 and 12 have 24 bytes, with the
  colour key at +20 (§2).
- Their notes say a row offset of 0x00FF marks an empty row. The decoder has no such case,
  and stock images use 0x00FF for real rows (§3). It may be a convention of their encoder;
  ours does not need it.
