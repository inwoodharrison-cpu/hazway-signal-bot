"""Jarvis live Q&A: Hazway dossier, City state, repo index, chart technicals, optional LLM.

Read only. Answers stay short enough to speak. No keys are returned to the page.
"""
import json
import math
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote_plus

import httpx

from . import jarvis as J, gbp_display

_NEWS = {}
_NEWS_TTL = 180
_REPO = None
ROOT = Path(__file__).resolve().parent.parent


DOSSIER = """Hazway is an integrated trading desk with charting, Signal Bot, Auto paper trading, Strategy Lab, Training, replay, risk, City and Jarvis.
The XAUUSD Signal Bot uses one authoritative native OANDA source and confirmed candles. Strategy Direct publishes only paper calls when the selected current-session strategy's mandatory predicates and independent safety checks pass; the council and score are advisory, not a universal approval threshold.
Signal Bot arming, Auto Gold strategy rules, historical Lab results, and prospective research candidates are distinct. A watched or owner-reviewed research candidate is not an armed strategy or an executed trade. Detection is not publication or a fill. Never portray backtest returns or an evidence score as a win probability.
The Auto scanner has its own five gates: ranking, Gate 2 code checks (data, spread, calendar, entry geometry), risk/exposure, paper evidence and approval/execution safety. Read the actual current risk and rule fields; do not assume a static open limit, score, or account settings. Correlation heat counts matching records once, with a configurable protection (reference default 1.25%); report the active evidence, not an invented threshold.
The deployment is paper-only. Demo/MT5 bridge connectivity does not establish broker execution parity or readiness for real money. The reference bridge EA is v1.28; installed terminal version, native broker specs and multi-target fill parity require separate verification. Jarvis cannot place trades or enable real execution.
OANDA is authoritative for Gold; separate Kraken crypto, Yahoo ranking and separate venue flow are not substitutes for its Gold tape. Quote samples and quoted liquidity are not executed volume. Read freshness, exact timeframe, source and owner access before describing prices, account figures or charts. Never infer a live quote or another timeframe when the requested one is missing.
Hazway City and Core Command show operational roles and recorded evidence; a worker heartbeat does not prove an independent agent made a profitable decision. Paper/demo and broker account money are reported in GBP. Market quote prices keep their actual quoted denomination. The kill switch prevents new entries according to the current configured safety rules.
Jarvis can navigate the integrated views, show records and draw chart levels; if unavailable it says what is missing. The repository index describes components, not runtime health. No fake results or automatic research promotion.
"""


def analyze_bars(bars, price=None):
    rows = [b for b in (bars or []) if b and len(b) >= 5]
    if len(rows) < 20:
        return None
    closes = [float(b[4]) for b in rows]
    last = float(price if price is not None else closes[-1])
    ema20 = _ema(closes, 20)[-1]
    ema50 = _ema(closes, 50)[-1] if len(closes)>=50 else None
    highs, lows = _swings(rows, 3)
    window = rows[-40:]
    span = max(b[2] for b in window) - min(b[3] for b in window)
    tol = max(span * 0.04, abs(last) * 0.0008)
    support = sorted((p for p in _cluster([x for x in lows if x < last], tol)), reverse=True)[:3]
    resistance = sorted(p for p in _cluster([x for x in highs if x > last], tol))[:3]
    look = closes[max(0, len(closes) - 16)]
    move = ((last - look) / look) * 100 if look else 0
    if ema50 is None:
        bias = "bullish" if last>ema20 and move>=0 else "bearish" if last<ema20 and move<=0 else "ranging"
    elif last > ema20 and ema20 > ema50 and move >= 0:
        bias = "bullish"
    elif last < ema20 and ema20 < ema50 and move <= 0:
        bias = "bearish"
    elif last > ema20 and last > ema50:
        bias = "bullish"
    elif last < ema20 and last < ema50:
        bias = "bearish"
    else:
        bias = "ranging"
    mom = _rsi(closes, 14)
    momentum = "steady" if mom is None else "overbought" if mom >= 70 else "oversold" if mom <= 30 else "steady"
    return {
        "price": last, "ema20": ema20, "ema50": ema50, "bias": bias, "rsi": mom, "move": move,
        "support": support, "resistance": resistance, "momentum": momentum,
    }


def chart_say(analysis, name, tf_name):
    if not analysis:
        return "I don't have enough candles on that chart yet."
    s = analysis["support"][0] if analysis["support"] else None
    r = analysis["resistance"][0] if analysis["resistance"] else None
    price=analysis["price"]
    if analysis["ema50"] is None:
        side=("above" if price>analysis["ema20"] else "below" if price<analysis["ema20"] else "at")+" EMA20; EMA50 needs 50 completed bars"
    else:
        low,high=sorted((analysis["ema20"],analysis["ema50"]))
        side=("above both" if price>high else "below both" if price<low else "between")+" the 20 and 50 EMA"
    return (
        f"{name} on the {tf_name} is {analysis['bias']} on closed candles, {side}. "
        f"Nearest support is at {_px(s) if s is not None else 'not clear'}, resistance around {_px(r) if r is not None else 'not clear'}."
    )


def draw_say(analysis, mode, name):
    if mode == "clear":
        return "Cleared the levels."
    if not analysis:
        return "I don't have enough candles to draw levels yet."
    bits = []
    if mode in ("support", "both") and analysis["support"]:
        bits.append("support at " + " and ".join(_px(x) for x in analysis["support"][:2]))
    if mode in ("resistance", "both") and analysis["resistance"]:
        bits.append("resistance at " + " and ".join(_px(x) for x in analysis["resistance"][:2]))
    if not bits:
        return f"I couldn't find clean levels on {name} yet."
    return f"Drawn {', '.join(bits)} on {name}."


def level_marks(analysis, mode):
    if not analysis or mode == "clear":
        return []
    marks = []
    if mode in ("support", "both"):
        for i, px in enumerate(analysis["support"][:3]):
            marks.append({"price": px, "title": f"S{i+1}", "color": "#1fa88a" if i == 0 else "#2bb673"})
    if mode in ("resistance", "both"):
        for i, px in enumerate(analysis["resistance"][:3]):
            marks.append({"price": px, "title": f"R{i+1}", "color": "#e25b4a" if i == 0 else "#e0a100"})
    return marks


def build_context(sc, role, active_view=None, active_symbol=None, active_timeframe=None):
    private = role == "owner"
    view = sc.view(private, role=role) if sc else {}
    # The public/collab scanner view deliberately offers shapes and scores,
    # not raw prices. Never bypass that boundary for the assistant/provider.
    markets = (getattr(getattr(sc, "src", None), "markets", {}) or {}) if private else {}
    symbol = (active_symbol or "").upper() or None
    tf = int(active_timeframe or 60)
    stamp=time.time()
    quotes=[]
    # Only requested relevant symbols, not the entire owner's market book.
    requested={symbol} if symbol else set()
    if view.get("gold_mode"):requested.add("XAUUSD")
    for sym in sorted(x for x in requested if x):
        if not private:break
        if sym=="XAUUSD":
            try:
                raw=sc.S.shared_quote(include_spread=True)
                q_at=raw["timestamp"]
                if (raw.get("provider")=="oanda" and raw.get("status")=="STREAMING" and raw.get("streaming") is True and
                        _positive(raw.get("price")) and _finite(q_at) and -3<=stamp-q_at<=15):
                    bid,ask=raw.get("bid"),raw.get("ask")
                    pair=_positive(bid) and _positive(ask) and ask>=bid
                    quotes.append({"s":sym,"bid":bid if pair else None,"ask":ask if pair else None,"mid":raw["price"],
                                   "spread":round(ask-bid,5) if pair else None,"feed":"OANDA XAU_USD","at":q_at,"state":"current"})
            except (AttributeError,KeyError,TypeError,ValueError):pass
            continue
        m=markets.get(sym)
        q=getattr(m,"quote",None) or {}
        from .sources import quote_live
        bid,ask,at=q.get("bid"),q.get("ask"),q.get("ts")
        if (_positive(bid) and _positive(ask) and ask>=bid and _finite(at) and
                -3<=stamp-at<=15 and quote_live(q,stamp,rest_age=15)):
            quotes.append({"s":sym,"bid":bid,"ask":ask,"mid":(bid+ask)/2,"spread":round(ask-bid,8),
                           "feed":getattr(m,"source",None),"at":at,"state":"current"})
    chart = _chart_pack(markets, symbol, tf, now=stamp) if symbol else None
    lab = view.get("lab") or {}
    strategies = []
    for s in (lab.get("strategies") or [])[:16]:
        strategies.append({
            "name": s.get("name"), "group": s.get("group"), "status": s.get("status"),
            "about": s.get("about"), "held": s.get("held"),
            "train_avg": (s.get("train") or {}).get("avg"), "train_n": (s.get("train") or {}).get("n"),
            "paper_n": (s.get("paper") or {}).get("n"), "paper_avg": (s.get("paper") or {}).get("avg"),
        })
    mt5 = gbp_display.account_view(view) if private else None
    risk = dict(view.get("risk") or {})
    if not private:
        risk.pop("mt5", None)
    if risk.get("mt5") and view.get("mt5"):
        fx = gbp_display.from_view(view, view["mt5"].get("currency"))
        risk["mt5"] = {**risk["mt5"], "currency":"GBP", "gbp_estimated":fx.get("estimated"),
                       **{k:gbp_display.amount(risk["mt5"].get(k),fx) for k in ("equity","balance","today_pnl","open_pnl")}}
    return {
        "ready": bool(view.get("ready")),
        "auto_live": view.get("auto_live") is True,
        "gold_mode": view.get("gold_mode") is True,
        "signal_coverage": view.get("signal_coverage") or {},
        "candidate_registry": {**{k:(view.get("candidate_registry") or {}).get(k) for k in ("count","state","last_due_receipt","activation")},
                               "names":[x.get("name") for x in ((view.get("candidate_registry") or {}).get("candidates") or [])[:5]],
                               "forward":[{"name":x.get("name"),**{k:(x.get("forward") or {}).get(k) for k in ("state","target_pips","entered","resolved","tp1_hits","stressed_R","resolved_utc_days","research_screen")}} for x in ((view.get("candidate_registry") or {}).get("candidates") or [])[:5]]},
        "gold_auto":[{k:x.get(k) for k in ("name","wait","n","total")} for x in ((view.get("gold") or {}).get("core") or [])[:6]],
        "role": role,
        "view": active_view,
        "auto": "paused" if view.get("paused") else "on" if view.get("auto") else "off",
        "paused": view.get("paused"),
        "rules": view.get("rules") or {},
        "kill": view.get("kill"),
        "risk": risk,
        "session": view.get("session"),
        "news": view.get("news") or {},
        "count": view.get("count") or {},
        "feed": view.get("feed") or view.get("sources") or {},
        "mt5": None if not mt5 else {
            "live": mt5.get("live"), "demo": mt5.get("demo"), "currency": "GBP", "gbp_estimated": mt5["gbp_estimated"], "gbp_available": mt5["gbp_available"],
            "balance": mt5.get("balance"), "equity": mt5.get("equity"), "day_start": mt5.get("day_start"), "today_pnl": mt5.get("today_pnl"),
            "positions": [{k: p.get(k) for k in ("sym", "side", "profit", "lots", "bot")} for p in (mt5.get("positions") or [])[:8]],
            "closed": (mt5.get("closed") or [])[:8],
            "offered": mt5.get("offered"),
        },
        "paper_open": view.get("paper_open") or [],
        "paper_closed": (view.get("paper_closed") or [])[:8],
        "today_r": view.get("today_r"),
        "paper": view.get("paper") or {},
        "checks": view.get("checks") or {},
        "verdicts": (view.get("verdicts") or [])[:20],
        "ideas": view.get("ideas") or [],
        "recent": view.get("recent") or [],
        "strategies": strategies,
        "scorecard": (view.get("scorecard") or [])[:10],
        "quotes": quotes,
        "chart": chart,
        "city": city_state(sc, private=private),
        "repo": repo_index(),
        "dossier": DOSSIER + "\n" + repo_index().get("summary", ""),
    }


def answer_local(question, ctx, headlines=None):
    q = J.clean(question)
    ctx = ctx or {}
    headlines = headlines or []
    chart = ctx.get("chart") or {}
    analysis = chart.get("analysis")
    name = _nice(chart.get("sym") or ctx.get("view") or "the chart")
    tf_name = J._tf_name(chart.get("tf") or 60)

    repo_hit = _repo_answer(q, ctx)
    if repo_hit:
        return {"answer": repo_hit, "action": None}

    if _cityish(q):
        return {"answer": _city_say(ctx), "action": {"type": "city"}}

    if re.search(r"\b(?:bullish|bearish|trend|support|resistance|overbought|oversold|looking|key levels|rsi)\b", q):
        if analysis:
            extra = ""
            if re.search(r"\boverbought|oversold|rsi|momentum\b", q):
                extra = f" Momentum looks {analysis['momentum']}."
            freshness=" Last available completed candle is historical, not a current market reading." if chart.get("state")=="historical" else ""
            return {"answer": chart_say(analysis, name if chart.get("sym") else "This chart", tf_name) + extra + freshness, "action": {"type": "chart", "sym": chart.get("sym"), "tf": chart.get("tf")}}
        return {"answer": "Sign in to analyse private chart prices." if ctx.get("role") in ("public", "collab") else (chart.get("reason") or "Open a chart first, then ask if it is bullish or bearish."), "action": None}

    if re.search(r"\b(?:p and l|pnl|profit|loss|balance|equity|trades today|my trades)\b", q):
        return {"answer": _pnl(ctx), "action": {"type": "trades"}}

    if re.search(r"\b(?:why|no trade|haven.?t|watching|rejection|blocked|taken a trade)\b", q):
        return {"answer": _why_no_trade(ctx,q), "action": {"type": "nav", "go": "live"}}

    if re.search(r"\b(?:strateg(?:y|ies)|lab|running|pruned|best|worst)\b", q):
        return {"answer": _strategies(ctx,q), "action": {"type": "nav", "go": "lab"}}

    if re.search(r"\b(?:price|spread|bitcoin|gold|euro|at right now|quote)\b", q) or J.market(q):
        got = _price(q, ctx)
        if got:
            return got

    if re.search(r"\b(?:how does|how do|how it works|what is hazway|gate|size factor|close by|bridge|kraken|oanda|jarvis)\b", q):
        return {"answer": _how(q,ctx), "action": None}

    if re.search(r"\b(?:mt5|connected|auto|kill switch|risk|heat|drawdown|how much am i risking)\b", q):
        return {"answer": _status(ctx), "action": {"type": "nav", "go": "auto"}}

    if re.search(r"\b(?:news|calendar|headline)\b", q) and not _worldish(q):
        return {"answer": _calendar(ctx), "action": {"type": "news"}}

    if headlines:
        lead = headlines[0]
        more = f" Also: {headlines[1]}." if len(headlines) > 1 else ""
        return {"answer": f"{lead}.{more}", "action": None}

    return {"answer": "I couldn't retrieve a verified answer to that question. Try asking about a specific market, strategy, trade or period.", "action": None}


async def ask(sc, role, question, past=None, active_view=None, active_symbol=None, active_timeframe=None):
    question = str(question or "").strip()[:400]
    if not question:
        return {"answer": "I didn't catch the question.", "action": None}
    # Same deterministic Quant Trader readiness as HazView, no model call.
    from . import ask_knowledge, trade_questions
    activity=trade_questions.classify(question)
    if activity:
        import asyncio
        return {"answer":await asyncio.to_thread(trade_questions.answer,sc,activity,role),"action":None}
    if ask_knowledge.local_quant_readiness_question(question):
        return {"answer": ask_knowledge.local_quant_readiness_answer(sc), "action": None}
    # Signed-in desk questions reuse the exact HazView Asker, tools, model
    # routing and free quota. No second model/provider call when that fails.
    # Keep explicit chart drawing in the existing safe controller.
    shared=getattr(sc,"asker",None)
    shared_attempted=False
    if role=="owner" and shared and not J.draw_intent(J.clean(question)):
        shared_attempted=True
        try:
            sym=re.sub(r"[^A-Z0-9]","",str(active_symbol or _guess_symbol(question,active_symbol) or "").upper())[:12]
            tf=str(active_timeframe or "")[:12]
            display={"market":sym,"timeframe":tf,"replay":False} if sym and tf else None
            response=await shared.ask(question,past,chart=display,voice=True)
            if response.get("ok") is True and str(response.get("text") or "").strip():
                return {"answer":response["text"],"action":None}
        except Exception:
            pass
    ctx = build_context(sc, role, active_view, active_symbol or _guess_symbol(question, active_symbol), active_timeframe)
    # No fallback to the raw provider data for a public/collab request.
    # build_context already resolves the requested or inferred symbol.
    headlines = []
    qn = J.clean(question)
    if not _cityish(qn) and (_worldish(qn) or re.search(r"\b(?:news|happening|going on|moving)\b", qn)):
        headlines = await lookup_news(_news_query(question))
    local = answer_local(question, ctx, headlines)
    draw = J.draw_intent(J.clean(question))
    if draw:
        if role != "owner" and draw["mode"] != "clear":
            return {"answer": "Sign in to draw levels from private chart prices.", "action": None}
        chart=ctx.get("chart") or {}
        analysis=chart.get("analysis")
        if not analysis and draw["mode"]!="clear":
            return {"answer":chart.get("reason") or "I don't have enough exact completed chart candles to draw levels.","action":None}
        name = _nice(chart.get("sym") or "the chart")
        return {
            "answer": draw_say(analysis, draw["mode"], name),
            "action": {"type": "draw_levels", "mode": draw["mode"], "levels": level_marks(analysis, draw["mode"]), "sym": (ctx.get("chart") or {}).get("sym")},
        }
    # An unauthorized request for exact prices or account figures needs an
    # honest access message, not a model improvising unavailable values.
    if (role != "owner" and (local.get("answer") or "").startswith("Sign in")) or (local.get("answer") or "").startswith("No fresh verified"):
        return local
    if shared_attempted:
        return local
    llm = await _llm(question, ctx, past or [], headlines)
    if llm:
        return llm
    return local


async def lookup_news(query, timeout=3.0):
    q = re.sub(r"\s+", " ", str(query or "world news")).strip()[:80] or "world news"
    now = time.time()
    hit = _NEWS.get(q)
    if hit and now - hit[0] < _NEWS_TTL:
        return hit[1]
    url = "https://news.google.com/rss/search?q=" + quote_plus(q) + "&hl=en-GB&gl=GB&ceid=GB:en"
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            r = await client.get(url, headers={"User-Agent": "HazwayJarvis/1.0"})
            r.raise_for_status()
            titles = _rss_titles(r.text)
    except Exception:
        titles = hit[1] if hit else []
    _NEWS[q] = (now, titles)
    return titles


def llm_provider():
    if os.getenv("GROQ_API_KEY", "").strip():
        return "groq"
    if os.getenv("GEMINI_API_KEY", "").strip():
        return "gemini"
    if os.getenv("XAI_API_KEY", "").strip() or os.getenv("GROK_API_KEY", "").strip():
        return "xai"
    if os.getenv("OPENAI_API_KEY", "").strip():
        return "openai"
    return None


def _ema(closes, n):
    k = 2 / (n + 1)
    e = closes[0]
    out = []
    for i, c in enumerate(closes):
        e = c if i == 0 else c * k + e * (1 - k)
        out.append(e)
    return out


def _rsi(closes, n=14):
    if len(closes) <= n:
        return None
    gain = loss = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        if d >= 0:
            gain += d
        else:
            loss -= d
    gain /= n
    loss /= n
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        gain = (gain * (n - 1) + max(d, 0)) / n
        loss = (loss * (n - 1) + max(-d, 0)) / n
    if not loss:
        return 100.0
    return 100 - 100 / (1 + gain / loss)


def _swings(bars, left=3):
    highs, lows = [], []
    for i in range(left, len(bars) - left):
        h, l = bars[i][2], bars[i][3]
        window = bars[i - left:i + left + 1]
        if h == max(b[2] for b in window):
            highs.append(h)
        if l == min(b[3] for b in window):
            lows.append(l)
    return highs, lows


def _cluster(levels, tol):
    out = []
    for px in sorted(levels):
        hit = next((c for c in out if abs(c[0] - px) <= tol), None)
        if hit:
            hit[0] = (hit[0] * hit[1] + px) / (hit[1] + 1)
            hit[1] += 1
        else:
            out.append([px, 1])
    out.sort(key=lambda x: (-x[1], x[0]))
    return [x[0] for x in out]


def _finite(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)

def _positive(v):
    return _finite(v) and v>0

def _exact_bars(m,tf,now):
    # A 30-minute candle is valid only if both exact 15m constituents exist.
    if tf==30:
        from .sources import strict_30m
        return [row[:5] for row in strict_30m((getattr(m,"bars",None) or {}).get(15) or [],now)]
    step=tf*60
    rows=(getattr(m,"bars",None) or {}).get(tf) or []
    out={}; conflicts=set()
    for row in rows:
        try:
            t,o,h,l,c=row[:5]
            if not _finite(t) or int(t)!=t or t%step or t+step>now or not all(_positive(x) for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:continue
            normalized=(int(t),o,h,l,c)
            if int(t) in out and out[int(t)]!=normalized:conflicts.add(int(t))
            out[int(t)]=normalized
        except (TypeError,ValueError,IndexError):continue
    for t in conflicts:out.pop(t,None)
    return [out[t] for t in sorted(out)]


def _recent_contiguous(rows,tf,symbol):
    # Restrict indicator context to the most recent uninterrupted open-market
    # segment. Scheduled Gold closures are allowed, never invented candles.
    if not rows:return [],False
    step=tf*60
    gap=False;start=0
    from agent_market_data import scheduled_closed
    for i in range(len(rows)-1,0,-1):
        a,b=rows[i-1][0],rows[i][0]
        if b-a==step:continue
        if (symbol!="XAUUSD" or b-a>4*86400 or b-a<step or
            any(not scheduled_closed(t,"oanda") for t in range(a+step,b,60))):
            start=i;gap=True;break
    return rows[start:],gap

def _chart_pack(markets, symbol, tf, *, now=None):
    if not symbol:return None
    m=markets.get(symbol) or markets.get(str(symbol).upper())
    if not m:return None
    tf=int(tf or 60)
    if tf not in (1,5,15,30,60,240,1440):return None
    stamp=time.time() if now is None else now
    source=getattr(m,"source",None)
    pack={"sym":m.sym,"tf":tf,"price":None,"analysis":None,"bars":0,"source":source,
          "reason":f"No completed {tf}m candles available for {_nice(m.sym)}; I won't substitute another timeframe.","state":"unavailable"}
    if symbol=="XAUUSD" and source!="oanda":return {**pack,"reason":"No native OANDA Gold candles available for that timeframe."}
    exact=_exact_bars(m,tf,stamp);valid,gap=_recent_contiguous(exact,tf,symbol)
    if len(valid)<20:return {**pack,"bars":len(valid),"reason":f"Only {len(valid)} contiguous completed {tf}m candles are available for {_nice(m.sym)}; at least 20 are needed. I won't substitute another timeframe.","gap_before_window":gap}
    analysis=analyze_bars(valid)
    closed_at=valid[-1][0]+tf*60
    return {**pack,"analysis":analysis,"price":valid[-1][4],"bars":len(valid),
            "closed_at":closed_at,"state":"observed" if 0<=stamp-closed_at<=tf*60+60 else "historical",
            "reason":None,"gap_before_window":gap,
            "basis":"Exact completed native candles" if tf!=30 else "Two complete 15m constituents per 30m candle"}


def _px(n):
    n = float(n)
    return f"{n:.2f}" if abs(n) >= 100 else f"{n:.4f}".rstrip("0").rstrip(".")


def _nice(sym):
    return {"XAUUSD": "Gold", "BTCUSD": "Bitcoin", "ETHUSD": "Ethereum", "EURUSD": "Euro", "GBPUSD": "Cable"}.get(sym, sym or "the chart")


def _guess_symbol(question, active):
    return J.market(question) or (str(active).upper() if active else None)


def _pnl(ctx):
    if ctx.get("role") in ("public", "collab"):
        return "Sign in to see MT5 account balances and profit. Paper results remain visible on the scanner."
    mt5 = ctx.get("mt5")
    if mt5 and mt5.get("live"):
        m = gbp_display.account_view(ctx)
        pos = mt5.get("positions") or []
        opened = ", ".join(f"{p.get('sym')} {str(p.get('side') or '').lower()}" for p in pos[:3]) or "none"
        equity, pnl = m.get("equity"), m.get("today_pnl")
        if equity is None or pnl is None: return f"MT5 connected, but GBP balance or P&L conversion is unavailable. Open: {opened}."
        approx = "approximately " if m.get("gbp_estimated") else ""
        return f"MT5 {'demo' if mt5.get('demo') else 'real'} equity {approx}£{equity:.2f}, today {approx}{'+' if pnl >= 0 else '-'}£{abs(pnl):.2f}. Open: {opened}."
    opened = ctx.get("paper_open") or []
    r = ctx.get("today_r")
    paper = f" Paper today {r:+.2f} R." if isinstance(r, (int, float)) else ""
    return f"MT5 isn't connected. {len(opened)} paper trade{'s' if len(opened) != 1 else ''} open.{paper}"


def _why_no_trade(ctx,question=""):
    if re.search(r"\bauto\b",question) and ctx.get("gold_mode"):
        plans=ctx.get("gold_auto") or []
        why="; ".join(f"{p.get('name')}: {str(p.get('wait') or 'No current decision')[:130]}" for p in plans[:2])
        return "Gold Auto's reported wait conditions: "+why if why else "Gold Auto's current wait conditions are unavailable. Signal Bot is separate."
    coverage=ctx.get("signal_coverage") or {}
    if ctx.get("gold_mode") and coverage:
        state=coverage.get("state")
        if state=="unavailable":return "No fresh completed Gold Signal Bot arming receipt is available; that is not proof there was no setup. Gold Auto is separate."
        if state=="unarmed":return f"Gold Signal Bot recorded zero armed strategies for {coverage.get('session') or 'this session'}. This does not mean no market opportunity. Gold Auto is separate."
        if state=="armed":return f"Gold Signal Bot's latest {coverage.get('session') or 'session'} scan recorded {coverage.get('armed')} armed strategies and {coverage.get('detected')} detections. Detection is not publication; Gold Auto is separate."
    checks = ctx.get("checks") or {}
    why = checks.get("why") or []
    close = checks.get("close") or []
    watching = [v for v in (ctx.get("verdicts") or []) if v.get("pass")]
    if watching:
        names = ", ".join(f"{v['s']} {v['side']}" for v in watching[:3])
        return f"I'm watching {names}. Those cleared the gates."
    if close:
        c = close[0]
        return f"No trade yet. Closest was {c.get('s')} {c.get('side')}, stopped because {c.get('why')}."
    if why:
        g, reason, n = why[0][0], why[0][1], why[0][2]
        return f"No trade yet. Most stops were gate {g}: {reason} ({n})."
    blocked = [v for v in (ctx.get("verdicts") or []) if not v.get("pass")]
    if blocked:
        v = blocked[0]
        return f"No trade yet. {v.get('s')} is held because {v.get('why')}."
    return "Nothing has cleared every gate on this scan."


def _strategies(ctx,question=""):
    if re.search(r"\bauto\b",question) and ctx.get("gold_mode"):
        plans=ctx.get("gold_auto") or []
        return "Gold Auto has separate rules: "+", ".join(str(x.get("name") or "Unnamed rule") for x in plans)+". These are configured rule records, not proof of a current qualifying signal." if plans else "Current Gold Auto rule records are unavailable."
    registry=ctx.get("candidate_registry") or {}
    forward=registry.get("forward") or []
    if ctx.get("gold_mode") and forward and re.search(r"\b(?:forward|profitable|profitability|profitable strategies|research candidates|research strategies|best candidate)\b",question,re.I):
        recorded=[r for r in forward if r.get("state")=="recorded"]
        if not recorded:return "Forward candidate evidence is not recorded yet. Historical results are not current profitability proof."
        lines=[]
        for r in recorded:
            n=r.get("entered") or 0;known=r.get("resolved") or 0;hits=r.get("tp1_hits") or 0;stress=r.get("stressed_R")
            lines.append(f"{r.get('name')}: {known}/{n} resolved, {hits}/{n} reached {r.get('target_pips')}p TP1"+(f", {stress:+.2f}R stressed" if isinstance(stress,(int,float)) and not isinstance(stress,bool) else ", R unknown"))
        return "Current paper-forward models, not published trade results: "+"; ".join(lines)+". No automatic promotion or profitability guarantee."
    coverage=ctx.get("signal_coverage") or {}
    if ctx.get("gold_mode") and coverage and not re.search(r"\b(?:lab|best|worst|pruned)\b",question):
        names=coverage.get("strategies") or []
        registry=ctx.get("candidate_registry") or {};count=registry.get("count")
        detail=f" Armed: {', '.join(names[:5])}." if names else ""
        watch=f" Separately, {count} research candidates are listed; research watch is not execution." if isinstance(count,int) and not isinstance(count,bool) else ""
        if coverage.get("state")=="unavailable":return "Current Gold Signal Bot arming evidence unavailable."+watch+" Gold Auto is separate."
        return f"Gold Signal Bot: {coverage.get('armed')} armed in {coverage.get('session') or 'the latest session'}."+detail+watch+" Gold Auto has separate rules."
    rows = ctx.get("strategies") or []
    if not rows:
        return "The Strategy Lab has no live strategy list on this scan yet."
    live = [s for s in rows if s.get("status") not in ("pruned", "dropped", "failed")]
    names = ", ".join(s.get("name") or "strategy" for s in (live or rows)[:4])
    best = max(rows, key=lambda s: (s.get("train_avg") is not None, s.get("train_avg") or -99))
    return f"Lab entries marked running or on trial: {names}. Best recorded historical Lab average is {best.get('name')} at {best.get('train_avg')} R; this is not live arming or a profitability guarantee."


def _price(q, ctx):
    sym = J.market(q) or ((ctx.get("chart") or {}).get("sym"))
    quotes = {x["s"]: x for x in ctx.get("quotes") or []}
    row = quotes.get(sym) if sym else None
    if not row or row.get("mid") is None:
        if ctx.get("role") in ("public", "collab") and re.search(r"\b(?:price|spread|quote|at right now)\b", q):
            return {"answer": "Sign in to see private live market prices and spreads.", "action": None}
        if sym and ctx.get("role")=="owner":
            return {"answer":f"No fresh verified {_nice(sym)} quote is available. I won't quote a stale price.","action":None}
        return None
    if row.get("state")!="current":
        return {"answer":f"No fresh verified {_nice(sym)} quote is available. I won't quote a stale price.","action":None}
    spread = f", spread {_px(row['spread'])}" if row.get("spread") is not None else ""
    return {"answer": f"{_nice(sym)} is {_px(row['mid'])}{spread} on the {row.get('feed') or 'verified'} feed.", "action": {"type": "chart", "sym": sym}}


def _status(ctx):
    mt5 = ctx.get("mt5")
    link = "MT5 connected" if mt5 and mt5.get("live") else "MT5 not connected"
    if ctx.get("role") in ("public", "collab"):
        link = "Sign in to check MT5 connection status"
    risk = (ctx.get("rules") or {}).get("risk_pct")
    risk_s=f" Configured risk is {risk}% a trade." if _finite(risk) else " Current configured risk is unavailable."
    kill = ctx.get("kill") or {}
    kill_s = " Kill switch is on." if kill.get("on") is True else " Kill switch is off." if kill.get("on") is False else " Kill switch status unavailable."
    feed = ctx.get("feed") or {}
    mode = feed.get("mode") or feed.get("source")
    source_s=f" Reported feed: {mode}." if mode else " Feed source unavailable."
    return f"Auto is {ctx.get('auto') or 'unreported'}. {link}.{risk_s}{kill_s}{source_s} Real-money execution is not enabled in this paper deployment."


def _calendar(ctx):
    news = ctx.get("news") or {}
    nxt = news.get("next") or {}
    if nxt.get("title"):
        mins = nxt.get("in_min")
        when = f" in {int(mins)} minutes" if isinstance(mins, (int, float)) else ""
        return f"Next big event: {nxt['title']}{when}."
    if news.get("ok"):
        return "Nothing big is on the calendar right now."
    return "The news calendar is not confirmed."


def _how(q,ctx=None):
    ctx=ctx or {}
    rules=ctx.get("rules") or {}
    if "gate 2" in q or "gate two" in q:
        return "Auto's Gate 2 checks live price, spread, news, candles and a clean entry. Signal Bot's confirmed strategy and independent safety rules are separate."
    if "size" in q or "risk" in q:
        risk=rules.get("risk_pct")
        return ("Current Auto configured risk is "+str(risk)+" percent per trade. Size can be reduced." if _finite(risk) else "The current Auto position risk setting is unavailable.")+" Paper sizing is not verified broker sizing."
    if "heat" in q or "correlation" in q:
        return "Correlation checks protect against repeated exposure. Read the current risk report; don't infer a broker fill or available risk from a static threshold."
    if "close" in q or "five day" in q or "5 day" in q:
        return "Some Auto paper plans have time limits; use the recorded plan and verified terminal settings, not a universal exit assumption."
    if "bridge" in q or re.search(r"\bea\b",q):
        return "The reference Hazway Bridge EA is version 1.28. The installed version, broker contract settings and actual demo fill and exit parity still require verification."
    if "kill" in q:
        return "The kill switch prevents new entries according to the current risk controls. Check the displayed status; it does not prove all broker positions have closed."
    return "Hazway Auto ranks ideas and runs five gates before any permitted paper or demo action; Gold Signal Bot uses Strategy Direct's mandatory strategy and safety checks instead of a universal score veto. Research monitoring is separate. Real-money execution remains locked."


def city_state(sc, private=False):
    """Live City status, with owner-only prices and raw decision evidence."""
    out = {"route": "/city", "agents": {}, "desk_health": [], "events": [], "risk": None, "health": None, "decisions": [], "trades": []}
    if not sc:
        return out
    try:
        out["agents"] = sc.crew() or {}
    except Exception:
        pass
    try:
        out["desk_health"] = sc.desk_health() or []
    except Exception:
        pass
    try:
        import city_trade_events
        events = city_trade_events.snapshot()[:8]
        out["events"] = events if private else [
            {k: e.get(k) for k in ("kind", "at", "mode", "side", "symbol", "tf", "strategy")} for e in events
        ]
    except Exception:
        pass
    try:
        import mainframe
        S = getattr(sc, "S", None)
        if S is not None:
            desk = mainframe.desk(S, getattr(getattr(S, "agents", None), "NEWS", None) or {}, private)
            out["risk"] = desk.get("risk") if private else {k: (desk.get("risk") or {}).get(k) for k in ("state", "today_r", "week_r", "limit_r")}
            out["health"] = desk.get("health")
            decisions = (desk.get("decisions") or [])[:6]
            trades = (desk.get("trades") or [])[:6]
            out["decisions"] = decisions if private else [{k: d.get(k) for k in ("time", "strategy", "symbol", "side", "verdict")} for d in decisions]
            out["trades"] = trades if private else [{k: t.get(k) for k in ("side", "status", "opened", "closed")} for t in trades]
            out["agents_board"] = desk.get("agents")
    except Exception:
        pass
    return out


def repo_index():
    """Index the repo's key files, routes and recent commits for Jarvis."""
    global _REPO
    if _REPO is not None:
        return _REPO
    files = []
    skip = {".git", "__pycache__", "node_modules"}
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or any(part in skip for part in path.parts):
            continue
        if path.suffix.lower() not in {".py", ".js", ".html", ".md", ".mq5", ".pine"}:
            continue
        rel = str(path.relative_to(ROOT))
        blurb = ""
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")[:400]
            blurb = next((ln.strip(" #/\"'") for ln in text.splitlines() if ln.strip() and not ln.strip().startswith(("import ", "from ", "<"))), "")[:140]
        except Exception:
            blurb = ""
        files.append({"path": rel, "about": blurb})
    commits = []
    try:
        raw = subprocess.check_output(["git", "log", "-8", "--oneline"], cwd=ROOT, text=True, timeout=2)
        commits = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    except Exception:
        commits = []
    routes = ["/", "/scanner", "/city", "/city-v8", "/command", "/gold", "/training", "/api/city/desk", "/api/scanner/state", "/api/scanner/jarvis/ask"]
    summary = "Repo files: " + ", ".join(f["path"] for f in files[:80]) + ". Routes: " + ", ".join(routes) + ". Recent commits: " + "; ".join(commits[:5])
    _REPO = {"files": files, "routes": routes, "commits": commits, "summary": summary[:4000]}
    return _REPO


def _city_say(ctx):
    city = ctx.get("city") or {}
    health_rows = city.get("desk_health") or []
    agents = city.get("agents") or {}
    events = city.get("events") or []
    risk = city.get("risk") or {}
    running = [r.get("role") for r in health_rows if str(r.get("worker") or "").lower() in ("running", "ok", "live")]
    stale = [r.get("role") for r in health_rows if "stale" in str(r.get("heartbeat") or "").lower() or str(r.get("status") or "") == "failed"]
    mood = risk.get("state") or "calm"
    today = risk.get("today_r")
    bits = [f"Hazway City is {mood}"]
    if today is not None:
        bits[0] += f", {today:+}R today" if isinstance(today, (int, float)) else ""
    if running:
        bits.append("Running: " + ", ".join(running[:4]))
    elif agents:
        bits.append(f"{len(agents)} city agents are on the board")
    if stale:
        bits.append("Needs a look: " + ", ".join(stale[:3]))
    if events:
        e = events[0]
        bits.append(f"Latest event: {e.get('kind')} {e.get('strategy') or ''} {e.get('side') or ''}".strip())
    elif city.get("trades"):
        t = city["trades"][0]
        bits.append(f"Latest gold trade: {t.get('side')} {t.get('status')}")
    if len(bits) == 1:
        bits.append("Open /city for the 3D desk, or the Bots tab for City agent reports")
    return ". ".join(bits) + "."


def _repo_answer(q, ctx):
    index = (ctx or {}).get("repo") or repo_index()
    files = index.get("files") or []
    hit = None
    wants_file = bool(re.search(r"(?:py|js|html|mq5|pine|md)\b|\b(?:what does|which file|repo|github|codebase)\b", q))
    if wants_file:
        for row in files:
            name = J.clean(Path(row["path"]).name)
            path = J.clean(row["path"])
            if name in q or path in q:
                hit = row
                break
    if not hit and re.search(r"\b(?:repo|github|which file|what file|codebase)\b", q):
        return "This repo is hazway-signal-bot. Scanner lives in scanner/, City in city_v8 and /api/city/desk, the gold bridge in server.py, and MT5 in mt5/Hazway_Bridge_EA.mq5."
    if not hit:
        return None
    about = hit.get("about") or "part of the Hazway desk"
    return f"{hit['path']}: {about}."


def _cityish(q):
    q = J.clean(q)
    return bool(re.search(r"\b(?:hazway city|the city|city desk|city agents?|in the city|going on in the city)\b", q) or q in ("city", "hazway city"))


def _worldish(q):
    if _cityish(q):
        return False
    return bool(re.search(r"\b(?:london|world|happening|going on|headline|election|war|weather)\b", q))


def _news_query(question):
    q = J.clean(question)
    if "london" in q:
        return "London news"
    if "gold" in q:
        return "gold price news"
    if "bitcoin" in q:
        return "bitcoin news"
    return question[:80]


def _rss_titles(xml_text):
    titles = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return titles
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        title = re.sub(r"\s+-\s+[^-]{2,40}$", "", title)
        if title:
            titles.append(title)
        if len(titles) >= 3:
            break
    return titles


async def _llm(question, ctx, past, headlines):
    provider = llm_provider()
    if not provider:
        return None
    # Preserve the authoritative current arming and source facts before optional
    # detail; don't truncate serialized JSON mid-object or submit 120 quotes.
    slim={k:ctx.get(k) for k in ("auto","auto_live","gold_mode","signal_coverage","candidate_registry","gold_auto","session","rules","kill","risk","news","mt5","today_r","chart","feed","count","quotes")}
    slim["paper_open"]=(ctx.get("paper_open") or [])[:4]
    slim["strategies"]=(ctx.get("strategies") or [])[:5]
    checks=ctx.get("checks") or {}
    slim["checks"]={k:(checks.get(k) or [])[:4] for k in ("why","close")}
    city=ctx.get("city") or {}
    slim["city"]={k:city.get(k) for k in ("risk","health")}
    slim["repo"]=str((ctx.get("repo") or {}).get("summary") or "")[:900]
    for k in ("repo","city","strategies","paper_open","gold_auto","mt5","checks"):
        if len(json.dumps(slim,default=str))<=6000:break
        slim.pop(k,None)
    access = "\nThis is not an owner session. No private live prices, chart levels or MT5 account numbers were supplied. Never guess these; say sign-in is required.\n" if ctx.get("role") != "owner" else ""
    system = (
        "You are Jarvis, Hazway's British trading teammate. Speak 1 to 3 plain sentences. "
        "No markdown, no bullet lists. Use the dossier, live telemetry and headlines. Never invent a live figure. "
        "All monetary balances, risk and P&L in GBP; price quotes and R unchanged. If conversion unavailable say so; indicative FX is approximate, not booked GBP. Never tell the user to buy, sell, or turn on real money. "
        "If a screen would help, you may end with ACTION news, trades, lab, auto, city, chart SYMBOL, or draw support|resistance|both|clear.\n\n"
        + access + DOSSIER + "\nLIVE:\n" + json.dumps(slim, default=str)
        + ("\nHEADLINES:\n" + " | ".join(headlines) if headlines else "")
    )
    messages = [{"role": "system", "content": system}]
    for turn in (past or [])[-8:]:
        if isinstance(turn, dict) and turn.get("role") in ("user", "assistant") and turn.get("text"):
            messages.append({"role": turn["role"], "content": str(turn["text"])[:400]})
    messages.append({"role": "user", "content": question})
    try:
        text = await _llm_call(provider, messages)
    except Exception:
        return None
    if not text:
        return None
    action = None
    m = re.search(r"\bACTION\s+(news|trades|lab|auto|chart)\s*([A-Z0-9]{0,10})", text)
    if m:
        action = {"type": m.group(1), "go": m.group(1) if m.group(1) != "chart" else None, "sym": m.group(2) or None}
        text = text[:m.start()].strip()
    text = re.sub(r"\s+", " ", text).strip()
    return {"answer": text[:400], "action": action} if text else None


def _llm_model(provider):
    override = os.getenv("JARVIS_LLM_MODEL", "").strip()
    if override:
        return override
    return {
        "groq": "llama-3.3-70b-versatile",
        "gemini": "gemini-2.5-flash",
        "xai": "grok-3-mini",
        "openai": "gpt-4o-mini",
    }.get(provider, "llama-3.3-70b-versatile")


def _post_json(url, headers, body, timeout=8):
    import urllib.request
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


async def _llm_call(provider, messages):
    import asyncio
    model = _llm_model(provider)
    if provider == "gemini":
        key = os.getenv("GEMINI_API_KEY", "").strip()
        system = next((m["content"] for m in messages if m["role"] == "system"), "")
        contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]} for m in messages if m["role"] != "system"]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        data = await asyncio.to_thread(_post_json, url, {"content-type": "application/json"}, {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents, "generationConfig": {"temperature": 0.2, "maxOutputTokens": 220}})
        return "".join(p.get("text") or "" for p in (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []))
    if provider == "xai":
        key = (os.getenv("XAI_API_KEY") or os.getenv("GROK_API_KEY") or "").strip()
        url = "https://api.x.ai/v1/chat/completions"
    elif provider == "openai":
        key = os.getenv("OPENAI_API_KEY", "").strip()
        url = "https://api.openai.com/v1/chat/completions"
    else:
        key = os.getenv("GROQ_API_KEY", "").strip()
        url = "https://api.groq.com/openai/v1/chat/completions"
    data = await asyncio.to_thread(
        _post_json, url,
        {"Authorization": "Bearer " + key, "content-type": "application/json"},
        {"model": model, "messages": messages, "temperature": 0.2, "max_tokens": 220},
    )
    return data["choices"][0]["message"]["content"]
