/*
 * L2 placement for DNR v2b (WS6 stage B), the same layout as placement/placement.ld (D6.2). The memory map, the evidence for
 * each region and what is still unconfirmed are in dsp/target/README.md ("Memory map").
 *
 * LOADED bytes (code, then constants) start at 0x1181EC00, where the hook already lives
 * (the call site is retargeted there), and are carried by a patch set's [[section]] that
 * extends the record loading at 0x1181EAC4. Everything else is run-time state: NOLOAD,
 * declared in the patch set as [[reserve]] so `ft991a build` refuses any overlap.
 */
ENTRY(dnr_v2b)

/* Stock symbols (analysis/dsp/NOTES.md 8.1). */
dnr_process = 0x1180DA0C;

MEMORY
{
    /* 0x1181EC00-0x11821FFF: rest of the WS2 gap (v2a's wrapper ends at 0x1181EBFF), then
     * 0x11822000-0x11825C77: the stock DNF's RAM, usable only once our DNF replaces the
     * stock one (WS2 issue #60). One region, because the Wiener state is one object that
     * has to cross 0x11822000. */
    SPAN  (rwx) : ORIGIN = 0x1181EC00, LENGTH = 0x11825C78 - 0x1181EC00
    /* 0x11835FC0-0x11837FFF: free top of the data area (NOTES 7.1), not loaded. */
    TOP_B (rw)  : ORIGIN = 0x11835FC0, LENGTH = 0x11838000 - 0x11835FC0
}

SECTIONS
{
    .text 0x1181EC00 :
    {
        KEEP(*(.text.hook))          /* the entry must be the first byte */
        *(.text .text.*)
    } > SPAN
    .const ALIGN(8) :
    {
        *(.const .const.* .rodata .rodata.*)
        /* initialised data is loaded with the image: flags that must start at zero go
           here, because nothing clears L2 at boot */
        *(.data .data.* .fardata .fardata.* .neardata .neardata.*)
        . = ALIGN(4);
    } > SPAN
    __loaded_end = .;

    .far.wnr (NOLOAD) : ALIGN(8) { *(.far.wnr) } > SPAN
    __span_end = .;

    .bss (NOLOAD) : ALIGN(8)
    {
        *(.far.dnf)
        *(.bss .bss.* .far .far.* .neardata.bss)
        . = ALIGN(4);
    } > TOP_B
    __top_end = .;

    /DISCARD/ : { *(.comment) *(.note .note.*) *(.c6xabi.exidx* .c6xabi.extab*) }
}

ASSERT(dnr_v2b == 0x1181EC00, "the entry is not at 0x1181EC00")
ASSERT(__loaded_end <= 0x11822000, "loaded bytes run past the WS2 gap into the stock DNF RAM")
