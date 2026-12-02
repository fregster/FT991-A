/*
 * Real FFT of WNR_FRAME points through a WNR_FRAME/2-point complex radix-2 FFT.
 * Internal to the Wiener NR kernel. Our own code: a textbook iterative decimation-in-time
 * FFT (Cooley and Tukey, 1965) plus the standard split step for real input.
 */
#ifndef WNR_FFT_H
#define WNR_FFT_H

#include "wnr.h"

/*
 * In place. On entry buf[0..FRAME-1] is real input; on exit buf[0..FRAME+1] holds bins
 * 0..FRAME/2 as interleaved (re, im). Same scaling as numpy.fft.rfft.
 */
void wnr_rfft(float *buf);

/*
 * In place, the inverse of wnr_rfft: buf[0..FRAME+1] holds bins 0..FRAME/2 with real
 * bins 0 and FRAME/2; on exit buf[0..FRAME-1] is the real signal. Same scaling as
 * numpy.fft.irfft.
 */
void wnr_irfft(float *buf);

#endif /* WNR_FFT_H */
