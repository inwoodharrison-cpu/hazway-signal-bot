"""Internal durable separate-venue XAUUSDT research admission; no network or orders."""
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
import sqlite3

SOURCE = "Binance USD-M XAUUSDT aggregate trades + completed venue M1"
VERSION = 1
MINUTE = 60000
MAX_MINUTES = 10080
RETENTION = MAX_MINUTES * MINUTE
MAX_TRADES = 20000
MAX_ROWS = 2000
MAX_BYTES = 32000
MAX_LADDER_BYTES = 16 * 1024 * 1024


def integer(v):
    if type(v) is not int or v < 0:
        raise ValueError("invalid integer")
    return v


def decimal(v):
    if type(v) not in (str, int) or len(str(v)) > 32:
        raise ValueError("invalid decimal")
    x = Decimal(v)
    if not x.is_finite() or not 0 <= x <= Decimal("1000000000000") or not -12 <= x.as_tuple().exponent <= 12:
        raise ValueError("invalid decimal")
    return x


def fmt(x):
    return format(x.normalize(), "f") if x else "0"


def receipt(minute, trades, kline, *, first, last, observed_at, continuous, requested_at):
    """Only a trusted future server adapter can supply continuous source bounds."""
    minute, first, last, observed_at, requested_at = map(integer,(minute,first,last,observed_at,requested_at))
    end = minute + MINUTE
    if minute % MINUTE or continuous is not True or not first < minute < end <= last <= observed_at:
        raise ValueError("connection/source gap")
    if not end <= requested_at <= observed_at <= end + MINUTE:
        raise ValueError("forming or late reference")
    if len(kline) < 10 or kline[0] != minute or kline[6] != end-1:
        raise ValueError("wrong reference")
    volume, taker = decimal(kline[5]), decimal(kline[9])
    if not 0 < volume or taker > volume:
        raise ValueError("no volume or impossible delta")
    if not isinstance(trades,(list,tuple)) or len(trades)>MAX_TRADES:
        raise ValueError("trade limit")
    ids, levels = {}, {}
    for t in trades:
        if t.get("e")!="aggTrade" or t.get("s")!="XAUUSDT" or type(t.get("m")) is not bool:
            raise ValueError("invalid venue")
        ident, ts = integer(t["a"]), integer(t["T"])
        p,q = decimal(t["p"]),decimal(t["q"])
        if not minute<=ts<end or p<=0 or q<=0:
            raise ValueError("invalid trade")
        row=(ts,fmt(p),fmt(q),t["m"])
        if ident in ids:
            if ids[ident]!=row:
                raise ValueError("conflicting id")
            continue
        ids[ident]=row
        v=levels.setdefault(p,[Decimal(0),Decimal(0)])
        v[0 if t["m"] else 1]+=q
        if len(levels)>MAX_ROWS:
            raise ValueError("row limit")
    keys=sorted(ids)
    if not keys or keys[-1]-keys[0]+1!=len(keys):
        raise ValueError("missing aggregate ids")
    sell=sum((v[0] for v in levels.values()),Decimal(0))
    buy=sum((v[1] for v in levels.values()),Decimal(0))
    if sell+buy!=volume or buy!=taker or min(levels)!=decimal(kline[3]) or max(levels)!=decimal(kline[2]):
        raise ValueError("reference mismatch")
    ladder=json.dumps([[fmt(p),fmt(v[0]),fmt(v[1])] for p,v in sorted(levels.items())],separators=(",",":"))
    if len(ladder.encode())>MAX_BYTES:
        raise ValueError("storage limit")
    digest=hashlib.sha256(json.dumps([(k,*ids[k]) for k in keys],separators=(",",":")).encode()).hexdigest()
    return dict(minute=minute,source=SOURCE,version=VERSION,observed_at=observed_at,source_start=first,
                source_end=last,reference_requested_at=requested_at,total=fmt(volume),delta=fmt(buy-sell),
                ladder=ladder,aggregate_count=len(keys),first_id=keys[0],last_id=keys[-1],digest=digest)


def admit(db, minute, trades, kline, **bounds):
    """Return admitted/duplicate/conflict/invalid. No route or scheduler."""
    try:
        with localcontext() as ctx:
            ctx.prec=50
            r=receipt(minute,trades,kline,**bounds)
    except (ValueError,KeyError,TypeError,AttributeError,InvalidOperation,OverflowError):
        return "invalid"
    with sqlite3.connect(db,timeout=2) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS orderflow_minute_evidence (
            minute INTEGER PRIMARY KEY, source TEXT, version INTEGER,
            observed_at INTEGER,source_start INTEGER,source_end INTEGER,reference_requested_at INTEGER,
            total TEXT,delta TEXT,ladder TEXT,aggregate_count INTEGER,first_id INTEGER,last_id INTEGER,
            digest TEXT,status TEXT NOT NULL)""")
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM orderflow_minute_evidence WHERE minute<?",(r["observed_at"]-RETENTION,))
        prev=c.execute("SELECT status,digest,total,delta FROM orderflow_minute_evidence WHERE minute=?",(minute,)).fetchone()
        if prev:
            if prev[0]=="conflict": return "conflict"
            if prev[1:]==(r["digest"],r["total"],r["delta"]): return "duplicate"
            c.execute("UPDATE orderflow_minute_evidence SET status='conflict',ladder=NULL,total=NULL,delta=NULL WHERE minute=?",(minute,))
            return "conflict"
        keys=tuple(r)
        c.execute(f"INSERT INTO orderflow_minute_evidence ({','.join(keys)},status) VALUES ({','.join('?' for _ in keys)},'admitted')",tuple(r[k] for k in keys))
        c.execute("DELETE FROM orderflow_minute_evidence WHERE minute IN (SELECT minute FROM orderflow_minute_evidence ORDER BY minute DESC LIMIT -1 OFFSET ?)",(MAX_MINUTES,))
        c.execute("""DELETE FROM orderflow_minute_evidence WHERE minute IN (
            SELECT minute FROM (SELECT minute,sum(coalesce(length(ladder),0)) OVER (ORDER BY minute DESC) AS bytes
            FROM orderflow_minute_evidence) WHERE bytes>?)""",(MAX_LADDER_BYTES,))
    return "admitted"
