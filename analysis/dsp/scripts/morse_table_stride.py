import sys
pats=[b"ETIANM",b"TEMNAI",b"EISH5",b"TMO0",b"SURWDKGO"]
for f in sys.argv[1:]:
    d=open(f,'rb').read()
    for p in pats:
        for s in (1,2,4,8,12,16):
            for off in range(0,len(d)-s*len(p)):
                if d[off]==p[0] and all(d[off+s*k]==p[k] for k in range(1,len(p))):
                    if p==b'ABCDEFGHIJ' and s==1: continue
                    print(f.split('/')[-1],p,s,hex(off)); break
