import sweep as S,numpy as np
W=np.ones((S.n,S.m));W[0]=0;o,c=S.pnl(W,S.R,S.SP,S.V,S.op,S.gap,S.fin,S.day,S.nd,0);yr=S.nd/365.25
for j in S.gs['INDICES']:
    i=np.flatnonzero(S.op[:,j]);tot=np.log(S.C[i[-1],j]/S.O[i[0],j]);y=(S.T[i[-1]]-S.T[i[0]])/31557600
    fin=np.nansum(np.where(np.isnan(S.V[:,j]),0,1/S.V[:,j])*S.gap)*S.fin[j]
    g,k=o[j,:,0].sum()/y,o[j,:,1].sum()/y
    print(f"{S.names[j]:8} from {np.datetime64(int(S.T[i[0]]),'s').astype('M8[M]')} price {tot/y:+.1%}/yr  sum(R) {S.R[:,j].sum()/y:+.1%}/yr | vol-units/yr gross {g:+.1f} cost {k:.1f} of which financing {fin/y:.1f} | resizes/yr {c[j].sum()/y:.0f} | median day vol {np.nanmedian(S.V[:,j]):.4f} | median spread {np.nanmedian(S.SP[:,j]):.5f}")
