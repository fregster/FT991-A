/*
 * L2 placement for DNR v2b with NLMS (WS11 D11.3): the no-borrow layout
 * (dnr_v2b_noborrow.ld), only WS2's two cleared regions (NOTES 7.3, 7.4), no stock RAM.
 * The C is built with -DDNR_V2B_NLMS (cflags), which adds lms_select, nlms_power and
 * lms_last to the flags after wnr. The NLMS kernel's scratch is the start of wnr: the patch set
 * (patches/dnr-v2b/dnr-v2b-nlms.toml) links the kernel with nlms_scratch at wnr's address
 * in dnr_v2b_nlms.layout, and tests/golden/test_dnr_v2b_nlms.py checks both. The memory
 * map is in dsp/target/README.md ("Memory map").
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

    .bss (NOLOAD) : ALIGN(8)
    {
        *(.far.dnf)
        *(.far.wnr)
        *(.bss .bss.* .far .far.* .neardata.bss)
        . = ALIGN(4);
    } > TOP_B

    /DISCARD/ : { *(.comment) *(.note .note.*) *(.c6xabi.exidx* .c6xabi.extab*) }
}

ASSERT(dnr_v2b == 0x1181EC00, "the entry is not at 0x1181EC00")
