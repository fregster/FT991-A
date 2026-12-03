/*
 * src/wnr_fft.c as of WS10 D10.9 (a2), under its own names, for the bit-identity test
 * (tests/wnr_fft_ref.c). Same contracts as wnr_rfft and wnr_irfft.
 */
#ifndef WNR_FFT_REF_H
#define WNR_FFT_REF_H

#include <stddef.h>

void wnr_fft_ref_rfft(float *buf, size_t frame);
void wnr_fft_ref_irfft(float *buf, size_t frame);

#endif /* WNR_FFT_REF_H */
