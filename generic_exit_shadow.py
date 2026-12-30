"""Report-only audit of the legacy generic simulator's post-entry exit path.

No entry detection, mode selection, promotion or order logic. Both legacy
market signals and Fib fill candidates are conditional on an assumed entry;
the Fib pre-fill path is not independently validated by this exit audit.
"""
import math
from collections import Counter

VERSION = "generic-exit-contiguous-shadow-v1"
MAX_BARS = 288
COST = .25   # same illustrative price-unit cost as agents.sim
SCOPE = ("Report-only exit paths conditional on emitted entries; Fib pre-fill path and signal causality not certified. "
         "Native completed bars, conservative stop-first and adverse gap-open; fixed illustrative 0.25 price-unit cost. "
         "Resolved-only R, not a continuous portfolio, broker execution or independent validation.")


def _num(v):
    return isinstance(v, (float, int)) and not isinstance(v, bool) and math.isfinite(v)


class Tape:
    def __init__(self, rows, step, as_of):
        if step not in (60,300):
            raise ValueError("shadow requires native M1 or M5")
        self.step, self.as_of = step, as_of
        self.bars, self.invalid = {}, set()
        self.end = None
        for row in rows:
            t = row.get("time")
            if not _num(t) or t % step or t+step > as_of:
                continue
            self.end = t if self.end is None else max(t,self.end)
            fields = tuple(row.get(k) for k in ("open","high","low","close"))
            if (row.get("complete") is False or not all(_num(v) for v in fields) or
                    not 0<fields[2]<=min(fields[0],fields[3])<=max(fields[0],fields[3])<=fields[1]):
                self.invalid.add(t)
            elif t in self.bars and self.bars[t]!=fields:
                self.invalid.add(t)
            else:
                self.bars[t]=fields
        for t in self.invalid:
            self.bars.pop(t,None)

    def outcome(self, s):
        if "own_R" in s or s.get("exit_plan")=="dappa":
            return "own_exit_excluded",None
        t,side=s.get("time"),s.get("side")
        levels=tuple(s.get(k) for k in ("entry","sl","tp1","tp2"))
        if (not _num(t) or t%self.step or side not in ("BUY","SELL")
                or not all(_num(v) and v>0 for v in levels)):
            return "invalid_candidate",None
        e,stop,tp1,tp2=levels
        sign=1 if side=="BUY" else -1
        risk=sign*(e-stop)
        if not (risk>0 and 0<sign*(tp1-e)<=sign*(tp2-e)):
            return "invalid_candidate",None
        if t in self.invalid:
            return "invalid_bar",None
        entrybar=self.bars.get(t)
        if entrybar is None:
            return "entry_unavailable",None
        if s.get("stopped_on_fill"):
            o,h,l,_=entrybar
            if not (l<=e<=h and (l<=stop if sign>0 else h>=stop)):
                return "invalid_fill_evidence",None
            px=min(o,stop) if sign>0 else max(o,stop)
            return "stop_on_fill",(sign*(px-e)-COST)/risk
        half=False; size=1.; pnl=0.
        for n in range(1,MAX_BARS+1):
            bt=t+n*self.step
            if bt in self.invalid:
                return "invalid_bar",None
            row=self.bars.get(bt)
            if row is None:
                return ("data_end" if self.end is None or bt>self.end else "data_gap"),None
            o,h,l,c=row
            worst,best=(l,h) if sign>0 else (h,l)
            if sign*(worst-stop)<=0:
                px=o if sign*(o-stop)<0 else stop
                return "stop",(pnl+size*sign*(px-e)-COST)/risk
            if not half and sign*(best-tp1)>=0:
                pnl+=.5*size*abs(tp1-e); size*=.5; half=True; stop=e
            if half and sign*(best-tp2)>=0:
                return "target",(pnl+size*abs(tp2-e)-COST)/risk
        return "time",(pnl+size*sign*(c-e)-COST)/risk

    def report(self, signals):
        states=Counter(); rs=[]
        for s in signals:
            state,r=self.outcome(s); states[state]+=1
            if r is not None: rs.append(r)
        excluded=states["own_exit_excluded"]
        n=sum(states.values())-excluded
        return {"version":VERSION,"scope":SCOPE,"native_seconds":self.step,"max_subsequent_bars":MAX_BARS,
                "observed":n,"resolved":len(rs),"unresolved":n-len(rs),"own_exit_excluded":excluded,
                "statuses":dict(states),"resolved_total_R":round(sum(rs),3),
                "resolved_avg_R":round(sum(rs)/len(rs),3) if rs else None,
                "resolved_win_rate":round(sum(r>0 for r in rs)/len(rs),3) if rs else None}


def safe_tape(rows, step, as_of):
    """A shadow fault must not change the legacy caller's behavior."""
    try:
        return Tape(rows,step,as_of)
    except Exception:
        return None


def safe_report(tape, signals):
    try:
        return tape.report(signals)
    except Exception:
        return {"version":VERSION,"scope":SCOPE,"status":"unavailable",
                "observed":len(signals),"resolved":None,"unresolved":None}
