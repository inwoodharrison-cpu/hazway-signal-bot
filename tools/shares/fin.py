import stopchk as K,better as Q,stk as S
import numpy as np
print('---')
for c in(.0005,.0015,.003,.004): 
    x,T=K.book(20,6,c);Q.rep(f'cost {c:.2%}',x,T);y=S.yr[T[:,0].astype(int)]>=2016;print('   later avg',T[y,1].mean().round(5),'per week',(y.sum()/11/52).round(1))
