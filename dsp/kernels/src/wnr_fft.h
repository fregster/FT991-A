/*
 * Real FFT of `frame` (256 or 512) points through a frame/2-point complex radix-2 FFT.
 * Internal to the Wiener NR kernel. Our own code: a textbook iterative decimation-in-time
 * FFT (Cooley and Tukey, 1965) plus the standard split step for real input. All twiddles
 * come from one quarter-wave table of exp(-2 pi i k / 512), k = 0..128.
 */
#ifndef WNR_FFT_H
#define WNR_FFT_H

#include <stddef.h>

/*
 * In place. On entry buf[0..frame-1] is real input; on exit buf[0..frame+1] holds bins
 * 0..frame/2 as interleaved (re, im). Same scaling as numpy.fft.rfft.
 */
void wnr_rfft(float *buf, size_t frame);

/*
 * In place, the inverse of wnr_rfft: buf[0..frame+1] holds bins 0..frame/2 with real
 * bins 0 and frame/2; on exit buf[0..frame-1] is the real signal. Same scaling as
 * numpy.fft.irfft.
 */
void wnr_irfft(float *buf, size_t frame);

#endif /* WNR_FFT_H */
