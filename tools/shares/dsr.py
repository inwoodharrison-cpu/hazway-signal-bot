import numpy as np,stk as S,earn
from statistics import NormalDist as ND
x,_=earn.book(earn.E0);N=ND();g=.5772
for a,b in((2000,2015),(2016,2026),(2000,2026)):
    z=x[(S.yr>=a)&(S.yr<=b)];z=np.add.reduceat(z,np.arange(0,len(z),5));T=len(z);sr=z.mean()/z.std(ddof=1);sk=((z-z.mean())**3).mean()/z.std()**3;ku=((z-z.mean())**4).mean()/z.std()**4;se=((1-sk*sr+(ku-1)/4*sr**2)/(T-1))**.5;o=[]
    for n in(1,355,12000): e=0 if n==1 else se*((1-g)*N.inv_cdf(1-1/n)+g*N.inv_cdf(1-1/(n*np.e)));o.append(f'{n} tries: {N.cdf((sr-e)/se):.0%}')
    print(a,b,'chance the edge is real, not luck of the draw',o,'skew',round(sk,1),'kurt',round(ku,1))
