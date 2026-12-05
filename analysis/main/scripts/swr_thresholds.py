import math
def q(rho):
    if rho>=100: return 90
    v=(10*(100+rho))//(100-rho)-10
    return min(v,90) if v<40 else 90  # flag region clamps only on overflow; report raw
def qraw(rho): return (10*(100+rho))//(100-rho)-10
def rm6(qq):
    if qq<5: return qq*65//5
    if qq<10: return (qq-5)*30//5+65
    if qq<20: return (qq-10)*35//10+95
    v=(qq-20)*125//20+130
    return min(v,255)
for s in (1.5,2,3,5):
    g=(s-1)/(s+1)
    for name,r in (("V",100*g),("P",100*g*g)):
        rho=math.ceil(r-1e-9)
        print(s,name,round(r,2),"rho>=",rho,"q=",qraw(rho),"rm6=",rm6(qraw(rho)))
print("indicated SWR at true s under P:",[(s,1+qraw(int(100*((s-1)/(s+1))**2))/10) for s in (1.5,2,3,5,10)])
