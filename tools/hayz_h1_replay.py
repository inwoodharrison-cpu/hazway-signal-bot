"""Independent exploratory replay on owner-provided M1 midpoint file.
Run: python -m tools.hayz_h1_replay /path/to/owner/m1.json
This is NOT HayZ source code or a portfolio backtest, and it never places orders.
"""
import sys, json
from pathlib import Path
import datetime as dt
import numpy as np
from tools.gold_entry_replay import load,aggregate
from scanner.shared_trade_plan import h1_poi
from scanner import book as B
from smc import structure_tf
a=load(sys.argv[1]); h=aggregate(a,60); ts=a[:,0]; split=ts[int(len(ts)*.7)]
frames={15:aggregate(a,15),60:h,240:aggregate(a,240)}
def b(r):
 return dict(time=int(r[0]),open=float(r[1]),high=float(r[2]),low=float(r[3]),close=float(r[4]),complete=True)
zones=[]
for i in range(29,len(h)):
 end=int(h[i,0]+3600); rows=[b(r) for r in h[max(0,i-95):i+1]]
 snap={"source":"oanda","sym":"XAUUSD","price_basis":"mid","observed_at":end,"bars":{60:rows,15:[]}}
 z=h1_poi(snap,end,float(h[i,4]))
 if z and z["born"]==end:zones.append(z)
# Explicit assumptions: MID only; .35 spread, .05 adverse slippage each side;
# no verified spread/calendar feed, six-hour retest window and 12-hour exit.
spread=.35;slip=.05;cost=spread/2+slip
def aligned_at(side,at):
 want="UP" if side>0 else "DOWN"
 for minutes,rows in frames.items():
  k=int(np.searchsorted(rows[:,0]+minutes*60,at,side="right"))
  if k<30 or at-(rows[k-1,0]+minutes*60)>minutes*60*2:return False
  if structure_tf([b(r) for r in rows[k-30:k]])["trend"]!=want:return False
 return True

def replay(z,method,max_stop=10,target_distance=None,aligned=False):
 side=1 if z['side']=='demand' else -1
 lo,hi=z['bottom'],z['top']
 start=int(np.searchsorted(ts,z['born'])); prev=None
 for j in range(start,len(a)-1):
  t,o,high,low,c=a[j,:5]
  if t>=z['born']+6*3600:return 'no-entry',None
  if prev is not None and t!=prev+60:return 'gap-before-entry',None
  prev=t
  if (c<lo if side==1 else c>hi):return 'invalidated',None
  touch=high>=lo and low<=hi
  if not touch:continue
  if method=='proximal_reclaim':
   if not (side*(c-(hi if side==1 else lo))>0 and side*(c-o)>0):continue
  elif method=='inside_rejection':
   if not (lo<=c<=hi and side*(c-o)>0 and abs(c-o)>=.25*(high-low)):continue
  # only act after completed bar; next-open MID must be inside or immediately beyond zone
  if ts[j+1]!=t+60:return 'gap-before-entry',None
  entry_mid=a[j+1,1]
  if B.weekend_entry_block(t+60,False,'XAUUSD'):return 'session-blocked',None
  if aligned and not aligned_at(side,t+60):return 'structure-not-aligned',None
  entry=entry_mid+side*cost
  stop_anchor=(min(lo,low)-.5) if side==1 else (max(hi,high)+.5)
  required=side*(entry-(stop_anchor-side*cost))
  if required>max_stop:return f'outside-{int(max_stop*10)}-pip-stop',None
  if required<=0:return 'wrong-side',None
  risk=max(6,required);stop=entry-side*risk;reward=target_distance if target_distance is not None else 3*risk;target=entry+side*reward
  for k in range(j+1,len(a)):
   t2,op,hh,ll,cc=a[k,:5]
   exit_open=op-side*cost
   if side*(exit_open-stop)<=0:return 'closed',side*(exit_open-entry)/risk
   if side*(exit_open-target)>=0:return 'closed',reward/risk
   # treat adverse fill first on ambiguous bar
   stop_hit=(ll-cost<=stop if side==1 else hh+cost>=stop)
   target_hit=(hh-cost>=target if side==1 else ll+cost<=target)
   if stop_hit:return 'closed',-1.
   if target_hit:return 'closed',reward/risk
   if k>j+1 and (t2-ts[k-1]>60 or t2>t+12*3600 or t2>=B.friday_flatten_at(t)):
    return 'closed',side*(exit_open-entry)/risk
  return 'unresolved',None
 return 'no-entry',None
from collections import Counter
result={"bars":len(a),"h1_complete":len(h),"zones":len(zones),"split_utc":dt.datetime.fromtimestamp(split,dt.timezone.utc).isoformat(),"assumptions":{"spread":spread,"slippage_per_side":slip,"stop":"60–100 or 60–200 Hazway pips, beyond distal and rejection wick","target":"3R or fixed 300 Hazway pips","alignment":"Optional M15, H1 and H4 confirmed trend agreement; news/spread history unavailable","notes":"exploratory midpoint-only; not exact private HayZ strategy; overlapping signals are not a portfolio."},"sets":{}}
for name,subset in (('development',[z for z in zones if z['born']<split]),('held_out',[z for z in zones if z['born']>=split])):
 result['sets'][name]={}
 for mode in ('first_touch_next_open','proximal_reclaim','inside_rejection'):
  for label,maxstop,target,align in (('100cap_3R',10,None,False),('100cap_300',10,30,False),('200cap_300',20,30,False),('200cap_300_aligned',20,30,True)):
   out=[replay(z,mode,maxstop,target,align) for z in subset];rs=[r for status,r in out if r is not None]
   result['sets'][name][mode+'_'+label]={"zones":len(subset),"status":dict(Counter(x for x,_ in out)),"closed":len(rs),"net_r":round(sum(rs),3),"win_rate":round(sum(r>0 for r in rs)/len(rs),3) if rs else None}
print(json.dumps(result,indent=2))
