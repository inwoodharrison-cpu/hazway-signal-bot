"""Forward-only SDP zone observations. Never submits a trade or backfills a call.

A zone is known only after its source candle closes. An actual fresh OANDA
stream quote must encounter it before a later closed M1/M5 reclaim qualifies.
The observed timestamp is stored separately from confirmation/quote timestamps.
"""
from collections import defaultdict
from types import SimpleNamespace

from . import book as B, gold_guard as G, goldrules as R, sdp_entry_research as SDP, liquidity_entry as L

TOUCH=.5
TTL=600
LAG=25


def init(db):
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS gold_zone_watch(
          id INTEGER PRIMARY KEY AUTOINCREMENT,zone_key TEXT,side TEXT,color TEXT,
          top REAL,bottom REAL,born REAL,opened REAL,entry REAL,quote_at REAL,
          status TEXT DEFAULT 'WATCH',last_seen REAL,m1_at REAL,m5_at REAL,
          reason TEXT, UNIQUE(zone_key,opened))""")
        con.execute("CREATE INDEX IF NOT EXISTS gold_zone_watch_recent ON gold_zone_watch(opened)")
        # What entering at the touch itself would have done. Records only; it never places or proposes a trade.
        con.execute("""CREATE TABLE IF NOT EXISTS gold_zone_watch_outcome(
          watch_id INTEGER PRIMARY KEY,side TEXT,color TEXT,opened REAL,entry REAL,stop REAL,target REAL,risk REAL,
          status TEXT DEFAULT 'OPEN',r REAL,mfe_r REAL DEFAULT 0,mae_r REAL DEFAULT 0,last_bar REAL,closed REAL,exit REAL,
          confirmed INTEGER DEFAULT 0)""")


def active_zones(bars,now):
    """Use the same strong zones as SDP Levels: 8 per kind/side, invalidated
    by completed chart closes, no future-derived levels."""
    b5=bars.get(5,[])
    b15=bars.get(15,[])
    chart=SDP.ten_minute(b5,now)
    events=sorted(SDP.zone_events(b5,5,"orange",now)+SDP.zone_events(b15,15,"blue",now))
    active=defaultdict(list);i=0
    def add(z):
        key=(z[1],z[2]);active[key].append(z);active[key]=active[key][-8:]
    for row in chart:
        t=row[0]
        while i<len(events) and events[i][0]<=t:
            add(events[i]);i+=1
        for key,zz in active.items():
            active[key]=[z for z in zz if (row[4]>=z[4] if z[2]>0 else row[4]<=z[3])]
    # A source candle that closed after the last complete chart candle is
    # known now, but wasn't visible on any earlier candle.
    while i<len(events) and events[i][0]<=now:
        add(events[i]);i+=1
    zones=[]
    for zz in active.values():
        for born,color,side,top,bottom,strong in zz:
            if strong:
                zones.append(dict(key=f"{color}:{side}:{int(born)}:{top:.5f}:{bottom:.5f}",
                    born=float(born),color=color,side=side,top=float(top),bottom=float(bottom)))
    if chart:
        # Profile for the current week, computed only from the completed prior
        # trading week. Give each line both directional possibilities.
        levels=list(SDP.purple_levels(chart))[-1]
        week=SDP.week_key(chart[-1][0]).isoformat()
        born=next(r[0] for r in chart if SDP.week_key(r[0]).isoformat()==week)
        for level in levels:
            for side in (1,-1):
                zones.append(dict(key=f"purple:{week}:{side}:{level:.5f}",born=float(born),
                                  color="purple",side=side,top=float(level),bottom=float(level)))
    return zones


def candidate(w,row,tf,quote,now,atr,sweep=None):
    """Return a forward-observed shadow entry only at a fresh completed
    reclaim, with an executable next-candle quote near the confirmation."""
    t,o,h,l,c=row[:5];closed=t+tf*60
    s=1 if w["side"]=="BUY" else -1
    top,bottom=w["top"],w["bottom"];edge=top if s>0 else bottom
    extreme=(sweep["low"] if s>0 else sweep["high"]) if sweep else l if s>0 else h
    # The exact touch must have been observed before the close, in this
    # candle, and the zone must have been known before the candle began.
    if not (w["born"]<=(sweep["time"] if sweep else t) and w["opened"]<((sweep["time"]+tf*60) if sweep else closed) and closed<=now and 0<=now-closed<=LAG):
        return None
    if not (s*(edge-extreme)>=-TOUCH and s*(c-edge)>0 and s*(c-o)>0):
        return None
    span=h-l
    if span<=0 or abs(c-o)<.25*span or (c-l if s>0 else h-c)<.60*span:
        return None
    bid,ask=quote["bid"],quote["ask"];entry=ask if s>0 else bid
    exit_quote=bid if s>0 else ask
    spread=ask-bid
    # Stops outside the far edge and wick, not inside a full zone test.
    anchor=min(bottom,l,extreme) if s>0 else max(top,h,extreme)
    buffer=max(.5,.15*atr,1.5*spread)
    required=s*(entry-anchor)+buffer
    risk=max(6.,required)
    if not 0<required<=10 or risk>10 or spread>.12*risk:
        return None
    stop=entry-s*risk
    if s*(exit_quote-stop)<=0 or abs(entry-c)>.25*risk:
        return None
    return dict(rule=SDP.RULE,bar=-int(w["id"]),side=w["side"],
                variant=f"sdp_live_{w['color']}_m{tf}_"+("sweep" if sweep else "reclaim"),
                setup_at=w["opened"],confirmation_at=closed,confirmation_price=c,
                zone=edge,zone_far=bottom if s>0 else top,invalidation=anchor,
                atr10=atr,structural_stop=stop,risk=risk,rr=2.,trail=0.,hold=12*3600)


STOP_PAST=1.0      # the hypothetical stop sits this far beyond the far edge of the zone
MIN_RISK=1.5
TARGET_R=2.
HOLD=12*3600


def hypothetical(w):
    """Entry at the touch, stop just past the zone, target 2R. The same shape the confirmed entries use."""
    s=1 if w["side"]=="BUY" else -1
    distal=w["bottom"] if s>0 else w["top"]
    stop=distal-s*STOP_PAST
    if s*(w["entry"]-stop)<MIN_RISK:stop=w["entry"]-s*MIN_RISK
    risk=s*(w["entry"]-stop)
    return dict(stop=stop,risk=risk,target=w["entry"]+s*TARGET_R*risk)


def record_outcome(db,watch_id):
    with db() as con:
        con.row_factory=__import__("sqlite3").Row
        w=con.execute("SELECT * FROM gold_zone_watch WHERE id=?",(watch_id,)).fetchone()
        if not w:return
        h=hypothetical(w)
        con.execute("""INSERT OR IGNORE INTO gold_zone_watch_outcome(watch_id,side,color,opened,entry,stop,target,risk,last_bar)
            VALUES(?,?,?,?,?,?,?,?,?)""",(w["id"],w["side"],w["color"],w["opened"],w["entry"],h["stop"],h["target"],h["risk"],w["opened"]))


def settle_outcomes(db,bars,now):
    """Walk closed 1 minute candles after each open hypothetical entry. A candle that reaches both stop and target counts as the stop."""
    closed=[r for r in bars.get(1,[]) if r[0]+60<=now]
    with db() as con:
        con.row_factory=__import__("sqlite3").Row
        for o in con.execute("SELECT * FROM gold_zone_watch_outcome WHERE status='OPEN'").fetchall():
            s=1 if o["side"]=="BUY" else -1
            mfe,mae,last,status,r,exit_,at=o["mfe_r"],o["mae_r"],o["last_bar"],"OPEN",None,None,None
            for b in closed:
                if b[0]+60<=last or b[0]+60<=o["opened"]:continue
                hi,lo,cl=b[2],b[3],b[4];last=b[0]+60
                fav=s*((hi if s>0 else lo)-o["entry"])/o["risk"];adv=s*(o["entry"]-(lo if s>0 else hi))/o["risk"]
                stop_hit=(lo<=o["stop"]) if s>0 else (hi>=o["stop"]);tp_hit=(hi>=o["target"]) if s>0 else (lo<=o["target"])
                if stop_hit:status,r,exit_,at="STOP",-1.,o["stop"],b[0]+60;mae=max(mae,1.);break
                mfe=max(mfe,fav);mae=max(mae,adv)
                if tp_hit:status,r,exit_,at="TARGET",TARGET_R,o["target"],b[0]+60;mfe=max(mfe,TARGET_R);break
                if b[0]+60-o["opened"]>=HOLD:status,r,exit_,at="TIMEOUT",s*(cl-o["entry"])/o["risk"],cl,b[0]+60;break
            con.execute("UPDATE gold_zone_watch_outcome SET status=?,r=?,mfe_r=?,mae_r=?,last_bar=?,closed=?,exit=? WHERE watch_id=?",(status,r,mfe,mae,last,at,exit_,o["watch_id"]))
        # mark which touches later confirmed, so confirmed and unconfirmed can be compared
        con.execute("UPDATE gold_zone_watch_outcome SET confirmed=1 WHERE watch_id IN (SELECT id FROM gold_zone_watch WHERE m1_at IS NOT NULL OR m5_at IS NOT NULL)")


def outcome_summary(db):
    with db() as con:
        con.row_factory=__import__("sqlite3").Row
        rows=con.execute("SELECT * FROM gold_zone_watch_outcome").fetchall()
    def block(rs):
        done=[x for x in rs if x["status"]!="OPEN"]
        wins=[x for x in done if (x["r"] or 0)>0]
        return {"touches":len(rs),"finished":len(done),"win_rate":round(len(wins)/len(done),3) if done else None,
                "avg_r":round(sum(x["r"] for x in done)/len(done),3) if done else None,
                "avg_mfe_r":round(sum(x["mfe_r"] for x in rs)/len(rs),3) if rs else None,
                "avg_mae_r":round(sum(x["mae_r"] for x in rs)/len(rs),3) if rs else None}
    return {"rule":f"entry at the touch, stop {STOP_PAST} past the zone (at least {MIN_RISK} risk), target {TARGET_R}R, give up after {HOLD//3600}h; a candle reaching both counts as the stop",
            "all_touches":block(rows),"later_confirmed":block([x for x in rows if x["confirmed"]]),"never_confirmed":block([x for x in rows if not x["confirmed"]])}


class Watch:
    def __init__(self,db):
        self.db=db;init(db);self.zone_key=None;self.zones=[];self.last_mid=None;self.inside=set();self.zone_snapshot={"zones":[],"as_of":None,"checked_at":None}

    def step(self,m,now):
        if not m or G.feed(m,now) or not m.quote.get("streaming"):
            self.last_mid=None;return 0
        quote=dict(m.quote);bars={k:list(v) for k,v in m.bars.items()}
        mid=(quote["bid"]+quote["ask"])/2
        key=tuple((tf,next((r[0] for r in reversed(bars.get(tf,[])) if r[0]+tf*60<=now),None),len(bars.get(tf,[]))) for tf in (5,15))+(int(now//600),)
        if key!=self.zone_key:
            self.zones=active_zones(bars,now);self.zone_key=key
            self.zone_snapshot={"zones":self.zones,"as_of":now,"checked_at":now}
        else:
            self.zone_snapshot={**self.zone_snapshot,"checked_at":now}
        # Record heads-up when a real quote enters a previously known zone.
        # Do not manufacture historic touch markers after a restart.
        inside={z["key"] for z in self.zones if z["bottom"]-TOUCH<=mid<=z["top"]+TOUCH}
        new_watch=[]
        with self.db() as con:
            con.execute("UPDATE gold_zone_watch SET status='EXPIRED',reason='No fresh confirmation in watch window' WHERE status IN ('WATCH','CONFIRMED') AND opened<? AND m1_at IS NULL AND m5_at IS NULL",(now-TTL,))
            con.execute("UPDATE gold_zone_watch SET status='COMPLETE' WHERE status='CONFIRMED' AND opened<?",(now-TTL,))
            active={r[0] for r in con.execute("SELECT zone_key FROM gold_zone_watch WHERE opened>=? AND status IN ('WATCH','CONFIRMED')",(now-TTL,))}
            for z in self.zones:
                if z["key"] not in inside or z["key"] in self.inside or z["key"] in active:continue
                # Purple lines and zones must be approached from the proper side,
                # not guessed from a flat quote or an earlier historic candle.
                edge=z["top"] if z["side"]>0 else z["bottom"]
                if self.last_mid is None or z["side"]*(self.last_mid-edge)<=0:continue
                if not z["born"]<=quote["ts"]<=now+2:continue
                con.execute("""INSERT OR IGNORE INTO gold_zone_watch
                    (zone_key,side,color,top,bottom,born,opened,entry,quote_at,last_seen,reason)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (z["key"],"BUY" if z["side"]>0 else "SELL",z["color"],z["top"],z["bottom"],z["born"],now,mid,quote["ts"],now,"Live zone touch; waiting for closed reclaim"))
                if con.execute("SELECT changes()").fetchone()[0]:
                    new_watch.append(con.execute("SELECT last_insert_rowid()").fetchone()[0])
        self.inside=inside;self.last_mid=mid
        for wid in new_watch:record_outcome(self.db,wid)
        settle_outcomes(self.db,bars,now)
        # A recorded live watch can independently qualify the 1m and 5m
        # variants. Both use the same observed quote, never a historical fill.
        rows=B.rows(self.db,"SELECT * FROM gold_zone_watch WHERE opened>=? AND status IN ('WATCH','CONFIRMED')",(now-TTL,))
        posted=0
        snapshot=SimpleNamespace(source=m.source,quote=quote,bars=bars)
        for w in rows:
            s=1 if w["side"]=="BUY" else -1
            distal=w["bottom"] if s>0 else w["top"]
            # Completed candles that broke the zone invalidate the watch.
            later=[r for r in [r for r in bars.get(1,[]) if r[0]+60<=now] if r[0]+60>w["opened"]]
            tolerance=3. if w["color"]=="purple" else 0.
            if any(s*(r[4]-distal)<-tolerance for r in later):
                with self.db() as con:con.execute("UPDATE gold_zone_watch SET status='INVALIDATED',reason='Closed candle broke zone' WHERE id=? AND status='WATCH'",(w["id"],))
                continue
            for tf,col in ((1,"m1_at"),(5,"m5_at")):
                if w[col] is not None:continue
                hist=[r for r in bars.get(tf,[]) if r[0]+tf*60<=now]
                if len(hist)<15:continue
                _,_,h,l,c=R._cols(hist[-30:])
                hold,sweep=L.state(hist,w["side"],now,tf)
                if hold:
                    with self.db() as con:con.execute("UPDATE gold_zone_watch SET reason=? WHERE id=? AND status='WATCH'",(hold,w["id"]))
                    continue
                g=candidate(w,hist[-1],tf,quote,now,float(R.atr(h,l,c)[-1]),sweep)
                if not g:continue
                # Guard against breakout/news/session etc. in the caller;
                # observe_entry_candidates writes only the isolated ledger.
                count=G.observe_entry_candidates(self.db,snapshot,[g],now)
                if count:
                    with self.db() as con:
                        con.execute(f"UPDATE gold_zone_watch SET {col}=?,status='CONFIRMED',reason='Closed reclaim confirmed; separate paper research' WHERE id=?",(g["confirmation_at"],w["id"]))
                    posted+=count
        return posted
