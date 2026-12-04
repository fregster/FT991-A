/*
 * memset and memmove for our C on the FT-991A DSP. Our own code (ADR 0007: no C
 * library). Byte loops: the kernels call these on small buffers outside the per-sample
 * paths, so simplicity beats speed. There is no memcpy: since WS10 D10.9 (e) nothing calls
 * it (wnr_copy moves the samples), and the bytes are short in region A, so a new caller
 * fails to link rather than growing the images unseen. Built with -fno-builtin and
 * -fno-tree-loop-distribute-patterns so GCC cannot turn the loops back into calls to
 * themselves. Tested on the host by dsp/target/rt/test_rt.c.
 */
#include <string.h>

void *memset(void *dst, int value, size_t n)
{
    unsigned char *d = dst;

    while (n-- > 0U) {
        *d++ = (unsigned char)value;
    }
    return dst;
}

void *memmove(void *dst, const void *src, size_t n)
{
    unsigned char *d = dst;
    const unsigned char *s = src;

    if (d < s) {
        while (n-- > 0U) {
            *d++ = *s++;
        }
    } else if (d > s) {
        d += n;
        s += n;
        while (n-- > 0U) {
            *--d = *--s;
        }
    }
    return dst;
}
