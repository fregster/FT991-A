import sys
M={'A':'.-','B':'-...','C':'-.-.','D':'-..','E':'.','F':'..-.','G':'--.','H':'....','I':'..','J':'.---','K':'-.-','L':'.-..','M':'--','N':'-.','O':'---','P':'.--.','Q':'--.-','R':'.-.','S':'...','T':'-','U':'..-','V':'...-','W':'.--','X':'-..-','Y':'-.--','Z':'--..'}
def enc(code,msbfirst,dah):
    v=1
    if msbfirst:
        for c in code: v=(v<<1)|(1 if (c=='-')==dah else 0)
    else:
        for i,c in enumerate(code): v|=(1 if (c=='-')==dah else 0)<<i
        v|=1<<len(code)
    return v
def plain(code,msbfirst,dah):  # no leading 1
    v=0
    for i,c in enumerate(code):
        b=1 if (c=='-')==dah else 0
        v = (v<<1)|b if msbfirst else v|(b<<i)
    return v
seqs={}
for msb in (True,False):
    for dah in (True,False):
        seqs['lead1 msb=%s dah1=%s'%(msb,dah)]=[enc(M[k],msb,dah) for k in sorted(M)]
        seqs['plain msb=%s dah1=%s'%(msb,dah)]=[plain(M[k],msb,dah) for k in sorted(M)]
for f in sys.argv[1:]:
    d=open(f,'rb').read()
    for name,s in seqs.items():
        for w in (1,2,4):
          for end in ('little','big'):
            pat=b''.join(x.to_bytes(w,end) for x in s[:12])
            i=d.find(pat)
            if i>=0: print(f,name,w,end,hex(i))
