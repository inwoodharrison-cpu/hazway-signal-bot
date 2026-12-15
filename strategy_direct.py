"""Paper-only Strategy Direct authorization and audit. No broker execution."""
import os
import json
import time
from strong_policy import confirmed_at, closed_minutes, complete_fives

VERSION = "strategy-direct-v1"
TOKEN = object()  # process-local capability, never accepted from JSON

def enabled(mode):
    return mode == "paper" and os.getenv("HAZWAY_STRATEGY_DIRECT", "1") == "1"

def authorized(mode, token):
    return enabled(mode) and token is TOKEN

def requirements(fn, params):
    # Descriptions of the predicates already implemented by the strategy,
    # not a second generic checklist or a confidence score.
    rules = {
        "ema_pullback": ["Fast/slow EMA trend and close on trend side of slow EMA", "Fast EMA crossed back in trend direction after pullback", "Four-bar extreme touched fast EMA"],
        "donchian": ["Close beyond prior Donchian range", "Close on directional side of EMA200"],
        "asia_breakout": ["Asia range has at least 40 bars", "First close outside Asia range in programmed trading window"],
        "rsi2": ["RSI(2) reaches configured directional extreme", "Close on directional side of EMA200"],
        "bb_squeeze": ["Prior bandwidth within 110% of 100-bar minimum", "Close outside directional Bollinger band"],
        "pdh_sweep": ["Prior-day extreme swept", "Close back inside prior-day extreme"],
        "macd_trend": ["MACD crosses signal line in trend direction", "MACD on pullback side of zero", "Close on directional side of EMA200"],
        "sd_zone": ["Higher-timeframe tight base and displacement establish known zone", "First return to unbroken zone", "Touch and close outside zone in rejection direction"],
        "swing_sweep": ["Previously confirmed swing within lookback", "Swing extreme swept", "Close back inside swing"],
        "key_zone": ["At least two key levels cluster within programmed tolerance", "Open outside, wick into, close outside same side", "Zone not used in prior six hours"],
        "sdp_sweep": ["Confirmed trendline pivot and sweep within lookback", "Close crosses opposite confirmed structure", "Programmed SDP London-clock session"],
        "ny_orb": ["08:20 ET candle sets non-doji direction", "Existing detector requires a subsequent bar"],
    }
    if fn in ("london_breakout", "london_orb"):
        out = ["Complete frozen programmed UK range", "First confirmed breakout in configured window without missing intervening bars"]
        if params.get("mode") == "retest":
            out += ["Later retest within programmed time limit without close back inside range", "Retest touches edge within tolerance and closes directionally"]
        return out
    out = rules.get(fn)
    if fn == "swing_sweep" and params.get("zone_tf"):
        out = out + ["Sweep inside previously known directional supply/demand zone"]
    return out

def verify(candidate, lineup, armed, entry_modes, dropped, minutes, now, strategy_signals, session_of):
    name = candidate["strat"]
    tf = str(candidate["tf"])
    result = {"version":VERSION,"strategy":name,"tf":tf,"required":[],"satisfied":[],
              "optional":[], "verified":False,"reason":None}
    if name not in lineup or name in dropped or entry_modes.get(name,"market") != "market":
        result["reason"]="strategy not armed for market entry"; return result
    fn, params, variant_tf = lineup[name]
    result["parameters"]=dict(params)
    result["required"]=requirements(fn.__name__,params) or []
    if not result["required"] or tf != str(variant_tf) or name not in armed.get(session_of(candidate["time"]),[]):
        result["reason"]="unrecognized variant or strategy session mismatch"; return result
    t=confirmed_at(candidate)
    if t>now:
        result["reason"]="confirmation candle not closed"; return result
    # Re-run the exact shared live/backtest rule with future candles removed.
    # A backdated or repainting detection cannot obtain authorization.
    prefix=closed_minutes(minutes,t)
    if not prefix or prefix[-1]["time"]+60 != t:
        result["reason"]="confirmation history missing"; return result
    fields=("time","side","entry","sl","tp1","tp2","risk_pips")
    matches=strategy_signals(name,complete_fives(prefix),"market",prefix)
    if not any(all(row.get(k)==candidate.get(k) for k in fields) for row in matches):
        result["reason"]="mandatory strategy rule not reproduced at confirmation close"; return result
    result["verified"]=True
    result["satisfied"]=list(result["required"])
    return result

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS strategy_direct_cases(
        case_id TEXT PRIMARY KEY, confirmed_at INTEGER NOT NULL,
        evidence TEXT NOT NULL, signal_id INTEGER)""")

def case_key(sig):
    return json.dumps([sig.get("strat"),confirmed_at(sig),sig["side"]],separators=(",",":"))

def record(S, sig, state, reason=None, signal_id=None, **extra):
    key=case_key(sig)
    try:
        with S.db() as con:
            schema(con)
            row=con.execute("SELECT evidence,signal_id FROM strategy_direct_cases WHERE case_id=?",(key,)).fetchone()
            data=json.loads(row[0]) if row else {}
            data.update({"version":VERSION,"signal":{k:sig.get(k) for k in ("strat","tf","side","time","entry","sl","tp1","tp2","risk_pips")},"updated_at":time.time()})
            if sig.get("strategy_direct") is not None: data["mandatory"]=sig["strategy_direct"]
            if state is not None and not (row and row[1] is not None and state!="published"): data.update(state=state,reason=reason)
            data.update(extra)
            con.execute("INSERT OR REPLACE INTO strategy_direct_cases VALUES(?,?,?,?)",
                        (key,confirmed_at(sig),json.dumps(data,default=str),signal_id if signal_id is not None else row[1] if row else None))
    except Exception as e:
        print("STRATEGY_DIRECT_AUDIT_ERROR",type(e).__name__,flush=True)
    print("STRATEGY_DIRECT",json.dumps({"case":key,"state":state,"reason":reason,"signal_id":signal_id}),flush=True)

def recent(S, limit=50):
    with S.db() as con:
        schema(con)
        rows=con.execute("""SELECT d.evidence,d.signal_id,s.status,s.tg_msg_id,s.tg_private_id
            FROM strategy_direct_cases d LEFT JOIN signals s ON s.id=d.signal_id
            ORDER BY d.confirmed_at DESC LIMIT ?""",(limit,)).fetchall()
    return [{**json.loads(r[0]),"signal_id":r[1],"trade_outcome":r[2],
             "telegram_group_id":r[3],"telegram_private_id":r[4]} for r in rows]
