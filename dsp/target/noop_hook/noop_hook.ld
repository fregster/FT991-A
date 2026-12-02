/*
 * Link script for the D6.3 no-op hook (dsp/target/build.sh, patches/dsp-noop-hook/).
 *
 * Code goes at 0x1181EC00: inside the unloaded L2 gap 0x1181EB24-0x11821FFF
 * (analysis/dsp/NOTES.md 7.1, 7.3; static evidence in analysis/dsp/dnr_v2a.md 4.5),
 * after the range WS4's DNR v2a wrapper uses (0x1181EB24-0x1181EBFF), on a 32-byte
 * fetch-packet boundary. Only .text is allowed; the build fails on any data section.
 */

ENTRY(noop_hook)

dnr_process = 0x1180DA0C;   /* NOTES 8.1, verified */

MEMORY
{
    GAP (rx) : ORIGIN = 0x1181EC00, LENGTH = 0x11822000 - 0x1181EC00
}

SECTIONS
{
    .text : { KEEP(*(.text.hook)) *(.text .text.*) } > GAP   /* entry first */
    .other : { *(.rodata .rodata.* .const .const.* .data .data.* .neardata .neardata.*
                 .fardata .fardata.* .bss .bss.* .far .far.* .switch COMMON) } > GAP
    /DISCARD/ : { *(.comment) *(.note.*) *(.c6xabi.exidx*) *(.c6xabi.extab*) }
}

ASSERT(SIZEOF(.other) == 0, "noop_hook: only .text is allowed (data placement is D6.2)")
