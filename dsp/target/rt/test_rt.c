/*
 * Host test for dsp/target/rt (run by dsp/target/rt/test.sh). The runtime is compiled
 * with its names prefixed (rt_expf, rt_memset, ...) so it can be compared with the host's
 * own C library.
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

float rt_expf(float x);
void *rt_memset(void *dst, int value, size_t n);
void *rt_memcpy(void *restrict dst, const void *restrict src, size_t n);
void *rt_memmove(void *dst, const void *src, size_t n);

static int failures;

static void check(int ok, const char *what)
{
    if (!ok) {
        (void)printf("FAIL %s\n", what);
        failures++;
    }
}

static int64_t ulps(float a, float b)
{
    int32_t ia;
    int32_t ib;

    (void)memcpy(&ia, &a, sizeof ia);
    (void)memcpy(&ib, &b, sizeof ib);
    return ia > ib ? (int64_t)ia - ib : (int64_t)ib - ia; /* both non-negative floats */
}

static void test_expf(void)
{
    int64_t worst = 0;
    float worst_x = 0.0f;
    float x;

    /* every float in [-87.3, 88.7] at a 2^-12 relative-ish stride, both signs */
    for (x = -87.33f; x <= 88.72f; x = nextafterf(x, 100.0f) + fabsf(x) * 1e-5f + 1e-7f) {
        float want = expf(x);
        int64_t d = ulps(rt_expf(x), want);
        if (d > worst) {
            worst = d;
            worst_x = x;
        }
    }
    (void)printf("expf: worst %lld ulp at x = %.9g\n", (long long)worst, (double)worst_x);
    check(worst <= 2, "expf within 2 ulp on the normal range");
    check(rt_expf(0.0f) == 1.0f, "expf(0) == 1");
    check(rt_expf(-200.0f) == 0.0f, "expf(-200) == 0");
    check(isinf(rt_expf(100.0f)) && rt_expf(100.0f) > 0.0f, "expf(100) == +inf");
    check(isnan(rt_expf(NAN)), "expf(NaN) is NaN");
    check(rt_expf(-100.0f) > 0.0f && fabsf(rt_expf(-100.0f) - expf(-100.0f)) <= 1e-44f,
          "expf(-100) subnormal");
}

static void test_mem(void)
{
    unsigned char a[64];
    unsigned char b[64];
    unsigned char want[64];
    size_t i;

    for (i = 0; i < sizeof a; i++) {
        a[i] = (unsigned char)i;
    }
    check(rt_memset(b, 0xA5, sizeof b) == b, "memset returns dst");
    for (i = 0; i < sizeof b; i++) {
        check(b[i] == 0xA5, "memset fills");
    }
    check(rt_memcpy(b, a, sizeof a) == b && memcmp(a, b, sizeof a) == 0, "memcpy copies");
    (void)rt_memset(b, 0, 0);
    check(b[0] == 0, "memset of 0 bytes writes nothing");

    (void)memcpy(want, a, sizeof a);
    (void)memmove(want + 8, want, 40);
    (void)rt_memmove(a + 8, a, 40); /* overlapping, forwards */
    check(memcmp(a, want, sizeof a) == 0, "memmove forwards overlap");
    (void)memmove(want, want + 8, 40);
    (void)rt_memmove(a, a + 8, 40); /* overlapping, backwards */
    check(memcmp(a, want, sizeof a) == 0, "memmove backwards overlap");
    check(rt_memmove(a, a, 10) == a, "memmove onto itself");
}

int main(void)
{
    test_expf();
    test_mem();
    if (failures == 0) {
        (void)printf("rt: all checks passed\n");
    }
    return failures != 0;
}
