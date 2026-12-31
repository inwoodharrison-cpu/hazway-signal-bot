"""
THE COUNCIL: how the crew decides a trade together.

Every agent casts the same kind of vote on a setup:
    {"agent", "dir": BUY / SELL / NEUTRAL, "conf": 0-100, "reason", "veto": bool, "until"}
The REGIME DETECTOR sets the context (trending / ranging / volatile / quiet) and every agent's weight adapts to it.
The HEAD TRADER weighs the votes (weights learned from each agent's real record) and decides:
    TAKE (risk 1% when the team strongly agrees, 0.5% when it's a closer call) · WAIT (re-check for up to 30 min) · SKIP.
After each trade closes, every vote is graded, so agents that are right more often earn more say.
"""
import numpy as np

TREND_FAMILIES = ("Donchian", "EMA pullback", "MACD trend", "Bollinger squeeze", "Asia breakout", "NY opening range", "Hazway SDP")
REVERSION_FAMILIES = ("RSI(2) reversion", "Prev-day high/low sweep")

# ── REGIME DETECTOR ──────────────────────────────────────────
def regime(c):
    """Efficiency ratio (how straight price travels) + where volatility sits in its recent range."""
    if len(c) < 300: return {"regime": "UNKNOWN", "why": "not enough candles", "er": None, "vol_pct": None}
    cl = np.array([x["close"] for x in c]); rng = np.array([x["high"] - x["low"] for x in c])
    n = 48                                                     # last 4 hours of 5-min candles
    er = abs(cl[-1] - cl[-n]) / (np.abs(np.diff(cl[-n:])).sum() or 1)
    atr = np.convolve(rng, np.ones(14) / 14, "valid"); now = atr[-1]
    vol_pct = float((atr[-2000:] < now).mean() * 100)
    if vol_pct >= 85: r = "VOLATILE"
    elif er >= 0.35: r = "TRENDING"
    elif vol_pct <= 15: r = "QUIET"
    else: r = "RANGING"
    d = "up" if cl[-1] > cl[-n] else "down"
    why = {"TRENDING": f"price moving cleanly {d} (efficiency {er:.2f})", "RANGING": f"choppy, back-and-forth (efficiency {er:.2f})",
           "VOLATILE": f"volatility in the top {100 - vol_pct:.0f}% of the last week", "QUIET": f"volatility in the bottom {vol_pct:.0f}%"}[r]
    return {"regime": r, "er": round(float(er), 2), "vol_pct": round(vol_pct), "dir": d, "why": why}

def regime_weight(agent, reg):
    r = (reg or {}).get("regime")
    table = {"TRENDING": {"structure": 1.3, "macro": 1.1, "liquidity": .8, "smc": .9},
             "RANGING": {"liquidity": 1.3, "smc": 1.2, "atlas": 1.2, "structure": .8},
             "VOLATILE": {"news": 1.3, "risk": 1.2, "macro": 1.1},
             "QUIET": {"liquidity": 1.1, "atlas": 1.1}}
    return table.get(r, {}).get(agent, 1.0)

# ── VOTES ────────────────────────────────────────────────────
def _v(agent, d, conf, reason, veto=False, until=""):
    return {"agent": agent, "dir": d, "conf": int(max(0, min(100, conf))), "reason": reason, "veto": veto, "until": until}

def collect(sig, ctx):
    """ctx: intel, news, row (Backtester row), vault_ok, copy_same, risk_block, score, parts, reg"""
    side = sig["side"]; opp = "SELL" if side == "BUY" else "BUY"; it = ctx.get("intel") or {}; votes = []
    import smc as SM, intel as IN
    # Risk Guard: the only hard veto besides news
    rb = ctx.get("risk_block")
    votes.append(_v("risk", "NEUTRAL" if not rb else opp, 0 if not rb else 100, rb or f"rules pass ({sig['risk_pips']:.0f}p stop)", veto=bool(rb)))
    # News Watch
    nw = ctx.get("news") or {}
    if nw.get("blackout"):
        votes.append(_v("news", "NEUTRAL", 100, f"stand aside: {nw.get('blackout_why')}", veto=True, until="after the release"))
    elif nw.get("bias") in ("BULLISH", "BEARISH"):
        votes.append(_v("news", "BUY" if nw["bias"] == "BULLISH" else "SELL", 55, nw.get("why", "")[:80]))
    else: votes.append(_v("news", "NEUTRAL", 0, "news flow neutral"))
    # Structure (H4/H1/M15/M5)
    st = it.get("structure") or {}
    if st.get("tfs"):
        t = st["tfs"]; ups = sum(v["trend"] == "UP" for v in t.values()); dns = sum(v["trend"] == "DOWN" for v in t.values())
        available=sum(v.get("trend") in ("UP","DOWN","RANGE") for v in t.values())
        d = ("BUY" if ups > dns else "SELL" if dns > ups else "NEUTRAL") if available>=2 else "NEUTRAL"
        votes.append(_v("structure", d, 40 + 15 * max(ups, dns) if d != "NEUTRAL" else 0, st.get("why", "")[:80]))
    # Liquidity
    lq = it.get("liquidity") or {}
    if lq.get("bias") in ("BULLISH", "BEARISH"):
        votes.append(_v("liquidity", "BUY" if lq["bias"] == "BULLISH" else "SELL", 70, lq.get("why", "")[:80], until="next hour"))
    else: votes.append(_v("liquidity", "NEUTRAL", 0, "no fresh sweep"))
    # SMC
    v, w = SM.smc_score(sig, it.get("smc"))
    votes.append(_v("smc", side if v > 0 else opp if v < 0 else "NEUTRAL", 65 if v else 0, w or "entry not in an OB / FVG"))
    # Level Mapper
    a, w = IN.atlas_score(sig, it.get("atlas"))
    votes.append(_v("atlas", side if a > 0 else opp if a < 0 else "NEUTRAL", 60 if a > 0 else 55 if a < 0 else 0, w or "no key level in play"))
    # Inverse Watch, ETF Flows, Fund Tracker
    mc = it.get("macro") or {}
    if mc.get("bias") in ("BULLISH", "BEARISH"):
        n = sum(1 for m in mc.get("markets", []) if m.get("inverse_now"))
        votes.append(_v("macro", "BUY" if mc["bias"] == "BULLISH" else "SELL", 50 + 10 * n, mc.get("why", "")[:80]))
    else: votes.append(_v("macro", "NEUTRAL", 0, "dollar & yields: no push"))
    ef = it.get("etf") or {}
    votes.append(_v("etf", "BUY" if ef.get("bias") == "BULLISH" else "SELL" if ef.get("bias") == "BEARISH" else "NEUTRAL",
                    50 if ef.get("bias") in ("BULLISH", "BEARISH") else 0, (ef.get("why") or "ETF flows mixed")[:80]))
    td = it.get("tide") or {}
    if td.get("crowd") == "CROWDED LONG": votes.append(_v("tide", "SELL", 45, "funds crowded long: upside may be limited"))
    elif td.get("crowd") == "CROWDED SHORT": votes.append(_v("tide", "BUY", 45, "funds crowded short: downside may be limited"))
    else: votes.append(_v("tide", "NEUTRAL", 0, "fund positioning balanced"))
    # Crowd (Myfxbook retail positioning): the crowd is usually wrong at the extremes
    cr = it.get("crowd") or {}
    if cr.get("crowd") in ("LONG", "SHORT"):
        fade = "SELL" if cr["crowd"] == "LONG" else "BUY"
        votes.append(_v("crowd", fade, 45, f"retail {cr['long_pct']:.0f}% long: crowd is one-sided, lean against it"))
    else: votes.append(_v("crowd", "NEUTRAL", 0, "retail positioning balanced" if cr else "no crowd data"))
    # Backtester + Validator: is this strategy actually working?
    row = ctx.get("row")
    if row:
        good = (row.get("last20_avg_R") or 0) > 0 and (row.get("total_R") or 0) > 0
        votes.append(_v("researcher", side if good else opp, 40 + 40 * (row.get("win_rate") or 0) if good else 40,
                        f"{row['total_R']:+.1f}R over 60 days, {row['trades']} trades" + ("" if good else ", fading lately")))
    votes.append(_v("vault", side if ctx.get("vault_ok") else "NEUTRAL", 60 if ctx.get("vault_ok") else 0,
                    "profitable over the last year" if ctx.get("vault_ok") else "not proven over the last year"))
    # Copy Scout
    cs = ctx.get("copy_same")
    votes.append(_v("copy", side if cs else "NEUTRAL", 70 if cs else 0, f"proven trader {cs} on the same side" if cs else "no proven trader on it"))
    # Scorer (the old checklist, now one voice)
    sc = ctx.get("score")
    if sc is not None:
        votes.append(_v("analyst", side if sc >= 6 else opp if sc <= 3 else "NEUTRAL", abs(sc - 5) * 15 if sc != 5 else 0, f"checklist {sc}/10"))
    # Regime Detector: does this kind of strategy suit today's market?
    reg = ctx.get("reg") or {}; fam = sig.get("setup", "")
    fit = None
    if reg.get("regime") == "TRENDING": fit = any(f in fam for f in TREND_FAMILIES)
    elif reg.get("regime") == "RANGING": fit = any(f in fam for f in REVERSION_FAMILIES) or "SDP" in fam
    if fit is None: votes.append(_v("regime", "NEUTRAL", 0, f"{reg.get('regime', '?').lower()} market: no strong fit either way"))
    else: votes.append(_v("regime", side if fit else opp, 60 if fit else 45, f"{reg['regime'].lower()} market: " + ("strategy suits it" if fit else "strategy doesn't suit it")))
    return votes

# ── HEAD TRADER ──────────────────────────────────────────────
TH = {"full": 80, "half": 75}   # stricter council: walk-forward over 26 weeks (+45R vs +38.5R, drawdown 8.7% vs 11%)

def decide(sig, votes, reg, accuracy, th=None):
    """Weighted support for the trade. accuracy: {agent: {"n", "right"}} plus {"agent@REGIME": ...} from training + live reviews."""
    th = th or TH
    side = sig["side"]; vetoes = [v for v in votes if v["veto"]]
    if vetoes:
        v = vetoes[0]
        verdict = "WAIT" if v["agent"] == "news" else "SKIP"
        return {"verdict": verdict, "support": 0, "risk_pct": 0, "for": [], "against": [], "headline": f"{v['agent']} veto: {v['reason']}"}
    pro = con = 0.0; fv, av = [], []
    for v in votes:
        if v["dir"] == "NEUTRAL" or not v["conf"]: continue
        ar = accuracy.get(f'{v["agent"]}@{(reg or {}).get("regime")}') or {}
        a = ar if ar.get("n", 0) >= 30 else accuracy.get(v["agent"]) or {}
        learned = (0.5 + a["right"] / a["n"]) if a.get("n", 0) >= 10 else 1.0       # 0.5x .. 1.5x once there are 10+ graded votes
        # the hand-made regime table only applies until the agent has a learned record for this regime
        w = v["conf"] / 100 * (1.0 if ar.get("n", 0) >= 30 else regime_weight(v["agent"], reg)) * learned
        if v["dir"] == side: pro += w; fv.append(v)
        else: con += w; av.append(v)
    support = round(pro / (pro + con) * 100) if pro + con else 50
    if support >= th["full"] and pro >= 2.0: verdict, risk = "TAKE", 1.0
    elif support >= th["half"]: verdict, risk = "TAKE", 0.5
    elif support >= 45: verdict, risk = "WAIT", 0
    else: verdict, risk = "SKIP", 0
    fv.sort(key=lambda v: -v["conf"]); av.sort(key=lambda v: -v["conf"])
    gv = (reg or {}).get("gvz")
    if gv == "SPIKE" and risk == 1.0:
        risk = 0.5   # gold volatility index spiking: half size
    head = f"{verdict} · {support}% support · {len(fv)} for, {len(av)} against" + (f" · {risk:g}% risk" if risk else "")
    return {"verdict": verdict, "support": support, "risk_pct": risk, "for": fv[:4], "against": av[:3], "headline": head}

# ── TRADE REVIEW ─────────────────────────────────────────────
def grade(votes, side, r):
    """Which agents were right about this trade? A vote with the trade is right if it won; against, if it lost."""
    out = {}
    for v in votes:
        if v["dir"] == "NEUTRAL" or v.get("veto"): continue
        out[v["agent"]] = (v["dir"] == side) == (r > 0)
    return out
