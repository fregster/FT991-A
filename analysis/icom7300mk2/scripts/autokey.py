"""Apply the autokey transform over [start, end) with seed p0 (static); write output.
plain[i] = stored[i] ^ ((prev + i - KEY) & 255), i absolute file offset."""
import sys
def decode(d, start, end, key, p0):
    prev = p0; out = bytearray(end - start)
    for n, i in enumerate(range(start, end)):
        v = d[i] ^ ((prev + i - key) & 255); out[n] = v; prev = v
    return out
if __name__ == '__main__':
    d = open(sys.argv[1], 'rb').read()
    s, e, k, p = (int(x, 16) for x in sys.argv[2:6])
    open(sys.argv[6], 'wb').write(decode(d, s, e, k, p))
