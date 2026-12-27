# grow one folded line over each half of the brain until it fills it, then cut it into one piece per market
import numpy as np,json
from scipy.spatial import cKDTree
AX=np.array([5.6,4.9,4.1]);GAP=.50;ED=.17
def proj(p,sg):
    d=p/AX;d[:,0]=sg*np.maximum(sg*d[:,0],.058);d[:,2]=np.maximum(d[:,2],-.16);d/=np.linalg.norm(d,axis=1)[:,None]
    d[:,0]=sg*np.maximum(sg*d[:,0],.058);d[:,2]=np.maximum(d[:,2],-.16);return d*AX
def grow(sg,seed):
    r=np.random.default_rng(seed);a=np.linspace(0,2*np.pi,40,endpoint=False)
    p=proj(np.c_[sg*(2.6+1.1*np.cos(a)),1.6*np.sin(a),np.full(40,3.)]+r.normal(0,.03,(40,3)),sg);still=0
    for it in range(5200):
        n=len(p);f=((np.roll(p,1,0)+np.roll(p,-1,0))/2-p)*.22;nx=np.roll(p,-1,0)-p;el=np.linalg.norm(nx,axis=1)+1e-9;sp=(nx/el[:,None])*((el-ED)*.42)[:,None];f+=sp-np.roll(sp,1,0)
        pr=cKDTree(p).query_pairs(GAP,output_type='ndarray')
        if len(pr):
            i,j=pr.T;k=np.abs(i-j);k=np.minimum(k,n-k);m=k>3;i,j=i[m],j[m];v=p[i]-p[j];l=np.linalg.norm(v,axis=1)+1e-9;w=(v/l[:,None])*((GAP-l)*.45)[:,None]
            np.add.at(f,i,w);np.add.at(f,j,-w)
        s=np.linalg.norm(f,axis=1);f*=(np.minimum(s,.07)/(s+1e-9))[:,None];p=proj(p+f,sg)
        e=np.linalg.norm(np.roll(p,-1,0)-p,axis=1)
        if it<4300 and it%3==0:
            t=cKDTree(p);room=np.array([len(q) for q in t.query_ball_point(p,GAP*1.5)]);c=np.where((room<=np.percentile(room,60)))[0];add=r.choice(c,max(1,len(c)//60),replace=False) if n*ED<178 else np.array([],int)
        else:add=np.array([],int)
        add=np.unique(np.r_[add,np.where(e>ED*1.35)[0]])
        if len(add):p=proj(np.insert(p,add+1,(p[add]+np.roll(p,-1,0)[add])/2,axis=0),sg)
        e=np.linalg.norm(np.roll(p,-1,0)-p,axis=1);bad=np.where(e<ED*.3)[0]
        if len(bad)>1:p=np.delete(p,bad[::2],axis=0)
    t=cKDTree(p);P=t.query_pairs(GAP*.8,output_type='ndarray');k=np.abs(P[:,0]-P[:,1]);k=np.minimum(k,len(p)-k);print(sg,len(p),'len',e.sum().round(),'close',(k>5).sum())
    return p
a,b=grow(-1,4),grow(1,9)
json.dump({'ax':AX.tolist(),'l':[round(float(v),2) for q in a for v in q],'r':[round(float(v),2) for q in b for v in q]},open('curves.json','w'),separators=(',',':'))
