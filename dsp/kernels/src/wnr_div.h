/*
 * The Wiener NR kernel's float divisions, marked so that a host build can model the
 * C674x (WS10 D10.9 (a)). Internal to the kernel.
 *
 * GCC's c6x port enables -freciprocal-math at every optimisation level, so on the DSP
 * a / b compiles to RCPSP (an 8-bit reciprocal estimate) and two Newton-Raphson steps,
 * then a multiply, and a / C for a constant C to a * RN(1 / C). A host build divides
 * correctly rounded. By default both macros are the plain division, which is what
 * every build used before they existed (the DSP image's bytes do not change).
 *
 * With WNR_C674X_DIV defined (host test builds only), WNR_DIV calls
 * wnr_c674x_div() (dsp/kernels/tests/c674x_div.c), which repeats the C674x sequence
 * with a chosen model of the RCPSP estimate, and WNR_DIV_CONST multiplies by the
 * correctly rounded reciprocal, as the DSP build does.
 */
#ifndef WNR_DIV_H
#define WNR_DIV_H

#ifdef WNR_C674X_DIV
float wnr_c674x_div(float a, float b);
#define WNR_DIV(a, b)       wnr_c674x_div((a), (b))
#define WNR_DIV_CONST(a, b) ((a) * (1.0f / (b)))
#else
#define WNR_DIV(a, b)       ((a) / (b))
#define WNR_DIV_CONST(a, b) ((a) / (b))
#endif

#endif /* WNR_DIV_H */
