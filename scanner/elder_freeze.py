"""Bounded internal prospective Elder research ledger. No collection/orders.

A declaration is written using the local server clock BEFORE its 5m window;
a single terminal observation is frozen afterwards. The ledger is append-only
for ordinary application writes, not externally timestamped or tamper-proof.
"""
from contextlib import closing
from decimal import localcontext
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import time

from . import elder_transfer as X, orderflow_profile as P, orderflow_evidence as E
from .universe import Market

VERSION="elder-prospective-freeze-v1"
MAX_CASES=64                  # refuse new cases when full; never evict evidence
MAX_DECLARATION_BYTES=8192
MAX_OBSERVATION_BYTES=200*1024
DECISION_GRACE_MS=60_000      # research capture bound, NOT an entry threshold
QUOTE_AGE_MS=15_000
DECLARE_LEAD_MS=1000
FIVE=X.FIVE
SCOPE=("Internal prospective research snapshot; local clock and trusted in-process cache, "
       "not externally timestamped or source-authenticated. Immutable normal-app records, "
       "not tamper-proof against database administrators. Prior profile summary/digest retained, "
       "raw prior receipts may later expire; raw trade IDs digest cannot be recomputed. "
       "No historical snapshot reconstruction or cross-venue level/basis mapping; "
       "no signal, eligibility, risk rule, order or profitability proof.")


def _now_ms():
    return time.time_ns()//1_000_000


def _json(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)


def _hash(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def _integer(v):
    return type(v) is int and 0<=v<=P.MAX_SQLITE_INT


def _num(v):
    try: return type(v) in (int,float) and math.isfinite(v)
    except OverflowError: return False


def _connect(db):
    c=sqlite3.connect(Path(db).resolve().as_uri()+"?mode=rw",uri=True,timeout=2)
    try:
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA recursive_triggers=ON")
        c.execute("BEGIN IMMEDIATE")
        return c
    except Exception:
        c.close()
        raise


def _schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS elder_research_declarations(
                 case_id TEXT PRIMARY KEY, payload TEXT NOT NULL, digest TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS elder_research_observations(
                 case_id TEXT PRIMARY KEY REFERENCES elder_research_declarations(case_id),
                 payload TEXT NOT NULL,digest TEXT NOT NULL)""")
    for table in ("elder_research_declarations","elder_research_observations"):
        for action in ("UPDATE","DELETE"):
            c.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()}
                          BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable research record'); END""")
        # Explicitly forbid REPLACE/insert-on-conflict even on other connections
        # that do not enable recursive triggers.
        c.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_replace BEFORE INSERT ON {table}
                      WHEN EXISTS(SELECT 1 FROM {table} WHERE case_id=NEW.case_id)
                      BEGIN SELECT RAISE(ABORT,'immutable research record'); END""")


def _table(c,name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone() is not None


def _read(c,table,key):
    if not _table(c,table): return None
    r=c.execute(f"SELECT payload,digest FROM {table} WHERE case_id=?",(key,)).fetchone()
    if r is None: return None
    if not isinstance(r["payload"],str) or _hash(r["payload"])!=r["digest"]:
        raise ValueError("frozen_record_digest_mismatch")
    p=json.loads(r["payload"])
    if not isinstance(p,dict) or p.get("case_id")!=key or p.get("version")!=VERSION:
        raise ValueError("frozen_record_version_or_identity")
    return p


def _insert(c,table,key,p,limit):
    raw=_json(p)
    if len(raw.encode())>limit: raise ValueError("frozen_record_size_limit")
    c.execute(f"INSERT INTO {table}(case_id,payload,digest) VALUES(?,?,?)",(key,raw,_hash(raw)))


def _base(state,reason=None,**kw):
    return {"version":VERSION,"state":state,"scope":SCOPE,**({"reason":reason} if reason else {}),**kw}


def _identity(prior_start,prior_end,level,start):
    return {"version":VERSION,"prior_start_ms":prior_start,"prior_end_exclusive_ms":prior_end,
            "level":level,"start_ms":start,"end_exclusive_ms":start+FIVE}


def declare(db, prior_start, prior_end, level, start):
    """Persist actual pre-window declaration; no caller-supplied decision clock."""
    if not all(_integer(x) for x in (prior_start,prior_end,start)) or start%FIVE or not prior_start<prior_end<=start or start>P.MAX_SQLITE_INT-FIVE or level not in ("poc","vah","val"):
        return _base("unavailable","invalid_declaration")
    identity=_identity(prior_start,prior_end,level,start)
    key=_hash(_json(identity))
    try:
        with closing(_connect(db)) as c,c:
            old=_read(c,"elder_research_declarations",key)
            if old is not None: return _base("duplicate",case_id=key,declaration=old)
            now=_now_ms()
            if not now+DECLARE_LEAD_MS<=start<=now+FIVE or not P._window(prior_start,prior_end,now):
                return _base("unavailable","declaration_not_prospective_or_prior_incomplete")
            if _table(c,"elder_research_declarations") and c.execute("SELECT COUNT(*) FROM elder_research_declarations").fetchone()[0]>=MAX_CASES:
                return _base("unavailable","research_capacity_full")
            p=P._calculate(c,prior_start,prior_end,now)
            if p["status"]!="complete":
                return _base("unavailable","prior_profile_unavailable",prior=p)
            _schema(c)
            recorded=_now_ms()
            if not now<=recorded<=start-DECLARE_LEAD_MS:
                return _base("unavailable","declaration_clock_or_deadline")
            d={**identity,"case_id":key,"declared_at_ms":now,"recorded_at_ms":recorded,
               "source":E.SOURCE,"receipt_version":E.VERSION,"profile_version":P.VERSION,
               "profile_digest":p["evidence_digest"],"frozen_prior_profile":p,
               "basis_mapping":"unknown","scope":SCOPE}
            _insert(c,"elder_research_declarations",key,d,MAX_DECLARATION_BYTES)
            return _base("declared",case_id=key,declaration=d)
    except (sqlite3.Error,OSError,ValueError,TypeError,OverflowError):
        return _base("unavailable","declaration_storage_or_evidence_unavailable")


def _oanda(m,start,end,now):
    """Capture held scanner-native M5 MID candle and fresh OANDA side prices.

    fetched[5] is a covered boundary, not a receipt timestamp. received_at may
    be refreshed by heartbeat, not the exact price arrival. No tick volume used.
    """
    if not isinstance(m,Market) or (m.sym,m.source,m.code)!=("XAUUSD","oanda","XAU_USD"):
        return None,"oanda_native_market_unavailable"
    bars=m.bars.get(5); fetched=m.fetched.get(5); ref=m.quote
    if not isinstance(bars,list) or not 0<len(bars)<=5000 or not _integer(fetched) or fetched!=end//FIVE:
        return None,"oanda_closed_boundary_unavailable"
    candle=None
    for b in bars:
        if not isinstance(b,(tuple,list)) or len(b)<5 or not _num(b[0]):
            return None,"oanda_malformed_candle"
        if b[0]!=start/1000: continue
        vals=tuple(b[:5])
        if not all(_num(v) for v in vals) or not 0<vals[3]<=min(vals[1],vals[4])<=max(vals[1],vals[4])<=vals[2]:
            return None,"oanda_invalid_candle"
        if candle is not None and candle!=vals:
            return None,"oanda_conflicting_candle"
        candle=vals
    if candle is None: return None,"oanda_exact_candle_unavailable"
    if not isinstance(ref,dict): return None,"oanda_quote_unavailable"
    q=dict(ref)
    if q.get("streaming") is not True or q.get("tradeable") is not True:
        return None,"oanda_quote_not_streaming_tradeable"
    ts,rec,bid,ask=(q.get(k) for k in ("ts","received_at","bid","ask"))
    if not all(_num(v) for v in (ts,rec,bid,ask)) or not 0<bid<=ask:
        return None,"oanda_quote_invalid"
    ts_ms=ts*1000; rec_ms=rec*1000
    if not (end<=ts_ms<=rec_ms<=now and now-ts_ms<=QUOTE_AGE_MS and now-rec_ms<=QUOTE_AGE_MS):
        return None,"oanda_quote_not_contemporaneous"
    if m.quote is not ref or m.bars.get(5) is not bars or m.fetched.get(5)!=fetched:
        return None,"oanda_cache_changed_during_capture"
    return {"source":"OANDA XAU_USD scanner native cache","sym":"XAUUSD","captured_at_ms":now,
            "candle":{"price_basis":"mid","time_s":candle[0],"open":candle[1],"high":candle[2],
                      "low":candle[3],"close":candle[4],"tf_minutes":5,"covered_boundary":fetched,
                      "receipt_time":"unknown; current held complete candle, not historical as-of reconstruction"},
            "quote":{"price_basis":"bid_ask","bid":bid,"ask":ask,"provider_timestamp_s":ts,
                     "stream_liveness_timestamp_s":rec,"streaming":True,"tradeable":True,
                     "receipt_time":"unknown; stream liveness may be heartbeat refreshed"},
            "price_unit":"USD spot quote, not Binance USDT","basis_mapping":"unknown"},None


def _terminal(c,key,d,now,reason=None,venue=None,spot=None,receipts=None):
    observation=_base("unavailable" if reason else "frozen",reason,case_id=key,
                      decision_at_ms=now,recorded_at_ms=_now_ms(),
                      declaration_digest=_hash(_json(d)),basis_mapping="unknown")
    if observation["recorded_at_ms"]<now:
        return _base("pending","local_clock_regressed",case_id=key)
    if not reason:
        if observation["recorded_at_ms"]>d["end_exclusive_ms"]+DECISION_GRACE_MS:
            return _terminal(c,key,d,observation["recorded_at_ms"],"decision_window_elapsed")
        observation.update(venue_evidence=venue,venue_receipts=receipts,oanda=spot)
        if len(_json(observation).encode())>MAX_OBSERVATION_BYTES:
            return _terminal(c,key,d,now,"frozen_record_size_limit")
    _insert(c,"elder_research_observations",key,observation,MAX_OBSERVATION_BYTES)
    return observation


def freeze(db,key,market=None):
    """One terminal immutable observation. Pending attempts aren't settled.

    A missing input may retry inside the actual close+60s capture window.
    Afterwards record unavailable, not a reconstructed historical snapshot.
    """
    if not isinstance(key,str) or not P.SHA256.fullmatch(key):
        return _base("unavailable","invalid_case_id")
    try:
        with closing(_connect(db)) as c,c:
            d=_read(c,"elder_research_declarations",key)
            if d is None: return _base("unavailable","no_prospective_declaration")
            old=_read(c,"elder_research_observations",key)
            if old is not None:
                if old.get("declaration_digest")!=_hash(_json(d)): raise ValueError("unlinked_observation")
                return _base("duplicate",case_id=key,observation=old)
            now=_now_ms(); start,end=(d[k] for k in ("start_ms","end_exclusive_ms"))
            if now<d["recorded_at_ms"]: return _base("pending","local_clock_regressed",case_id=key)
            if now<end: return _base("pending","window_not_completed",case_id=key)
            if now>end+DECISION_GRACE_MS:
                return _terminal(c,key,d,now,"decision_window_elapsed")
            spot,reason=_oanda(market,start,end,now)
            if reason: return _base("pending",reason,case_id=key)
            venue=X._observe(c,start,end,now,d)
            if venue.get("status") not in ("matched","not_observed") or venue.get("metrics_status")!="complete":
                return _base("pending",venue.get("reason","venue_evidence_unavailable"),case_id=key)
            # Preserve the exact five receipts in the same read/write transaction.
            with localcontext() as ctx:
                ctx.prec=50
                receipts=[dict(row) for row,*_ in P._verified_minutes(c,start,end,now)]
            return _terminal(c,key,d,now,venue=venue,spot=spot,receipts=receipts)
    except (sqlite3.Error,OSError,ValueError,TypeError,OverflowError,KeyError):
        return _base("unavailable","freeze_storage_or_evidence_unavailable")


def get(db,key):
    """Read frozen copies only, not current source revalidation or historical reconstruction."""
    if not isinstance(key,str) or not P.SHA256.fullmatch(key):
        return _base("unavailable","invalid_case_id")
    try:
        with closing(P._read_db(db)) as c:
            d=_read(c,"elder_research_declarations",key)
            if d is None: return _base("unavailable","no_prospective_declaration")
            o=_read(c,"elder_research_observations",key)
            if o is not None and o.get("declaration_digest")!=_hash(_json(d)):
                raise ValueError("unlinked_observation")
            return _base("stored",case_id=key,declaration=d,observation=o,
                         evidence_status="frozen_at_record_time_not_currently_revalidated")
    except (sqlite3.Error,OSError,ValueError,TypeError):
        return _base("unavailable","frozen_record_unavailable")
