/*
 * memset, memcpy and memmove for our C on the FT-991A DSP. Our own code (ADR 0007: no C
 * library). Byte loops: the kernels call these on small buffers outside the per-sample
 * paths, so simplicity beats speed. Built with -fno-builtin and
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

void *memcpy(void *restrict dst, const void *restrict src, size_t n)
{
    unsigned char *d = dst;
    const unsigned char *s = src;

    while (n-- > 0U) {
        *d++ = *s++;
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
