/*
 * L2 placement for DNR v2b (WS6 stage B), BORROW layout: the Wiener core state lives in
 * the stock DNF's RAM, which WS2 verified safe to borrow once all three calls into the
 * stock DNF are redirected (NOTES 7.4, issue #60); the patch set redirects them. The other
 * layout, dnr_v2b_noborrow.ld, needs no stock RAM. The memory map, the evidence for each
 * region and what is still unconfirmed are in dsp/target/README.md ("Memory map").
 *
 * LOADED bytes (code, then constants) start at 0x1181EC00, where the hook already lives
 * (the call site is retargeted there), and are carried by a patch set's [[section]] that
 * extends the record loading at 0x1181EAC4. Everything else is run-time state: NOLOAD,
 * declared in the patch set as [[reserve]] so `ft991a build` refuses any overlap.
 */
ENTRY(dnr_v2b)

/* Stock symbols (analysis/dsp/NOTES.md 8.1, 12.3). */
dnr_process = 0x1180DA0C;
stock_params_init = 0x1180EF84;

MEMORY
{
    /* Region A, 0x1181EC00-0x11821FFF: rest of the WS2 gap (v2a's wrapper ends at
     * 0x1181EBFF). */
    GAP_A  (rwx) : ORIGIN = 0x1181EC00, LENGTH = 0x11822000 - 0x1181EC00
    /* 0x11822000-0x11825C77: the stock DNF's RAM (NOTES 7.4), not loaded. */
    DNFRAM (rw)  : ORIGIN = 0x11822000, LENGTH = 0x11825C78 - 0x11822000
    /* Region B, 0x11835FC0-0x11837FFF: free top of the data area (NOTES 7.1), not loaded. */
    TOP_B  (rw)  : ORIGIN = 0x11835FC0, LENGTH = 0x11838000 - 0x11835FC0
}

SECTIONS
{
    .text 0x1181EC00 :
    {
        KEEP(*(.text.hook))          /* the entry must be the first byte */
        *(.text .text.*)
    } > GAP_A
    .const ALIGN(8) :
    {
        *(.const .const.* .rodata .rodata.*)
        /* initialised data is loaded with the image: flags that must start at zero go
           here, because nothing clears L2 at boot */
        *(.data .data.* .fardata .fardata.* .neardata .neardata.*)
        . = ALIGN(4);
    } > GAP_A
    __loaded_end = .;

    .far.wnrbuf (NOLOAD) : ALIGN(8) { *(.far.wnrbuf) } > GAP_A
    .far.wnr (NOLOAD) : ALIGN(8) { *(.far.wnr) } > DNFRAM

    .bss (NOLOAD) : ALIGN(8)
    {
        *(.far.dnf)
        *(.bss .bss.* .far .far.* .neardata.bss)
        . = ALIGN(4);
    } > TOP_B

    /DISCARD/ : { *(.comment) *(.note .note.*) *(.c6xabi.exidx* .c6xabi.extab*) }
}

ASSERT(dnr_v2b == 0x1181EC00, "the entry is not at 0x1181EC00")
