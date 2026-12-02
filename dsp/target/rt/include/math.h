/*
 * Freestanding <math.h> for our C on the FT-991A DSP (dsp/target/rt/expf.c).
 * Only what the kernels use. Our own code; no C library is linked (ADR 0007).
 */
#ifndef FT991A_RT_MATH_H
#define FT991A_RT_MATH_H

float expf(float x);

#endif /* FT991A_RT_MATH_H */
