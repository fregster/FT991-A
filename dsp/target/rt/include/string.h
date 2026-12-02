/*
 * Freestanding <string.h> for our C on the FT-991A DSP (dsp/target/rt/string.c).
 * Only what the kernels use. Our own code; no C library is linked (ADR 0007).
 */
#ifndef FT991A_RT_STRING_H
#define FT991A_RT_STRING_H

#include <stddef.h>

void *memset(void *dst, int value, size_t n);
void *memcpy(void *restrict dst, const void *restrict src, size_t n);
void *memmove(void *dst, const void *src, size_t n);

#endif /* FT991A_RT_STRING_H */
