"""Common spoken trade-activity questions; identical answer in every Jarvis UI.

Read-only recorded Gold Signal Bot calls and separate Gold Auto paper ledger.
Do not infer broker fills or count unexecuted research candidates.
"""
import datetime as dt
import math
import re
import sqlite3
import time
from contextlib import closing
from zoneinfo import ZoneInfo

UK=ZoneInfo("Europe/London")
_OPEN_SIGNAL=("OPEN","TP1")
_VALID_SIGNAL=("OPEN","TP1","TP2","SL","BE","BE0","EOD")

def classify(question,now=None):
    q=re.sub(r"[^a-z0-9 ]"," ",str(question or "").lower())
    q=" ".join(q.split())
    q=re.sub(r"^(?:hey )?(?:jarvis|hazway) ","",q)
    if not re.search(r"\b(?:trade(?:s|d)?|signal(?:s)?|calls?|position(?:s)?)\b",q):
        return None
    if re.search(r"\b(?:why|should|could|would|backtest|strategy|strategies|per day|draw|show chart|how to|risk|profit|loss|tp1|tp2|stop loss)\b",q):
        return None
    if not re.match(r"^(?:please )?(?:have|has|did|do|are|is|what|how many|any|show|tell|check|number of|trades|signals|open)",q):
        return None
    # Do not intercept an explicit instruction to send/place/open an order.
    if re.match(r"^(?:please )?(?:open (?:a|one|new)|place|send|execute|buy|sell|close)",q):
        return None
    if "tomorrow" in q or re.search(r"\b(?:last month|last year|next|on monday|since\s+\d{4})\b",q):
        return None
    stamp=time.time() if now is None else float(now)
    local=dt.datetime.fromtimestamp(stamp,UK)
    start=local.replace(hour=0,minute=0,second=0,microsecond=0)
    label="today (UK time)"; end=stamp
    if "yesterday" in q:
        end=start.timestamp();start-=dt.timedelta(days=1);label="yesterday (UK time)"
    elif re.search(r"\b(?:this week|so far this week)\b",q):
        start-=dt.timedelta(days=start.weekday());label="this week (UK time)"
    elif re.search(r"\b(?:ever|all time|in total)\b",q):
        start=dt.datetime.fromtimestamp(0,UK);label="in the retained history"
    else:
        h=re.search(r"\b(?:last|past)\s+(\d{1,2})\s+hours?\b",q)
        if h and 1<=int(h.group(1))<=48:
            start=dt.datetime.fromtimestamp(stamp-3600*int(h.group(1)),UK);label=f"in the last {int(h.group(1))} hours"
    open_now=bool(re.search(r"\b(?:open (?:trades|positions|signals)|(?:trades|positions|signals) open|currently open|still open|running trades)\b",q)) and not re.search(r"\b(?:opened|open any|today|yesterday|week|last|past)\b",q)
    if open_now: label="currently open"
    scope="signal" if re.search(r"\b(?:signal bot|signal(?:s)?|calls?)\b",q) and "auto" not in q else "auto" if re.search(r"\b(?:auto|auto trader)\b",q) and "signal" not in q else "both"
    return {"start":start.timestamp(),"end":end,"label":label,"open_now":open_now,"scope":scope}

def _exists(con,name):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone())

def activity(sc,query,role="owner",now=None):
    stamp=time.time() if now is None else float(now)
    start,end=query["start"],query["end"]
    out={"signal":None,"auto":None,"broker":None,"scope":query["scope"],"window":query["label"],"open_now":query["open_now"]}
    # Public voices have no account or Auto ledger entitlement. The Signal Bot
    # is a published paper-call ledger; expose count only, no prices/identities.
    try:
        with closing(sc.S.db()) as con:
            con.execute("PRAGMA query_only=ON")
            con.execute("PRAGMA busy_timeout=250")
            if query["scope"] in ("signal","both") and _exists(con,"signals"):
                a=dt.datetime.fromtimestamp(start,dt.timezone.utc).isoformat()
                b=dt.datetime.fromtimestamp(end,dt.timezone.utc).isoformat()
                # UTC-normalized timestamps; exclude future, null/unparseable
                # times and unrecognized states rather than call them trades.
                rows=con.execute("SELECT status,COUNT(*) FROM signals WHERE symbol='XAUUSD' AND julianday(received)<julianday(?) AND julianday(received)>=julianday(?) GROUP BY status",(b,a)).fetchall()
                total=sum(n for status,n in rows if status in _VALID_SIGNAL)
                active=con.execute("SELECT COUNT(*) FROM signals WHERE symbol='XAUUSD' AND status IN ('OPEN','TP1') AND julianday(received)<=julianday(?)",(dt.datetime.fromtimestamp(stamp,dt.timezone.utc).isoformat(),)).fetchone()[0]
                out["signal"]={"count":active if query["open_now"] else total,"unclassified":sum(n for status,n in rows if status not in _VALID_SIGNAL),"open":active}
            if role=="owner" and query["scope"] in ("auto","both") and _exists(con,"scanner_paper"):
                count=con.execute("SELECT COUNT(*) FROM scanner_paper WHERE sym='XAUUSD' AND opened>=? AND opened<?",(start,end)).fetchone()[0]
                active=con.execute("SELECT COUNT(*) FROM scanner_paper WHERE sym='XAUUSD' AND status='OPEN' AND opened<=?",(stamp,)).fetchone()[0]
                out["auto"]={"count":active if query["open_now"] else count,"open":active}
    except (AttributeError,sqlite3.Error,TypeError,ValueError,OverflowError):
        # Preserve an independently read count; missing DB/table never means zero.
        pass
    if role=="owner":
        try:
            bridge=sc.live_bridge(stamp)
            pos=bridge.get("positions") if isinstance(bridge,dict) else None
            if isinstance(pos,list):
                out["broker"]={"demo":bridge.get("demo"),"gold_open":sum(isinstance(p,dict) and str(p.get("sym") or p.get("symbol") or "").upper().startswith("XAUUSD") for p in pos)}
        except (AttributeError,TypeError,ValueError):pass
    return out

def answer(sc,query,role="owner",now=None):
    d=activity(sc,query,role,now);bits=[]
    if d["scope"] in ("signal","both"):
        sig=d["signal"]
        if sig is None:bits.append("Gold Signal Bot trade count is unavailable")
        else:
            n=sig["count"];bits.append(f"Gold Signal Bot: {n} {'open paper calls' if d['open_now'] else 'published paper calls'}")
            if sig["unclassified"]:bits.append("some signal records are unclassified")
    if d["scope"] in ("auto","both"):
        auto=d["auto"]
        if role!="owner":bits.append("sign in to check the separate Auto paper book")
        elif auto is None:bits.append("Gold Auto paper trade count is unavailable")
        else:bits.append(f"Gold Auto: {auto['count']} {'open paper trades' if d['open_now'] else 'paper trades opened'}")
    if role=="owner":
        b=d["broker"]
        bits.append("MT5 broker entries are not verified" if not b else f"MT5 reports {b['gold_open']} open Gold positions; that does not confirm entries during this period")
    return d["window"][:1].upper()+d["window"][1:]+": "+"; ".join(bits)+". Paper calls and trades are not broker fills."
