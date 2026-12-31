"""Runs the scan every 60 seconds and serves the scanner page, approvals and the MT5 connector."""
import asyncio
import datetime as dt
import gzip
import hashlib
import hmac
import html
import json
import math
import os
import re
import secrets
import threading
import time
from functools import lru_cache
from zoneinfo import ZoneInfo

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

from . import goldrules, sdp_entry_research, gold_score_research, live_zone_watch, liquidity_entry
from . import alerts, gold_guard as G
from . import ask, voice_probe, model_probe
from . import jarvis
from . import jarvis_brain
from . import book as B
from . import collab
from . import desk
from . import execution
from . import sizing
from . import gbp_display
from . import chart
from . import live as LV
from . import drivers
from . import shares
from . import engine as E
from . import history
from . import labrun
from . import replay
from . import universe as U
from . import xaumap
from .sources import Sources, quote_live

LONDON, NEW_YORK = ZoneInfo("Europe/London"), ZoneInfo("America/New_York")
EVERY = 60
MARK_EVERY = 5
LIVE_AGE = 300
NEWS_BEFORE, NEWS_AFTER, CALENDAR_MAX_AGE = 30 * 60, 15 * 60, 2 * 3600
BOTS = {"gold": "Hazway Gold", "sar": "Stop & Reverse"}          # the two that read a command file
# What brokers call each market. The connector tries these in order, with any suffix such as XAUUSD.r, XAUUSD+ or NAS100ft.
# Vantage MT5 names are included: DJ30, SP500, GER40, UK100, USOUSD, UKOUSD, BTCUSD, XAUUSD.
ALIASES = {"XAUUSD": "GOLD,XAU", "XAGUSD": "SILVER,XAG", "XPTUSD": "PLATINUM,XPT", "XPDUSD": "PALLADIUM,XPD",
           "NAS100": "USTEC,US100,NDX100,ND100,NAS100ft", "SPX500": "SP500,US500,SPX,SPX500ft", "US30": "DJ30,WS30,DJI30,DJ30ft", "US2000": "RUSSELL2000,US2000ft",
           "GER40": "DE40,DAX40,GER30,DE30,DAX,GER40ft", "UK100": "FTSE100,FTSE,UK100ft", "FRA40": "FR40,CAC40,FRA40ft", "EU50": "STOXX50,EUSTX50,EU50ft", "ESP35": "ES35,SPA35",
           "JPN225": "Nikkei225,JP225,JPN225ft,NI225", "AUS200": "SPI200,AU200,AUS200ft", "HK50": "HSI,HSI50,HK50ft", "CHINA50": "China50,CN50",
           "USOIL": "USOUSD,CL-OIL,XTIUSD,WTI,USOIL,USOUSDft", "UKOIL": "UKOUSD,XBRUSD,BRENT,UKOIL,UKOUSDft",
           "NATGAS": "NG-C,XNGUSD,NGAS", "COPPER": "COPPER-C,XCUUSD",
           "BTCUSD": "BITCOIN,XBTUSD,BTCUSDT", "ETHUSD": "ETHEREUM,ETHUSDT", "SOLUSD": "SOLANA", "XRPUSD": "RIPPLE", "ADAUSD": "CARDANO",
           "DOGEUSD": "DOGE,XDGUSD,DOGEUSDT", "LTCUSD": "LITECOIN", "LINKUSD": "CHAINLINK", "BCHUSD": "BITCOINCASH,BCH", "XLMUSD": "STELLAR",
           "DOTUSD": "POLKADOT", "AVAXUSD": "AVALANCHE", "UNIUSD": "UNISWAP", "ATOMUSD": "COSMOS"}


def session(now):
    """London 08:00 to New York 17:00, Monday to Friday, each in its own local time so clock changes are right."""
    l, n = dt.datetime.fromtimestamp(now, LONDON), dt.datetime.fromtimestamp(now, NEW_YORK)
    ldn, ny = l.weekday() < 5 and 8 <= l.hour < 17, n.weekday() < 5 and 8 <= n.hour < 17
    return {"open": ldn or ny, "label": "LONDON + NEW YORK" if ldn and ny else "LONDON" if ldn else "NEW YORK" if ny else "OUT OF HOURS"}


def gold_session(now):
    """Display the same UK strategy-session name as Gold Signal Bot.
    Broker market-open state remains separately authoritative. Non-gold
    exchange session eligibility and all strategy execution rules are unchanged.
    """
    from agents import market_status
    from strategies import session_of
    on = market_status(dt.datetime.fromtimestamp(now, dt.timezone.utc))[0]
    return {"open": on, "label": ("GOLD OPEN · " + session_of(now)) if on else "GOLD CLOSED"}


def session_allows(m, now):
    """OANDA FX, metals, indices, energy, bonds and gold keep London/New York hours. Kraken crypto trades all week."""
    return bool(m is not None and (getattr(m, "always_open", False) or session(now)["open"]))


def _ts(v):
    try:
        t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)).timestamp()
    except (TypeError, ValueError): return None


PAGE_FILES = {"candidatewatch.js":"application/javascript","phonepush.js":"application/javascript","call.css":"text/css","terminal.css":"text/css","appearance.js":"application/javascript","telemetry.js":"application/javascript","plexmono.woff2":"font/woff2","plexregular.woff2":"font/woff2","plexmedium.woff2":"font/woff2","plexsemibold.woff2":"font/woff2","workspace.js": "application/javascript","gbp.js": "text/javascript", "overview.js": "text/javascript", "brain.js": "text/javascript", "board.js": "text/javascript", "jarvis.js": "text/javascript", "live.js": "text/javascript", "geist.woff2": "font/woff2"}


@lru_cache(maxsize=32)
def page_file(here, name):
    """One of the page's own files: its bytes, a short fingerprint for the address, and a zipped copy for browsers that take it."""
    data = (here / "static" / name).read_bytes()
    return data, hashlib.sha256(data).hexdigest()[:12], None if name.endswith("woff2") else gzip.compress(data, 9, mtime=0)


class NewsGuard:
    """High-impact releases by currency. Past events are remembered because the news desk only lists what is still ahead."""
    def __init__(self): self.events = {}

    def update(self, news, now):
        for e in (news.get("city_calendar") or []) + (news.get("risk_calendar") or []):
            t = _ts(e.get("time"))
            if e.get("impact") == "High" and t: self.events[(e.get("title"), e.get("country"), t)] = t
        self.events = {k: t for k, t in self.events.items() if t > now - 3600}
        at = _ts(news.get("calendar_at"))
        self.ok = bool(news.get("calendar_valid") and at and now - at < CALENDAR_MAX_AGE)
        self.usd_only = "Forex Factory" not in str(news.get("calendar_source") or "Forex Factory")      # the backup calendar only covers US news

    ok = usd_only = False

    def block(self, currencies, now):
        if not self.ok: return "news calendar not verified"
        if self.usd_only and set(currencies) - {"USD"}: return "backup calendar covers US news only"
        for (title, ccy, t) in self.events:
            if ccy in currencies and -NEWS_AFTER <= t - now <= NEWS_BEFORE: return f"{ccy} news: {str(title)[:40]}"
        return None

    def next(self, now):
        got = sorted((t, c, n) for (n, c, t) in self.events if t > now)
        return {"in_min": int((got[0][0] - now) / 60), "ccy": got[0][1], "title": got[0][2]} if got else None


def gold_state(s):
    """The last scan with every market but gold taken out, so each panel is worked out from gold alone."""
    only = lambda d: {k: v for k, v in (d or {}).items() if k == G.SYM}
    R, ms = s["rank"], only(s["markets"])
    if not ms: return s
    group = ms[G.SYM].group
    return {**s, "markets": ms, "score": only(s["score"]), "paths": only(s["paths"]),
            "groups": {group: [G.SYM]} if G.SYM in s["score"] else {}, "avg": {group: s["paths"].get(G.SYM) or []},
            "rank": {"order": [x for x in R["order"] if x == G.SYM], "longs": [x for x in R["longs"] if x == G.SYM], "shorts": [x for x in R["shorts"] if x == G.SYM], "dropped": only(R["dropped"])},
            "cards": [c for c in s["cards"] if c["sym"] == G.SYM], "rest": [c for c in s["rest"] if c["sym"] == G.SYM], "missing": [x for x in s["missing"] if x == G.SYM]}


def gold_lists(base):
    """Trade lists for Gold mode. Open trades in other markets are still looked after; the page says how many."""
    mine = lambda row: str(row.get("s") or row.get("sym") or "").upper().startswith(G.SYM)
    if "paper_open" in base and "other_open" not in base: base["other_open"] = sum(not mine(t) for t in base["paper_open"])
    for k in ("paper_open", "paper_closed", "ideas", "recent", "alerts", "anomalies_trades"):
        if isinstance(base.get(k), list): base[k] = [r for r in base[k] if mine(r)]
    if isinstance(base.get("activity"), list): base["activity"] = [r for r in base["activity"] if G.SYM in str(r.get("text"))]


class Scanner:
    def __init__(self, S):
        import intermarket
        self.S, self.src, self.news = S, Sources(intermarket.oanda_cfg), NewsGuard()
        self.state, self.rets, self.bridge, self.cmds = None, {}, None, []
        self.last_error, self.bad_keys, self.ctx = None, [], None
        B.init(S.db); G.init(S.db); gold_score_research.init(S.db); desk.init(S.db); collab.init(S.db)
        B.reset_paper_once(S.db)
        B.trail_open_gold_once(S.db)
        B.trail_open_gold_partials_once(S.db)
        self.seen_verdicts = {}
        self.whales = {"available": False, "moves": [], "why": "On-chain feed has not been read yet."}
        self.whale_at = 0
        self.mids = {}
        with S.db() as con:
            r = con.execute("SELECT v FROM settings WHERE k='scanner_paused'").fetchone()
            a = con.execute("SELECT v FROM settings WHERE k='scanner_auto'").fetchone()
        self.paused, self.auto = bool(r and r[0] == "1"), bool(a and a[0] == "1")  # Auto requires explicit owner activation
        self.lab, self.lab_task = labrun.Lab(S.db), None
        with S.db() as con: g = con.execute("SELECT v FROM settings WHERE k='scanner_gold_mode'").fetchone()
        self.gold_mode = bool(g and g[0] == "1")          # the owner's switch: watch and trade gold alone
        self.tg_state, self.tg_held, self.tg_next, self.tg_name = {"ok": None}, [], 0, None
        self.notify_pending, self.paper_lock, self.paper_marked_at = {}, threading.Lock(), None
        self.tg_env = str(S.TG_CHAT or ""); self.load_owner_chat()
        self.replays = replay.Desk(self); self.drivers = drivers.Drivers(S.db); self.shares = shares.Shares(S.db); self.abroad = {k: shares.Shares(S.db, k) for k in shares.WORLD}; self.shares_task = None
        self.desk_watch = alerts.Watch(self, time.time())
        self.trade_events = []
        self.pos_seen = {}
        self.gold_status = {}
        self.zone_watch=live_zone_watch.Watch(S.db)
        self.zone_finished=None
        self.scan_finished = self.mark_finished = time.time()
        self.restarts = 0

    def set_paused(self, on):
        self.paused = on
        with self.S.db() as con: con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('scanner_paused',?)", ("1" if on else "0",))

    def set_auto(self, on):
        self.auto = on
        with self.S.db() as con: con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('scanner_auto',?)", ("1" if on else "0",))

    def set_gold_mode(self, on):
        self.gold_mode = on
        with self.S.db() as con: con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('scanner_gold_mode',?)", ("1" if on else "0",))

    def run_auto(self, iid, now=None):
        """Answer yes by itself. Demo: Lab trial/proven strategies, proven setups, or a setup with positive rolling paper expectancy.
        Real account: only a proven setup, and only with SCANNER_AUTO_LIVE=1 on top of SCANNER_LIVE=1 and the switch in the EA.
        Every risk cap in B.decide still applies."""
        now = now or time.time()
        b, got = self.live_bridge(now), B.ideas(self.S.db, "id=? AND state='WAITING'", (iid,))
        if not self.auto or self.paused or not b or not got: return False
        if not b["demo"] and not (got[0]["kind"] == "live" and os.getenv("SCANNER_AUTO_LIVE", "0") == "1"): return False
        idea = got[0]
        if b["demo"] and idea.get("origin") in ("lab", "gold"):
            paused = B.lab_trial_paused(B.rolling_edge(self.S.db, idea.get("setup"), now))
            if paused:
                B.note(self.S.db, "lab", f"{idea.get('setup')}: {paused}", now)
                return False
        if b["demo"] and idea.get("origin") not in ("lab", "gold"):
            proven = (B.signal_proof(self.S, B.rules()["proof_trades"]) if idea.get("origin") == "signal-bot" else B.proof(self.S.db, B.rules()["proof_trades"])).get(idea.get("setup"), {}).get("proven")
            if not proven and not B.rolling_edge(self.S.db, idea.get("setup"), now).get("positive"):
                return False
        ok, msg = self.decide(iid, True, "auto")
        B.note(self.S.db, "order", f"{got[0]['sym']} {got[0]['side']}: {msg}", now)
        return ok

    def take_waiting(self, now=None):
        """Send every idea still waiting, once Auto is on and MT5 is a live demo (or a cleared real account)."""
        now = now or time.time()
        return [i["id"] for i in B.ideas(self.S.db, "state='WAITING'") if self.run_auto(i["id"], now)]

    # ── one scan ──────────────────────────────────────────────
    def live_bridge(self, now): return self.bridge if self.bridge and now - self.bridge["at"] <= B.BRIDGE_FRESH else None

    def corr(self, a, b):
        if a == b: return 1.0
        R = self.rets
        return E.correlation(R[a], R[b]) if a in R and b in R else None

    def context(self, now):
        R = B.rules()
        active = B.ideas(self.S.db, B.ACTIVE, limit=100)
        gold_open = bool(B.rows(self.S.db, "SELECT 1 FROM signals WHERE status IN ('OPEN','TP1') LIMIT 1"))
        limit = None
        try:
            import city_desk
            rs = B.rows(self.S.db, "SELECT id,received,status,setup,upd_bar,r_out FROM signals WHERE status IN ('TP2','BE','BE0','SL','EOD')")
            if city_desk.risk(rs, dt.datetime.fromtimestamp(now, dt.timezone.utc))["state"] == "locked": limit = "gold loss limit reached"
        except Exception: limit = "gold loss limit unknown"
        import go_live
        return {"rules": R, "bridge": self.live_bridge(now), "active": active, "gold_open": gold_open, "gold_limit": limit, "corr": self.corr, "paused": self.paused, "auto": self.auto, "gold_mode": self.gold_mode,
                "killed": go_live.blocked(self.S), "now": now, "weekly_latched": go_live.weekly_blocked(self.S, now),
                "in_flight": sum(i["state"] in ("APPROVED", "SENT", "CHECK") for i in active), "proof": B.proof(self.S.db, R["proof_trades"]), "signal_proof": B.signal_proof(self.S, R["proof_trades"]),
                "pairs": B.proof_pairs(self.S.db, R["proof_trades"]), "edge": B.rolling_edges(self.S.db, now),
                "paper_open": B.rows(self.S.db, "SELECT sym,side,setup FROM scanner_paper WHERE status='OPEN'")}

    def compute(self, now, news=None):
        """Pure of network: everything from prices already held. Returns new ideas for the owner."""
        S, ms = self.S, self.src.markets
        t0 = time.perf_counter()
        self.news.update(news if news is not None else (getattr(S.agents, "NEWS", {}) or {}), now)
        ses = session(now)
        scored, sc, paths, missing = {}, {}, {}, []
        rets = {}
        for sym, m in ms.items():
            x = E.score(m.bars)
            if not x or not m.quote: missing.append(sym); continue
            sc[sym], paths[sym], rets[sym] = x, E.path(m.bars, m.quote["mid"]), E.returns(m.bars[60])
        self.rets = rets                                            # swapped in whole, so a tap mid-scan never sees it half built
        groups = {}
        for sym in sc: groups.setdefault(ms[sym].group, []).append(sym)
        avg = {g: [sum(paths[s][i] for s in ss) / len(ss) for i in range(min(len(paths[s]) for s in ss))] for g, ss in groups.items()}
        bridge = self.live_bridge(now)
        spreads = {}
        for sym in sc:
            q, a = ms[sym].quote, E.atr(ms[sym].bars[60])
            sp = q["ask"] - q["bid"] if q.get("bid") else None
            bq = (bridge or {}).get("symbols", {}).get(sym)
            if sp is not None and bq: sp = max(sp, bq["ask"] - bq["bid"])      # the dearer of the feed and the broker actually traded on
            spreads[sym] = (sp, a)
            scored[sym] = {"raw": sc[sym]["raw"], "group": ms[sym].group, "spread_atr": sp / a if sp is not None and a > 0 else None,
                           "edge": paths[sym][-1] - avg[ms[sym].group][-1] if len(groups[ms[sym].group]) > 2 else None}
        R = E.rank(scored, rets=self.rets)
        ms_taken = (time.perf_counter() - t0) * 1000

        paper_gold = not B.rules()["live"]
        gold = ms.get(G.SYM)
        if paper_gold:
            try:
                self.gold_status = G.observe(S.db, gold, now)
            except Exception as exc:
                self.gold_status = {"hold": "gold data unavailable"}
                print("GOLD_GUARD", type(exc).__name__, flush=True)

        def held(m, hours=True):
            q = m.quote
            if m.source != "yahoo" and not quote_live(q, now, LIVE_AGE): return "market closed"
            if m.source == "yahoo": return "delayed price only"
            if paper_gold and m.sym == G.SYM:
                return self.gold_status.get("hold") or self.news.block(m.currencies, now)
            if hours and not session_allows(m, now): return "outside London and New York hours"
            weekend = B.weekend_entry_block(now, m.always_open, m.sym)
            if weekend: return weekend
            return self.news.block(m.currencies, now)

        cards = []
        styles = desk.styles(S.db)
        for side, syms in (("BUY", R["longs"]), ("SELL", R["shorts"])):
            if not styles["scanner"]: break
            for k, sym in enumerate(syms):
                m, q = ms[sym], ms[sym].quote
                raw = sc[sym]["raw"]
                bid, ask = (q["bid"], q["ask"]) if q.get("bid") else (q["mid"], q["mid"])
                plan = E.plan(m.bars, side, bid, ask); plan["close_by"] = B.cap_close_by(now + B.PAPER_MAX_AGE, now, m.always_open, m.sym)
                cards.append({"sym": sym, "side": side, "rank": k + 1, "strength": round(raw if side == "BUY" else 100 - raw, 1), "plan": plan,
                              "origin": "scanner", "source": m.source, "spread": spreads[sym][0], "spread_atr": scored[sym]["spread_atr"], "held": held(m),
                              "verify": E.verify(m.bars, sc[sym]), "live": quote_live(q, now, LIVE_AGE), "always_open": m.always_open})
        proof = B.proof(S.db, B.rules()["proof_trades"])
        pairs = B.proof_pairs(S.db, B.rules()["proof_trades"])
        self.drivers.update(ms, now)
        for f in self.lab.fired(ms, now, proof, pairs):
            if not styles["lab"] or f["id"] in styles["off"]: continue
            m = ms[f["sym"]]; q = m.quote
            if not q or not q.get("bid"): continue
            s = 1 if f["side"] == "BUY" else -1; e = q["ask"] if s > 0 else q["bid"]; sp, a = spreads.get(f["sym"], (q["ask"] - q["bid"], E.atr(m.bars[60])))
            p = {"side": f["side"], "tag": f["tag"], "ready": True, "wait": None, "held": True, "level": e, "entry": e, "stop": e - s * f["risk"], "target": e + s * f["risk"] * f["rr"], "rr": f["rr"], "atr": a,
                 "target_why": "strategy target", "problem": None, "close_by": now + B.cap_hold(f["hold"], now, m.always_open, m.group, m.sym)}
            # The spread is judged against this trade's own stop: an hourly yardstick would wrongly block daily strategies.
            cards.append({"sym": f["sym"], "side": f["side"], "rank": 0, "strength": round(min(99, 60 + 8 * f["t"])), "plan": p, "origin": "lab", "strategy": f["id"], "strategy_ok": f["ok"], "lined": self.drivers.tag(self.lab.spec(f["id"]), m), "passed": f["passed"], "five_year": f.get("five_year"), "source": m.source, "spread": sp,
                          "spread_atr": sp / f["risk"], "held": held(m, False), "verify": E.verify(m.bars, sc[f["sym"]]) if f["sym"] in sc else "not enough price history", "live": quote_live(q, now, LIVE_AGE),
                          "always_open": m.always_open, "ref": f["key"]})
        cards += self.gold_cards(ms, spreads, sc, styles, now, quote_live, LIVE_AGE)
        gold = ms.get("XAUUSD")
        for c in B.signal_cards(S, now, gold.quote if gold else None) if styles["signal-bot"] else []:
            q = gold.quote if gold else None
            c.update(rank=0, source=gold.source if gold else None, spread=spreads.get("XAUUSD", (None,))[0], spread_atr=scored.get("XAUUSD", {}).get("spread_atr"),
                     held=held(gold) if q else "no gold price", verify=None, live=quote_live(q, now, LIVE_AGE))
            if c.get("plan") and not c["plan"].get("close_by"): c["plan"]["close_by"] = now + B.PAPER_MAX_AGE
            if c.get("plan"): c["plan"]["close_by"] = B.cap_close_by(c["plan"]["close_by"], now, False, "XAUUSD")
            c["always_open"] = False
            cards.append(c)

        closed = self.mark_paper(now)
        events = [(f"Paper {t['status']} {t['sym']} {t['side']}", f"{t['r']:+.2f}R · {t.get('setup') or ''}") for t in closed]
        B.expire(S.db, ms, now)
        ctx = self.ctx = self.context(now)
        paper_now = B.paper_account(S.db, ctx["rules"]["risk_pct"])
        day0 = dt.datetime.fromtimestamp(now, LONDON).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        paper_now["today_r"] = round(sum(t["r"] for t in B.rows(S.db, "SELECT r FROM scanner_paper WHERE status!='OPEN' AND closed>=?", (day0,))), 2)
        bridge = ctx.get("bridge")
        for sym, m in ms.items():
            if m.quote and m.quote.get("mid"):
                hist = self.mids.setdefault(sym, [])
                hist.append((now, m.quote["mid"]))
                self.mids[sym] = hist[-6:]
        # Score ablation observes both XAU sides even if the rank floor or
        # correlation filter omitted one. Keep the production cards untouched.
        if paper_gold and gold and G.SYM in sc and styles["scanner"] and G.feed(gold, now) is None:
            try:
                q=gold.quote; raw=sc[G.SYM]["raw"]
                for side in ("BUY","SELL"):
                    p=E.plan(gold.bars,side,q["bid"],q["ask"])
                    p["close_by"]=B.cap_close_by(now+B.PAPER_MAX_AGE,now,False,G.SYM)
                    B.cap_gold(p,side)
                    candidate={"sym":G.SYM,"side":side,"origin":"scanner","strength":round(raw if side=="BUY" else 100-raw,1),
                               "plan":p,"source":gold.source,"spread":spreads[G.SYM][0],
                               "spread_atr":scored[G.SYM]["spread_atr"],"held":held(gold),
                               "verify":E.verify(gold.bars,sc[G.SYM]),"live":quote_live(q,now,LIVE_AGE),"always_open":False}
                    candidate["held"] = candidate.get("held") or liquidity_entry.hold(gold.bars,side,now,q.get("mid"))
                    sizing.apply(candidate,gold,self.mids.get(G.SYM),bridge,S.db,ctx["rules"],paper_now,now)
                    execution.apply(candidate,gold)
                    gold_score_research.observe(S.db,candidate,gold,ctx,self.gold_status,paper_now,G.SYM in R["longs" if side=="BUY" else "shorts"])
            except Exception as exc: print("GOLD_SCORE_RESEARCH_ERROR",type(exc).__name__,flush=True)
        fresh = []
        for c in sorted(cards, key=lambda c: (("gold", "lab", "signal-bot", "scanner").index(c["origin"]), -c["strength"])):
            if c["sym"] == G.SYM and c["origin"] != "signal-bot": B.cap_gold(c["plan"], c["side"])
            m = ms.get(c["sym"])
            if m:
                sizing.apply(c, m, self.mids.get(c["sym"]), bridge, S.db, ctx["rules"], paper_now, now)
                if c["origin"] == "gold": c["adverse"] = None          # these two entry filters were never in the long test
                else: execution.apply(c, m)
            if m:
                c["held"] = c.get("held") or self.news.block(m.currencies, now)
                if m.source != "oanda": c["held"] = c.get("held") or "OANDA price required"
                if paper_gold and c["sym"] == G.SYM and c["origin"] != "signal-bot" and c["plan"].get("ready"):
                    c["held"] = c.get("held") or liquidity_entry.hold(m.bars,c["side"],now,(m.quote or {}).get("mid"))
            gold_only = paper_gold and c["sym"] == G.SYM and c["origin"] != "gold"
            if gold_only:
                try:
                    if c["origin"] == "signal-bot":
                        v = {"pass":False, "gate":4, "why":"tracked by signal bot only"}
                    else:
                        v = G.decide(c, m, ctx, self.gold_status, paper_now)
                        if not c.get("checked") and c["plan"].get("ready"):
                            G.review(S.db, c, m, now, v["why"])
                except Exception as exc:
                    c.pop("checked", None)
                    v = {"pass":False, "gate":2, "why":"gold validation unavailable"}
                    print("GOLD_CHECK_ERROR", type(exc).__name__, flush=True)
            else:
                v = B.run_gates(c, ctx)
            if gold_only and c["origin"] == "scanner":
                self.gold_status["decision"] = v["why"]
            if (c["sym"] == G.SYM and c["origin"] != "signal-bot" and c.get("checked")
                    and sum(t["sym"] == G.SYM and t.get("setup") != c["plan"].get("tag") for t in ctx["paper_open"]) >= B.GOLD_MAX_OPEN
                    and not any(i["sym"] == G.SYM and i["side"] == c["side"] for i in ctx["active"])):
                c.pop("checked"); v = {"pass": False, "gate": 4, "why": "a gold trade is already open"}   # no stacked alerts
            if c.get("checked") or v.get("pass"):
                with S.db() as con:
                    paper_hold = B.paper_entry_block(con, c["sym"], now)
                if paper_hold:
                    c.pop("checked", None)
                    v = {"pass": False, "gate": 3, "why": paper_hold}
            c["verdict"] = v
            if c.get("origin") == "lab" and v.get("why") and str(v.get("why")).startswith("Lab trial paused"):
                key = ("lab-pause", c["plan"].get("tag"))
                if self.seen_verdicts.get(key) != v.get("why"):
                    self.seen_verdicts[key] = v.get("why")
                    B.note(S.db, "lab", f"{c['plan'].get('tag')}: {v['why']}", now)
            if v.get("pass"):
                c["plan"]["size"] = min(c["plan"].get("size") or 1, (c.get("size") or {}).get("size") or 1)
            if c.get("checked") and c["origin"] == "lab": self.lab.seen[c["ref"]] = -1               # taken or stopped by a risk cap: do not offer it again
            opened = B.open_paper(S.db, c, now, return_record=True) if c.get("checked") and c["origin"] != "signal-bot" else None
            if opened:
                if gold_only:
                    v["why"] = "gold opened on paper only"
                    self.gold_status["last_action"] = "paper open"
                ctx["paper_open"].append({"sym": c["sym"], "side": c["side"], "setup": c["plan"].get("tag")})
                B.note(S.db, "paper", f"{c['sym']} {c['side']} opened on paper: {c['plan']['tag']}" + (f" (strong: {', '.join(c['plan']['confirm'])})" if c["plan"].get("confirm") else ""), now)
                events.append((f"Paper OPEN {opened['sym']} {opened['side']}", B.paper_entry_alert(opened, self.digits(opened["sym"]))))
            elif gold_only and c.get("checked"):
                v["why"] = "paper cooldown or duplicate"
            if not gold_only and v["gate"] == 5 and not any(i["sym"] == c["sym"] and i["state"] == "WAITING" for i in ctx["active"]):
                iid = B.queue(S.db, c, v, now)
                if iid:
                    fresh.append(iid); ctx["active"].append({"id": iid, "sym": c["sym"], "side": c["side"], "state": "WAITING", "kind": v["kind"]})
                else: c["verdict"] = {"gate": 5, "pass": False, "why": "already answered or timed out"}
        # Every other market gets a verdict too, so the gates always account for the whole list.
        on = {c["sym"] for c in cards if c["origin"] == "scanner"}; R0 = ctx["rules"]["min_score"]
        rest = []
        for sym, m in ms.items():
            if sym in on: continue
            raw = sc[sym]["raw"] if sym in sc else None
            if raw is None: v = {"gate": 2, "pass": False, "why": "not enough price history" if m.quote else "no price yet"}
            elif sym in R["dropped"]: v = {"gate": 2 if "spread" in R["dropped"][sym] else 1, "pass": False, "why": R["dropped"][sym]}
            else: v = {"gate": 1, "pass": False, "why": "score too low" if max(raw, 100 - raw) < R0 else "outside the top 18"}
            rest.append({"sym": sym, "side": "BUY" if raw is None or raw >= 50 else "SELL", "origin": "scanner", "verdict": v})
        if paper_gold:
            self.gold_status["decision"] = next((c["verdict"]["why"] for c in cards+rest
                if c["sym"]==G.SYM and c["origin"]=="scanner"), "not in universe")
        B.log_checks(S.db, dt.datetime.fromtimestamp(now, LONDON).date().isoformat(), [{**c, "setup": c["plan"]["tag"] if c["origin"] != "scanner" else ""} for c in cards] + rest, now)
        desk.attach(S.db, cards, now)
        self.note_verdicts(cards, rest, now)
        with S.db() as con:
            con.execute("INSERT OR REPLACE INTO scanner_scans VALUES(?,?,?,?,?,?)", (int(now), sum(x["raw"] >= 50 for x in sc.values()), sum(x["raw"] < 50 for x in sc.values()), len(sc), ms_taken, json.dumps(R["order"][:3])))
            con.execute("DELETE FROM scanner_scans WHERE ts<?", (int(now) - 7 * 86400,))
        self.state = {"now": now, "ms": ms_taken, "session": ses, "markets": ms, "score": sc, "paths": paths, "avg": avg, "groups": groups, "rank": R, "cards": cards, "rest": rest, "missing": missing}
        self.trade_events = events
        return fresh, closed

    def page(self):
        text = re.sub(r"/scanner-file/([a-z.0-9]+)", lambda m: f"{m[0]}?v={page_file(self.S.HERE, m[1])[1]}", (self.S.HERE / "scanner.html").read_text())
        return HTMLResponse(self.S.hazway_brand.page(text, "scanner"), headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff"})

    def expected(self):
        """The Lab's strategies and what its own test made with each."""
        return [(labrun.L.name(self.lab.spec(q["id"])), q["id"], q["avg"]) for q in self.lab.trading()]

    def recover_worker(self):
        """Called on Doctor's event loop. Never start a second worker or revive cancellation."""
        state = self.S.app.state
        task = getattr(state, "scanner_task", None)
        if os.getenv("SCANNER_ENABLED", "1") == "0" or not task or not task.done() or task.cancelled():
            return False
        task.exception()  # consume without logging exception details
        state.scanner_task = asyncio.create_task(self.loop())
        mark = getattr(state, "scanner_mark_task", None)
        if not mark or mark.done():
            if mark and not mark.cancelled():
                try: mark.exception()
                except Exception: pass
            state.scanner_mark_task = asyncio.create_task(self.mark_loop())
        return True

    def crew(self):
        """What the live board shows for each agent: its status, when it last reported and whether it is only waiting for the market. Never its notes."""
        out = {}
        for k, a in (getattr(self.S, "AGENTS", None) or {}).items():
            note = str(a.get("note") or "").lower(); st = str(a.get("status") or "idle")
            out[k] = {"s": st if st in ("ok", "running", "idle", "failed") else "idle", "at": a.get("last"),
                      "why": "shut" if "market closed" in note else "telegram" if st == "failed" and "telegram" in note else ""}
        return out

    def desk_health(self):
        """Share the City roster, never raw notes, account details or trade authority."""
        try:
            roles = self.S.desk_roster()["roles"]
            return [dict(role=k, job=v["job"], worker=v["worker_state"],
                         heartbeat=v["heartbeat"], status=v["reported_status"],
                         evidence=(v.get("evidence") or {}).get("state"))
                    for k, v in roles.items()]
        except Exception:
            return None

    def gold_cards(self, ms, spreads, sc, styles, now, quote_live, live_age):
        """The long-tested gold rules. A card exists only for the half hour after a rule's candle closes on a signal."""
        m = ms.get("XAUUSD"); q = m.quote if m else None
        if not m or m.source == "yahoo" or not q or not q.get("bid") or not styles.get("gold", True): return []
        uk = lambda ts: dt.datetime.fromtimestamp(float(ts), LONDON)
        out = []
        extra = B.rows(self.S.db, "SELECT side,opened FROM scanner_paper WHERE origin='gold' AND status='OPEN' AND setup NOT IN (?,?,?)", (goldrules.SMC[0], *(v[0] for v in goldrules.TRADERS.values())))
        taken = {x["side"] for x in extra if now - x["opened"] < 3600}
        running = B.rows(self.S.db, "SELECT side,stop,setup FROM scanner_paper WHERE origin='gold' AND status='OPEN'")
        research = []
        price = (q["bid"], q.get("ask") or q["bid"]) if quote_live(q, now, live_age) else None
        rule_bars = {**m.bars, 5: (m.bars.get(5) or [])[-400:]}  # preserve tested rule history
        signals = goldrules.entries(rule_bars, now, uk, price, research if price else None)
        if price and m.source=="oanda" and not self.news.block(m.currencies, now) and not B.weekend_entry_block(now, False, "XAUUSD"):
            try:
                # Fast live SDP observations have their own close-boundary worker.
                G.observe_entry_candidates(self.S.db, m, research, now)
            except Exception as exc: print("GOLD_ENTRY_RESEARCH_ERROR", type(exc).__name__, flush=True)
        for g in sorted(signals, key=lambda g: not g["core"]):
            kind = goldrules.RULES[g["rule"]]["kind"]; own = kind in goldrules.OWN
            trader = g["rule"] in goldrules.TRADERS                  # their published rules unchanged: no news or Friday filter of ours
            if not g["core"] and not own:                            # as tested: one new daily-set trade per direction an hour, three at once
                if g["side"] in taken or len(extra) >= 3: continue
                taken.add(g["side"])
            rule = goldrules.RULES[g["rule"]]
            s = 1 if g["side"] == "BUY" else -1; e = q["ask"] if s > 0 else q["bid"]
            if g.get("stop") is not None:
                left = s * (e - g["stop"])
                if left < .25 * g["risk"]: continue                  # price is back at the stop: too late to enter
                g = {**g, "risk": left}
            sp, a = spreads.get("XAUUSD", (q["ask"] - q["bid"], None))
            near = lambda stop: abs(stop - (e - s * g["risk"])) <= .05 * g["risk"]
            if any(c["side"] == g["side"] and near(c["plan"]["stop"]) for c in out) or any(t["side"] == g["side"] and t["setup"] != rule["tag"] and near(t["stop"]) for t in running):
                continue                                             # the same entry and stop as another rule is one trade, not two
            p = {"side": g["side"], "tag": rule["tag"], "ready": True, "wait": None, "held": True, "level": e, "entry": e,
                 "stop": e - s * g["risk"], "target": e + s * g["risk"] * g["rr"], "rr": g["rr"], "atr": a or g["risk"], "problem": None,
                 "target_why": "trailing stop" if g["trail"] else "no target: time or trend exit" if trader else "3 times the risk", "trail": g["trail"], "exit": "tested", "confirm": [],
                 "close_by": g.get("until") or (now + rule["seconds"] if kind == "third" else B.cap_close_by(now + rule["seconds"], now, False, "XAUUSD"))}
            weekend = B.weekend_entry_block(now, False, "XAUUSD")
            held = "market closed" if not quote_live(q, now, live_age) else None if trader else weekend or self.news.block(m.currencies, now)
            p["confirm"] = self.gold_confirm(ms, g)
            if g.get("confirmation_at") is not None:
                p.update(confirmation_at=g["confirmation_at"], confirmation_price=g["confirmation_price"], entry_zone=g["zone"], zone_why=g["zone_why"])
            out.append({"sym": "XAUUSD", "side": g["side"], "rank": 0, "strength": 80 if g["core"] else 70, "plan": p, "origin": "gold", "strategy": g["rule"], "strategy_ok": True,
                        "passed": g["core"], "five_year": {"ok": True} if g["core"] else {"ok": False, "why": ("new rule" if own else "daily-set rule") + ": paper and demo only"}, "source": m.source, "spread": sp, "spread_atr": sp / g["risk"] if sp is not None else None,
                        "held": held, "verify": None, "live": quote_live(q, now, live_age), "always_open": trader, "paper_only": kind == "third", "ref": f"{g['rule']}:{g['bar']}"})
        return out

    def gold_confirm(self, ms, g):
        """What else agrees with a gold entry: higher timeframes, and a market that moves against gold sitting at a level."""
        out = ["higher timeframes agree"] if g.get("agree") else []
        s = 1 if g["side"] == "BUY" else -1
        for sym in ("USDJPY", "USDCHF"):
            m = ms.get(sym); rows = (m.bars.get(60) or [])[-48:] if m else []
            r = E.correlation(self.rets[G.SYM], self.rets[sym]) if G.SYM in self.rets and sym in self.rets else None
            if len(rows) < 24 or r is None or r > -.3: continue          # only while it really is moving against gold
            d = -s                                                        # gold up means this one should be turning down
            turn = (rows[-1][4] - rows[-1][1]) * d > 0
            span = sum(x[2] - x[3] for x in rows[-14:]) / 14
            at = min(x[3] for x in rows) if d > 0 else max(x[2] for x in rows)
            near = min(x[3] for x in rows[-4:]) if d > 0 else max(x[2] for x in rows[-4:])
            if turn and abs(near - at) <= span: out.append(f"{sym} {'bouncing off support' if d > 0 else 'turning down from resistance'}")
        return out

    def gold_view(self, private, now, rl):
        """The gold strategies for the page: what each is waiting for, what it has done on paper, and what MT5 still needs."""
        m = self.src.markets.get("XAUUSD")
        if not m: return None
        rows = B.rows(self.S.db, "SELECT setup,side,status,r,live_r,closed FROM scanner_paper WHERE origin='gold'")
        wait = goldrules.watch({**m.bars, 5: (m.bars.get(5) or [])[-400:]}, now, private, lambda ts: dt.datetime.fromtimestamp(float(ts), LONDON))
        shut = B.weekend_entry_block(now, False, "XAUUSD")

        def record(tags):
            mine = [t for t in rows if t["setup"] in tags]
            done = [t["r"] for t in mine if t["status"] != "OPEN" and t["r"] is not None]
            live = [{"side": t["side"], "r": round(t["live_r"], 2) if t["live_r"] is not None else None} for t in mine if t["status"] == "OPEN"]
            return {"n": len(done), "total": round(sum(done), 2), "open": live}

        core = [{"name": r["tag"], "about": r["about"], "wait": wait.get(k) or "Loading the price history", **record({r["tag"]})} for k, r in goldrules.RULES.items() if r["core"] or r["kind"] in goldrules.OWN]
        extra = [r for r in goldrules.RULES.values() if not r["core"] and r["kind"] not in goldrules.OWN]
        out = {"core": core, "daily": {"rules": len(extra), **record({r["tag"] for r in extra})}, "shut": shut, "needs": []}
        if private:
            research=G.entry_research_view(self.S.db)
            out["score_research"]=gold_score_research.view(self.S.db,rl["proof_trades"])
            out["entry_research"]={"mode":research["mode"],"methods":len(research["variants"]),
                "observed":sum(x["observed"] for x in research["variants"].values()),
                "closed":sum(x["closed"] for x in research["variants"].values()),
                "recent":[{k:r[k] for k in ("variant","stop_model","side","status","opened")} for r in research["recent"][:3]]}
        b = self.live_bridge(now)
        if private and b:
            if not b.get("trail"): out["needs"].append("Update the MT5 connector to version 1.27. Until then MT5 will not take these trades.")
            if not b.get("algo"): out["needs"].append("Turn Algo Trading on in MT5.")
            if not b.get("demo") and not rl["live"]: out["needs"].append("Real money is switched off, so these run on paper only.")
        # the smallest gold trade is 0.01 lot, 1 ounce: what balance that needs at this risk setting
        h1 = m.bars.get(60) or []
        fx = self.src.markets.get("GBPUSD"); q = fx.quote if fx else None
        if private and len(h1) > 120 and q and q.get("mid"):
            a = [float(x) for x in goldrules.atr(*goldrules._cols(h1[-200:])[2:5])][-1]
            share = rl["risk_pct"] / 100 * (B.HALF if b and not b.get("demo") else 1)
            out["min_balance"] = int(round(3 * a / q["mid"] / share, -1))
        return out

    def mark_paper(self, now):
        """Advance open paper trades from the quotes already held. Safe to call between scans."""
        with self.paper_lock:
            gold = self.src.markets.get("XAUUSD")
            if gold:                                        # Rayner Teo's exit is a 4-hour close, not a price level
                for t in B.rows(self.S.db, "SELECT id,side,opened FROM scanner_paper WHERE status='OPEN' AND setup=?", (goldrules.TRADERS["gold-third"][0],)):
                    if goldrules.third_exit(gold.bars, t["side"], t["opened"], now):
                        with self.S.db() as con: con.execute("UPDATE scanner_paper SET close_by=? WHERE id=?", (now, t["id"]))
            closed = B.track_paper(self.S.db, self.src.markets, now)
            for t in closed:
                B.note(self.S.db, "paper", f"{t['sym']} {t['side']} paper trade {({'TARGET': 'hit its target', 'STOP': 'was stopped out', 'TIME': 'ran out of time'})[t['status']]}: {t['r']:+.2f}R", now)
            self.paper_marked_at = now
            try: G.advance(self.S.db, self.src.markets.get(G.SYM), now)
            except Exception as exc: print("GOLD_REVIEW_ERROR", type(exc).__name__, flush=True)
            try: G.advance_entry_candidates(self.S.db, gold, now)
            except Exception as exc: print("GOLD_ENTRY_RESEARCH_ERROR", type(exc).__name__, flush=True)
            try: gold_score_research.advance(self.S.db, gold, now)
            except Exception as exc: print("GOLD_SCORE_RESEARCH_ERROR",type(exc).__name__,flush=True)
            return closed

    async def mark_loop(self):
        """Refresh quotes and mark paper every few seconds, independent of the 60 s scan."""
        await asyncio.sleep(14); failing = False
        async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=10)) as client:
            while True:
                t0 = time.time()
                try:
                    if self.src.markets:
                        await asyncio.wait_for(self.src.refresh_quotes(client), timeout=40)
                        closed = await asyncio.to_thread(self.mark_paper, time.time())
                        if closed:
                            import go_live
                            for t in closed:
                                go_live.note_trade(f"Paper {t['status']} {t['sym']} {t['side']}", f"{t['r']:+.2f}R · {t.get('setup') or ''}", "trade")
                            await go_live.flush(self.S)
                        self.mark_finished = time.time()
                        failing = False
                except asyncio.CancelledError: raise
                except Exception as exc:
                    if not failing:                                    # say it once, not every five seconds
                        failing = True; print("HAZWAY_SCANNER_PAPER", type(exc).__name__, flush=True)
                        try: B.note(self.S.db, "paper", f"Paper marks paused: {type(exc).__name__}")
                        except Exception: pass
                await asyncio.sleep(max(1, MARK_EVERY - (time.time() - t0)))

    async def zone_loop(self):
        """Gold-only observation loop, independent of the full scanner.
        It uses the existing OANDA stream; REST is only for closed candle
        verification. A delayed/missed close never backdates a marker."""
        await asyncio.sleep(12)
        async with httpx.AsyncClient(timeout=httpx.Timeout(7,connect=3)) as client:
            while True:
                started=time.time()
                try:
                    m=self.src.markets.get(G.SYM)
                    # Research only; news, pause, session, kill switch still apply.
                    if (m and m.source=="oanda" and not B.rules()["live"] and not self.paused
                            and G.feed(m,started) is None and m.quote.get("streaming")
                            and not self.news.block(m.currencies,started)
                            and G.opening(started) and not B.weekend_entry_block(started,False,G.SYM)):
                        import go_live
                        if not go_live.blocked(self.S) and not go_live.weekly_blocked(self.S,started):
                            await asyncio.to_thread(self.zone_watch.step,m,started)
                            try:await asyncio.wait_for(self.src.refresh_gold_candles(client),timeout=8)
                            except asyncio.TimeoutError:pass
                            now=time.time()
                            m=self.src.markets.get(G.SYM)
                            if (m and not self.paused and G.feed(m,now) is None and m.quote.get("streaming")
                                    and not self.news.block(m.currencies,now) and G.opening(now)
                                    and not go_live.blocked(self.S) and not go_live.weekly_blocked(self.S,now)):
                                await asyncio.to_thread(self.zone_watch.step,m,now)
                                # Preserve the previously tested M10 methods but
                                # observe only within the fresh entry window.
                                await asyncio.to_thread(self.observe_fast_sdp,m,now)
                    else:self.zone_watch.last_mid=None;self.zone_watch.inside=set()
                    self.zone_finished=time.time()
                except asyncio.CancelledError:raise
                except Exception as exc:print("GOLD_ZONE_LIVE_ERROR",type(exc).__name__,flush=True)
                await asyncio.sleep(max(.5,2-(time.time()-started)))

    def observe_fast_sdp(self,m,now):
        # Compute once per new closed M5/M15 snapshot, not every price tick.
        # The real observed quote at the close is retained, never backfilled.
        from types import SimpleNamespace
        key=tuple((tf,(m.bars.get(tf) or [(0,)])[-1][0]) for tf in (5,15))
        if getattr(self,"_fast_sdp_key",None)==key:return
        self._fast_sdp_key=key
        q=dict(m.quote);bars={k:list(v) for k,v in m.bars.items()}
        if not q.get("streaming"):return
        research=list(sdp_entry_research.live_candidates(bars,now,(q["bid"],q["ask"])))
        if research:
            G.observe_entry_candidates(self.S.db,SimpleNamespace(source=m.source,quote=q,bars=bars),research,now)

    async def watch_gold(self):
        # Never duplicate a compute thread or replay a broker action. Network
        # timeouts unwind the current iteration before its normal retry.
        state = self.S.app.state
        while True:
            await asyncio.sleep(60)
            try:
                if os.getenv("SCANNER_ENABLED", "1") == "0": continue
                if self.recover_worker(): self.restarts += 1
                zone = getattr(state,"scanner_zone_task",None)
                if zone and zone.done() and not zone.cancelled():
                    zone.exception();state.scanner_zone_task=asyncio.create_task(self.zone_loop())
                    self.restarts += 1
                marker = getattr(state, "scanner_mark_task", None)
                if marker and marker.done() and not marker.cancelled():
                    marker.exception()
                    state.scanner_mark_task = asyncio.create_task(self.mark_loop())
                    self.restarts += 1
                now = time.time()
                m = self.src.markets.get(G.SYM)
                status = dict(self.gold_status)
                crew = self.crew()
                status.update(agents=len(crew), stale_running=sum(a["s"]=="running" and
                    now-(_ts(a["at"]) or 0)>600 for a in crew.values()),
                    ready_scan=bool(self.state), news_verified=bool(self.news.ok),
                    paused=self.paused, oanda_stream=bool(self.src.oanda_streaming(now)),
                    calendar_hold=self.news.block(("USD",),now), last_error=bool(self.last_error))
                status.update(scan_age=int(now-self.scan_finished), mark_age=int(now-self.mark_finished),
                              stalled=now-self.scan_finished > 240 or now-self.mark_finished > 90,
                              restarted=self.restarts, failed_agents=sum(a["s"]=="failed" for a in crew.values()),
                              feed=G.feed(m,now) or "fresh", telegram=self.tg_state.get("ok"),
                              tg_last_accepted=getattr(self.S,"TG_HEALTH",{}).get("last_delivery_ok"),
                              paper_profile=not B.rules()["live"],
                              zone_watch_age=int(now-self.zone_finished) if self.zone_finished else None)
                self.gold_health = status
                # Aggregate only, no private prices, credentials or trade IDs.
                try:
                    score_summary=gold_score_research.view(self.S.db,B.rules()["proof_trades"])
                    print("HAZWAY_GOLD_SCORE_RESEARCH",json.dumps(score_summary,default=str),flush=True)
                except Exception as exc: print("GOLD_SCORE_RESEARCH_ERROR",type(exc).__name__,flush=True)
                print("HAZWAY_GOLD_HEALTH", json.dumps(status, default=str), flush=True)
            except asyncio.CancelledError: raise
            except Exception as exc: print("GOLD_WATCH_ERROR", type(exc).__name__, flush=True)

    async def loop(self):
        await asyncio.sleep(12)
        self.src.start_streams()
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=10)) as client:
                while True:
                    t0 = time.time(); self.src.start_streams()          # brings back a stream that has died
                    try:
                        await asyncio.wait_for(self.src.refresh(client, t0), timeout=150)
                        await asyncio.wait_for(self.drivers.refresh(client, t0), timeout=45)
                        await asyncio.wait_for(self.refresh_whales(client, t0), timeout=45)
                        fresh, _ = await asyncio.to_thread(self.compute, time.time())
                        self.scan_finished = time.time()
                        self.last_error = None
                        import go_live
                        go_live.enforce(self.S, time.time())
                        for title, body in getattr(self, "trade_events", []) or []:
                            go_live.note_trade(title, body, "trade")
                        self.trade_events = []
                        await go_live.flush(self.S)
                        cfg = self.src.oanda_cfg() if self.src.mode == "oanda" else None
                        if cfg and (self.lab_task is None or self.lab_task.done()):
                            if self.lab.due(t0): self.lab_task = asyncio.create_task(self.lab.run(client, cfg, dict(self.src.markets), t0))
                            elif self.lab.gold_due(t0): self.lab_task=asyncio.create_task(self.lab.run_gold(client,cfg,dict(self.src.markets),t0))
                        if os.getenv("SCANNER_SHARES", "1") != "0" and (self.shares_task is None or self.shares_task.done()):          # one country at a time
                            book = next((b for b in (self.shares, *self.abroad.values()) if b.due(t0)), None)
                            if book: self.shares_task = asyncio.create_task(book.refresh(client, t0))
                        if len(self.lab.seen) > 20000: self.lab.seen.clear()
                        taken = set(await asyncio.to_thread(self.take_waiting))
                        for iid in fresh:
                            await self.notify(iid, taken=iid in taken)
                        for iid in taken:
                            if iid not in fresh:
                                await self.notify(iid, taken=True)
                        await self.retry_notifies()
                    except asyncio.CancelledError: raise
                    except asyncio.TimeoutError:
                        self.last_error = "scanner refresh timed out"
                        print("HAZWAY_SCAN_TIMEOUT restarting worker", flush=True)
                        # Exit via finally so streams close. Doctor/watch_gold
                        # may replace this task only after it has finished.
                        return
                    except Exception as exc:
                        self.last_error = type(exc).__name__ + ": " + str(exc)[:120]
                        print("HAZWAY_SCANNER_ERROR", self.last_error, flush=True)
                    try:
                        if self.S.TG_TOKEN and self.S.TG_CHAT:
                            await self.tg_check(time.time())
                            await self.retry_notifies()
                    except asyncio.CancelledError: raise
                    except Exception as exc: print("HAZWAY_SCANNER_ALERT", type(exc).__name__, flush=True)
                    await asyncio.sleep(max(5, EVERY - (time.time() - t0)))
        finally:
            await self.src.stop_streams()

    # ── Telegram ──────────────────────────────────────────────
    async def tg(self, method, **body):
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(f"{self.S.TG_API}/bot{self.S.TG_TOKEN}/{method}", json=body)
            return r.json()

    async def notify(self, iid, taken=False):
        """A private message with Approve and Skip buttons. Never sent to the group."""
        S = self.S
        if not S.TG_TOKEN or not S.TG_CHAT or os.getenv("SCANNER_TELEGRAM", "1") == "0": return
        got = B.ideas(S.db, "id=?", (iid,))
        if not got: return
        i, p = got[0], got[0]["plan"]
        d = self.digits(i["sym"])
        conf = desk.confidence(S.db, i.get("setup") or p.get("tag") or "", time.time())
        pref = desk.prefs(S.db).get(i.get("setup") or p.get("tag") or "") or {}
        learned = ""
        if pref.get("skipped") or pref.get("acted"):
            learned = f"\nYou have answered this setup {pref.get('acted') or 0} times and skipped it {pref.get('skipped') or 0} times. This alert is still shown."
        win = f"\nPaper win record {conf['pct']}% over {conf['n']} closed trades. Past results, not a forecast." if conf.get("ready") else f"\nNo win record yet ({conf.get('n') or 0} of 30 closed paper trades). The rank score is not a win chance."
        ask = (not taken) and (not self.auto)
        tail = "\n\nAuto is on, so it's gone to MT5." if taken else ("\n\nAuto is on. It goes to MT5 as soon as the account and the checks allow it." if self.auto else " Good for 30 minutes.")
        text = (f"{'🟢' if i['side'] == 'BUY' else '🔴'} <b>{i['sym']} {i['side']}</b> · {i['score']:.0f}/100\n{html.escape(p['tag'].title())}{win}{learned}\n\nEntry {p['entry']:.{d}f}\nStop {p['stop']:.{d}f}\n" + ("No fixed target: it runs until its stop or exit rule closes it" if B.open_ended(p) else f"Target {p['target']:.{d}f}  (1:{p['rr']:g})") + "\n\n"
                + (f"Also agrees: {html.escape(', '.join(p['confirm']))}. Stronger signal.\n" if p.get("confirm") else "") + ("Demo only, this setup hasn't proven itself on paper yet." if i["kind"] == "demo" else "Cleared for your live account.") + tail)
        markup = {"inline_keyboard": [[{"text": "✅ Yes, take it", "callback_data": f"sc:y:{iid}"}, {"text": "Skip", "callback_data": f"sc:n:{iid}"}]]} if ask else {"inline_keyboard": []}
        try:
            ok = await self.private(text, hold=False, reply_markup=markup)
        except Exception as exc:
            ok = False
            print("HAZWAY_SCANNER_TELEGRAM", type(exc).__name__, flush=True)
        if ok:
            self.notify_pending.pop(iid, None)
            return True
        first = iid not in self.notify_pending
        self.notify_pending[iid] = {"taken": bool(taken), "at": time.time()}
        if first: B.note(S.db, "risk", f"{i['sym']} {i['side']} idea Telegram did not send. It is still waiting on the desk.")
        return False

    async def retry_notifies(self):
        """Resend idea alerts that failed, while the idea is still waiting. Buttons are rebuilt, never held stale."""
        now = time.time()
        for iid, pending in list(self.notify_pending.items()):
            got = B.ideas(self.S.db, "id=?", (iid,))
            if not got or got[0]["state"] != "WAITING" or (got[0].get("expires") or 0) < now:
                self.notify_pending.pop(iid, None); continue
            await self.notify(iid, taken=pending.get("taken"))

    async def on_callback(self, q):
        """Only a tap by the owner, in the owner's own private chat, counts as a yes."""
        S, m = self.S, re.fullmatch(r"sc:([yn]):([0-9a-f]{10})", str(q.get("data") or ""))
        chat, who = ((q.get("message") or {}).get("chat") or {}).get("id"), (q.get("from") or {}).get("id")
        if not m: return
        if not S.TG_CHAT or str(chat) != str(S.TG_CHAT) or str(who) != str(S.TG_CHAT):
            await self.tg("answerCallbackQuery", callback_query_id=q.get("id"), text="Only the owner can approve trades."); return
        ok, msg = self.decide(m[2], m[1] == "y", "telegram")
        await self.tg("answerCallbackQuery", callback_query_id=q.get("id"), text=msg[:190], show_alert=not ok)
        done = B.ideas(S.db, "id=?", (m[2],))
        if done and done[0]["state"] != "WAITING":
            await self.tg("editMessageReplyMarkup", chat_id=chat, message_id=q["message"]["message_id"], reply_markup={"inline_keyboard": []})
            await S.tg_send(chat, html.escape(msg), reply_to=q["message"]["message_id"])

    def recheck(self, idea, now=None):
        """Session and news, asked again at the moment of approval and again as the order leaves. Lab strategies were tested round the clock, so they keep their own hours."""
        now, m = now or time.time(), self.src.markets.get(idea["sym"])
        if not m: return "market is no longer scanned"
        if idea.get("state") == "APPROVED":
            q, plan = m.quote or {}, idea["plan"]
            if m.source == "yahoo" or not q.get("tradeable") or not all(
                isinstance(q.get(k), (int, float)) and math.isfinite(q[k]) for k in ("bid", "ask", "ts")
            ) or not 0 < q["bid"] <= q["ask"] or not quote_live(q, now, LIVE_AGE):
                return "no current two-sided price at dispatch"
            distance = abs(plan["entry"] - plan["stop"])
            if distance <= 0 or abs(B.drift(plan, idea["side"], q)) > B.MAX_DRIFT_R:
                return "price moved on at dispatch"
            if q["ask"] - q["bid"] > .12 * distance:
                return "spread too wide at dispatch"
            routed = sizing.route(idea["sym"], idea["side"], {**q, "source": m.source}, self.live_bridge(now))
            blocked = sizing.thin(routed)
            if blocked: return blocked
            if idea["origin"] != "gold":                            # not part of the long test
                atr = plan.get("atr")
                against = sizing.adverse(idea["side"], atr, self.mids.get(idea["sym"]))
                if against: return against
                flow = execution.flow(m.bars, q, idea["side"])
                if flow["against"]: return "order flow is against this side"
        if idea["origin"] not in ("lab", "gold") and not session_allows(m, now): return "outside London and New York hours"
        weekend = B.weekend_entry_block(now, m.always_open, m.sym)
        if weekend: return weekend
        b = self.live_bridge(now)
        if b and not B.mt5_offers(b, idea["sym"]): return "not on MT5 broker"
        return self.news.block(m.currencies, now)

    def decide(self, iid, yes, who):
        now = time.time()
        got = B.ideas(self.S.db, "id=?", (iid,))
        m = self.src.markets.get(got[0]["sym"]) if got else None
        if yes and got and got[0]["state"] == "WAITING":
            why = self.recheck(got[0], now)
            if why:
                desk.audit(self.S.db, who, "approve-blocked", why, got[0]["sym"], got[0]["side"], got[0].get("setup") or "", now)
                return False, "Not right now: " + why + "."
        ok, msg = B.decide(self.S.db, iid, yes, who, self.context(now), m.quote if m else None, now)
        if got: desk.audit(self.S.db, who, "approve" if yes else "reject", msg, got[0]["sym"], got[0]["side"], got[0].get("setup") or "", now)
        if got and who in ("web", "telegram"): desk.learn(self.S.db, got[0].get("setup") or got[0]["sym"], yes, now)
        return ok, msg

    def note_verdicts(self, cards, rest, now):
        for c in cards:
            v = c["verdict"]; key = (c.get("origin"), c["sym"], c["side"]); mark = (v.get("gate"), v.get("why"), v.get("pass"))
            if self.seen_verdicts.get(key) == mark: continue
            self.seen_verdicts[key] = mark
            desk.audit(self.S.db, c.get("origin") or "scanner", "gate", v.get("why") or "", c["sym"], c["side"], f"gate {v.get('gate')}", now)
        if len(self.seen_verdicts) > 800: self.seen_verdicts = dict(list(self.seen_verdicts.items())[-400:])

    def alert(self, sym, side, yes, who):
        now = time.time()
        waiting = B.ideas(self.S.db, "state='WAITING' AND sym=? AND side=?", (sym, side))
        if waiting: return self.decide(waiting[0]["id"], yes, who)
        card = next((c for c in (self.state or {}).get("cards", []) if c["sym"] == sym and c["side"] == side), None)
        why = (card or {}).get("verdict", {}).get("why") or "no live alert for that market"
        if not yes:
            desk.audit(self.S.db, who, "reject", "dismissed: " + why, sym, side, now=now)
            desk.learn(self.S.db, ((card or {}).get("plan") or {}).get("tag") or sym, False, now)
            return True, "Rejected. " + why
        desk.audit(self.S.db, who, "approve-blocked", why, sym, side, now=now)
        return False, "Not approved. " + why

    async def refresh_whales(self, client, now):
        if now - self.whale_at < 180: return
        self.whale_at = now
        try:
            r = await client.get("https://blockchain.info/unconfirmed-transactions?format=json")
            r.raise_for_status()
            moves = desk.whales_from_unconfirmed(r.json())
            self.whales = {"available": True, "moves": moves, "floor_btc": desk.WHALE_BTC,
                           "why": "Public unconfirmed Bitcoin outputs of 50 BTC or more. An address is not a named person, and this does not place a trade."}
        except Exception as exc:
            self.whales = {"available": False, "moves": [], "why": "On-chain feed did not answer: " + type(exc).__name__}

    def load_owner_chat(self):
        """A chat linked from the page replaces the server setting, until that setting itself is changed."""
        with self.S.db() as con: r = con.execute("SELECT v FROM settings WHERE k='telegram_owner_chat'").fetchone()
        try: saved = json.loads(r[0]) if r else {}
        except ValueError: saved = {}
        if self.tg_env and saved.get("env") == self.tg_env and re.fullmatch(r"\d{1,20}", str(saved.get("chat") or "")): self.S.TG_CHAT = str(saved["chat"])

    def _codes(self, now, new=None):
        """One-time codes live in the database, so a server update between showing the button and tapping it does no harm."""
        with self.S.db() as con: r = con.execute("SELECT v FROM settings WHERE k='telegram_link_codes'").fetchone()
        try: codes = json.loads(r[0]) if r else {}
        except ValueError: codes = {}
        codes = {c: t for c, t in codes.items() if now - t < 3600}
        if new: codes[new] = now
        if new or new == "":
            with self.S.db() as con: con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('telegram_link_codes',?)", (json.dumps(codes if new else {}),))
        return codes

    def link_code(self, now):
        """One-time code for the page's Open the bot button. Only the signed-in owner is ever shown it."""
        fresh = [c for c, t in self._codes(now).items() if now - t < 1800]
        if fresh: return fresh[-1]
        c = secrets.token_urlsafe(18); self._codes(now, c); return c

    async def link_chat(self, code, chat, who, now=None):
        """Someone tapped Start in a private chat. It becomes the owner's chat only if he can't be reached now, and either it carries
        the code his signed-in page showed, or Telegram itself says this person created the Hazway signals group."""
        now = now or time.time()
        if not self.tg_env or str(chat) != str(who) or not re.fullmatch(r"\d{1,20}", str(chat)): return False
        if self.tg_state["ok"] is None: self.tg_next = 0; await self.tg_check(now)
        if self.tg_state["ok"] is not False or self.tg_state.get("why") not in ("start", "blocked"): return False
        how = "page code" if code and str(code) in self._codes(now) else None
        if not how and str(chat) != str(self.S.TG_CHAT) and getattr(self.S, "TG_GROUP", ""):
            try: r = await self.tg("getChatMember", chat_id=self.S.TG_GROUP, user_id=who) or {}
            except Exception: r = {}
            if r.get("ok") and (r.get("result") or {}).get("status") == "creator": how = "group creator"
        print("HAZWAY_TELEGRAM_LINK", how or "not the owner", flush=True)
        if not how: return False
        self._codes(now, "")
        with self.S.db() as con: con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('telegram_owner_chat',?)", (json.dumps({"chat": str(chat), "env": self.tg_env}),))
        self.S.TG_CHAT = str(chat); self.tg_next = 0
        await self.tg_check(now); return True

    def tg_mark(self, r, now):
        """Remembers whether Telegram accepted the last private message, and why not."""
        if r.get("ok"): self.tg_state = {"ok": True, "at": now}; return True
        why = str(r.get("description") or "").lower()
        kind = "blocked" if "blocked" in why else "start" if "initiate conversation" in why or "chat not found" in why else "off" if r.get("error_code") in (401, 404) else "other"
        self.tg_state = {"ok": False, "why": kind, "since": self.tg_state.get("since") or now, "at": now}; return False

    async def private(self, text, hold=True, now=None, **k):
        """A message to the owner. If Telegram refuses it, it is kept for 12 hours and sent once he can be reached."""
        now = now or time.time()
        try: r = await self.tg("sendMessage", chat_id=self.S.TG_CHAT, text=text, parse_mode="HTML", **k)
        except Exception as e: r = {"ok": False, "description": type(e).__name__}
        if self.tg_mark(r or {}, now): return True
        if hold: self.tg_held = (self.tg_held + [(now, text)])[-8:]
        print("HAZWAY_TELEGRAM_PRIVATE", self.tg_state["why"], flush=True); return False

    async def tg_check(self, now):
        """Asks Telegram whether he can be reached, without sending a message: every minute while he can't, otherwise hourly."""
        if now < self.tg_next: return
        was = self.tg_state["ok"]
        try:
            if not self.tg_name: self.tg_name = ((await self.tg("getMe") or {}).get("result") or {}).get("username")
            ok = self.tg_mark(await self.tg("sendChatAction", chat_id=self.S.TG_CHAT, action="typing") or {}, now)
        except Exception as e: ok = self.tg_mark({"description": type(e).__name__}, now)
        self.tg_next = now + (3600 if ok else 55)
        if ok and was is False:
            held, self.tg_held = [t for at, t in self.tg_held if now - at < 12 * 3600], []
            await self.private("✅ <b>Hazway can reach you now.</b> Alerts and the 9pm summary will arrive here." + (f" {len(held)} missed while it couldn't:" if held else ""), hold=False, now=now)
            for t in held: await self.private(t, now=now)
            await self.retry_notifies()

    # ── what the page sees ────────────────────────────────────
    def digits(self, sym):
        m = self.src.markets.get(sym)
        if not m or not m.quote: return 5
        return m.digits if m.source == "oanda" else 5 if m.quote["mid"] < 10 else 3 if m.quote["mid"] < 500 else 2

    def view(self, private, now=None, role=None):
        """Prices, the account and approvals only for the signed-in owner; everyone else sees scores and shapes in ATR units.
        A collab watcher sees live signals and the risk panel. Approve, reject and strategy switching stay with the owner."""
        role = role or ("owner" if private else "public")
        private, watch = role == "owner", role in ("owner", "collab")
        s, now = self.state, now or time.time()
        base = {"ready": bool(s), "private": private, "role": role, "can": {"approve": private, "styles": private, "control": private, "invite": private},
                "error": self.last_error if watch else bool(self.last_error), "every": EVERY, "paused": self.paused, "auto": self.auto, "auto_live": os.getenv("SCANNER_AUTO_LIVE", "0") == "1", "gates": B.GATES}
        base["gold_mode"] = self.gold_mode
        from .signal_coverage import current as signal_coverage
        base["signal_coverage"] = signal_coverage(self.S,now)
        from .gold_candidate_registry import catalog as candidate_catalog
        base["candidate_registry"]=candidate_catalog(self.S.db)
        if self.gold_mode and s: s = gold_state(s)
        base["sources"] = {"mode": self.src.mode, **self.src.status}
        base["styles"] = desk.styles(self.S.db)
        base["feed"] = desk.feed_status(self.src.markets, now, (s or {}).get("now") if s else None, self.src.mode, LIVE_AGE)
        if not s: return base
        R, ms, sc = s["rank"], s["markets"], s["score"]
        short = {(c["sym"], c["side"]): c for c in s["cards"] if c["origin"] == "scanner"}
        thin = lambda p, n=33: [p[round(i * (len(p) - 1) / (n - 1))] for i in range(n)] if p else []
        hits = {t["sym"]: t for t in B.rows(self.S.db, "SELECT sym,side,r,closed FROM scanner_paper WHERE status='TARGET' AND closed>?", (now - 86400,))}

        def card(c, full):
            m, p = ms[c["sym"]], c["plan"]
            h = m.bars[60][-18:]; a = p["atr"]
            q = {"s": c["sym"], "side": c["side"], "rank": c["rank"], "score": int(c["strength"]), "tag": p["tag"], "ready": p["ready"], "held": c["held"], "wait": p["wait"] or p["problem"],
                 "bars": [round((b[2] - b[3]) / a, 2) for b in h], "up": [int(b[4] >= b[1]) for b in h], "verdict": c["verdict"] if watch or c["verdict"]["gate"] != 3 or c["verdict"]["pass"] else {**c["verdict"], "why": "risk cap"}, "group": m.group,
                 "confidence": c.get("confidence") or desk.confidence(self.S.db, p["tag"], now),
                 "regime": desk.regime(sc.get(c["sym"]), s["paths"].get(c["sym"])),
                 "mtf": desk.mtf_check(c["side"], (sc.get(c["sym"]) or {}).get("tf"))}
            if full:
                n = lambda x: round((x - p["entry"]) / a, 3)
                q.update(badge=m.badge, name=m.name, rr=p["rr"], held_level=p["held"], target_why=p["target_why"], tf=sc[c["sym"]]["tf"], parts=sc[c["sym"]]["parts"], no_volume=sc[c["sym"]]["no_volume"],
                         k=[[n(b[1]), n(b[2]), n(b[3]), n(b[4])] for b in m.bars[60][-24:]], tw=p.get("target_why"), lv={"stop": n(p["stop"]), "target": None if B.open_ended(p) else n(p["target"]), "level": n(p["level"])},
                         hit=bool(c["sym"] in hits and hits[c["sym"]]["side"] == c["side"]))
                if private: q["px"] = {k: "none" if k == "target" and B.open_ended(p) else f"{p[k]:.{self.digits(c['sym'])}f}" for k in ("entry", "stop", "target", "level")}
            return q
        public = lambda v: v if watch or v["pass"] or v["gate"] != 3 else {**v, "why": "risk cap"}          # never tell strangers what the account holds
        verdicts = [{"s": c["sym"], "side": c["side"], "origin": c["origin"], "gate": c["verdict"]["gate"], "pass": c["verdict"]["pass"], "why": public(c["verdict"])["why"]} for c in s["cards"] + s["rest"]]
        rl = B.rules()
        base.update({
            "ts": s["now"], "ms": round(s["ms"], 1), "session": gold_session(s["now"]) if self.gold_mode else s["session"], "news": {"ok": self.news.ok, "next": self.news.next(now)},
            "count": {"total": len(ms), "scored": len(sc), "bull": sum(x["raw"] >= 50 for x in sc.values()), "bear": sum(x["raw"] < 50 for x in sc.values()), "live": sum(bool(m.quote and quote_live(m.quote, now, LIVE_AGE)) for m in ms.values())},
            "groups": [{"name": g, "score": round(sum(sc[x]["raw"] for x in s["groups"][g]) / len(s["groups"][g])), "n": len(s["groups"][g]), "path": [round(v, 2) for v in thin(s["avg"][g])]} for g in U.GROUPS if g in s["groups"]],
            "markets": [{"s": x, "g": ms[x].group, "raw": round(sc[x]["raw"], 1), "path": [round(v, 2) for v in thin(s["paths"][x])], "hr": round(s["paths"][x][-1] - s["paths"][x][-5], 2), "regime": desk.regime(sc[x], s["paths"][x]), "feed": desk.feed_kind(ms[x], now, LIVE_AGE)} for x in R["order"]],
            "longs": [card(short[(x, "BUY")], True) for x in R["longs"]], "shorts": [card(short[(x, "SELL")], True) for x in R["shorts"]],
            "dropped": R["dropped"], "missing": s["missing"], "verdicts": verdicts, "blocked": sum(not v["pass"] for v in verdicts),
            "rules": {k: rl[k] for k in ("risk_pct", "daily_stop_pct", "weekly_stop_pct", "max_open", "min_score", "proof_trades", "live")},
            "proof": B.proof(self.S.db, rl["proof_trades"]), "paper": B.paper_account(self.S.db, rl["risk_pct"]),
            "paper_open": [{"s": t["sym"], "side": t["side"], "setup": t["setup"], "r": round(t["live_r"], 2) if t["live_r"] is not None else None, "rr": t["rr"], "opened": t["opened"], "trail": bool(t.get("trail")), "exit_plan": B.exit_plan(t), "px": [f"{x:.{self.digits(t['sym'])}f}" for x in (t["entry"], B.stop_now(t))] + ["none" if B.open_ended(t) else f"{B.target_now(t):.{self.digits(t['sym'])}f}"]} for t in B.rows(self.S.db, "SELECT * FROM scanner_paper WHERE status='OPEN' ORDER BY id DESC LIMIT 40")],
            "paper_closed": [{"s": t["sym"], "side": t["side"], "setup": t["setup"], "r": round(t["r"], 2) if t["r"] is not None else None, "status": t["status"], "closed": t["closed"]} for t in B.rows(self.S.db, "SELECT * FROM scanner_paper WHERE status!='OPEN' ORDER BY closed DESC LIMIT 30")],
            "breadth": [[t["ts"], t["bull"], t["bear"]] for t in reversed(B.rows(self.S.db, "SELECT ts,bull,bear FROM scanner_scans ORDER BY ts DESC LIMIT 90"))]})
        if not private:
            for trade in base["paper_open"]: trade.pop("px", None); trade.pop("exit_plan", None)
        base["agents"] = self.crew()
        base["lab"] = self.lab.view(base["proof"], rl["proof_trades"])
        if private: base["lab"]["lined"] = self.drivers.view(); base["lab"]["writer"] = self.lab.writing(base["proof"], rl["proof_trades"])
        base["gold"] = self.gold_view(private, now, rl)
        base["paper"]["gold_partial_results"] = B.gold_partial_results(self.S.db)
        day = dt.datetime.fromtimestamp(now, LONDON).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        base["today_r"] = round(sum(t["r"] for t in B.rows(self.S.db, "SELECT r FROM scanner_paper WHERE status!='OPEN' AND r IS NOT NULL AND closed>=?", (day,))), 2)
        base["risk"] = desk.risk_view(rl, base["paper"], base["paper_open"], base["today_r"], self.bridge if private else None)
        syms = [c["s"] for c in base["longs"] + base["shorts"]] + [t["s"] for t in base["paper_open"]]
        base["correlation"] = desk.correlation_view(syms, self.corr)
        base["anomalies"] = desk.anomalies(self.S.db, s, base["paper_open"], rl, now, EVERY)
        if base["paper_open"] and self.paper_marked_at and now - self.paper_marked_at > max(20, MARK_EVERY * 4):
            base["anomalies"].append({"kind": "paper", "why": f"Paper marks are {int(now - self.paper_marked_at)} seconds old."})
        base["sandbox"] = desk.sandbox(base["lab"], base["proof"], rl["proof_trades"], rl["live"])
        base["live"] = LV.snapshot(self, private, now, role)
        base["alerts"] = [{"s": c["sym"], "side": c["side"], "origin": c["origin"], "score": int(c["strength"]), "tag": c["plan"]["tag"], "confidence": c.get("confidence"),
                           "gate": c["verdict"]["gate"], "pass": c["verdict"]["pass"], "why": public(c["verdict"])["why"],
                           "regime": desk.regime(sc.get(c["sym"]), s["paths"].get(c["sym"])),
                           "mtf": desk.mtf_check(c["side"], (sc.get(c["sym"]) or {}).get("tf"))} for c in s["cards"]]
        base["regimes"] = {sym: desk.regime(sc.get(sym), s["paths"].get(sym)) for sym in sc}
        base["scorecard"] = desk.scorecard(base["lab"])
        base["whales"] = self.whales
        base["profit"] = sizing.snapshot(s["cards"], self.S.db)
        base["execution"] = execution.snapshot(s["cards"], ms, self.bridge if private else None)
        waiting = B.ideas(self.S.db, "state='WAITING'")
        base["waiting"] = len(waiting)
        if watch:
            keys = ("id", "sym", "side", "setup", "score", "kind", "state", "reason", "origin", "created", "expires", "ticket") if private else ("sym", "side", "setup", "score", "kind", "state", "reason", "origin", "created", "expires")
            f = lambda i: {**{k: i[k] for k in keys}, "rr": i["plan"]["rr"], "px": {k: "none" if k == "target" and B.open_ended(i["plan"]) else f"{i['plan'][k]:.{self.digits(i['sym'])}f}" for k in ("entry", "stop", "target")}}
            base["ideas"] = [f(i) for i in waiting]
            if not private:
                for idea in base["ideas"]: idea.pop("px", None)
            if private: base["recent"] = [f(i) for i in B.ideas(self.S.db, "state!='WAITING'", limit=12)]
        if self.gold_mode: gold_lists(base)
        if private:
            base["checks"] = B.checks(self.S.db, dt.datetime.fromtimestamp(now, LONDON).date().isoformat())
            base["activity"] = B.rows(self.S.db, "SELECT t,kind,text FROM scanner_log ORDER BY id DESC LIMIT 60")
            base["audit"] = desk.recent(self.S.db)
            import go_live
            ks = go_live.load(self.S.db); base["kill"] = {"on": bool(ks.get("killed")), "why": ks.get("reason"), "at": ks.get("at")}
            base["alert_prefs"] = desk.prefs(self.S.db)
            base["memory"] = desk.memory_get(self.S.db)
            b = self.bridge
            setups = {}
            if b:
                for idea in B.ideas(self.S.db, "ticket IS NOT NULL AND ticket!=''", limit=200):
                    setups[idea["id"]] = idea.get("setup")
            matched = list(b.get("offered") or []) if b else []
            known = list(self.src.markets)
            unmatched = list(b.get("unmatched") or []) if b and b.get("unmatched") is not None else ([s for s in known if s not in set(matched)] if b and b.get("offered") is not None else [])
            def pos_row(p):
                comment = str(p.get("comment") or "")
                who = comment[3:] if comment.startswith("HZS") else ""
                setup = setups.get(who) or B.MAGIC.get(p.get("magic"), "Manual / other")
                return {**p, "bot": B.MAGIC.get(p.get("magic"), "Manual / other"), "setup": setup}
            base["gbp_fx"] = gbp_display.rate(self, b.get("currency"), now) if b else None
            base["mt5"] = None if not b else {**{k: b.get(k) for k in ("demo", "algo", "currency", "balance", "equity", "day_start", "server", "login_tail", "bots")}, "age": round(now - b["at"]), "live": now - b["at"] <= B.BRIDGE_FRESH,
                                              "positions": [pos_row(p) for p in b.get("positions", [])], "closed": history.just_closed(self.S.db, b.get("login_hash"), now),
                                              "offered": {"matched": matched, "unmatched": unmatched, "list": matched}}
            base["telegram"] = None if not (self.S.TG_TOKEN and self.S.TG_CHAT) else {**{k: self.tg_state.get(k) for k in ("ok", "why", "since")}, "bot": self.tg_name, "held": len(self.tg_held) + len(self.notify_pending), "code": self.link_code(now) if self.tg_state.get("why") in ("start", "blocked") else None}
            base["ask_ai"] = ask.ready()
            base["desk_health"] = self.desk_health()
            if self.gold_mode: gold_lists(base)
            base["mt5_ready"] = len(os.getenv("HAZWAY_MT5_TOKEN", "")) >= 24
            base["collab"] = collab.listing(self.S.db, now)
        elif role == "collab":
            base["collab"] = {"watching_as": "guest", "note": "You can see live signals and the risk panel. Approve, reject and strategy switching stay with the owner."}
        return base

    def _note_price_gap(self, syms, now):
        """Once a minute, how far the MT5 broker's gold price is from OANDA's. Log only: it changes no decision."""
        import broker_feed
        mt5 = next((v for k, v in syms.items() if k.upper().startswith("XAUUSD")), None)
        q = broker_feed.BROKER.quote
        if not mt5 or not q or now - q["received_at"] > 5 or now - getattr(self, "_gap_at", 0) < 60: return
        self._gap_at = now
        print("HAZWAY_PRICE_GAP", json.dumps({"mt5_minus_oanda": round((mt5["bid"] + mt5["ask"]) / 2 - q["price"], 3),
              "mt5_spread": round(mt5["ask"] - mt5["bid"], 3), "oanda_spread": round(q["ask"] - q["bid"], 3)}), flush=True)

    # ── MT5 connector ─────────────────────────────────────────
    def sync(self, j, now):
        num = lambda v: float(v) if isinstance(v, (int, float)) and abs(v) < 1e12 else 0.0
        txt = lambda v, n=40: re.sub(r"[^\w .&+#/-]", "", str(v or ""))[:n]
        pos = [{"ticket": txt(p.get("ticket"), 20), "sym": txt(p.get("sym"), 20), "side": "BUY" if p.get("side") == "BUY" else "SELL", "magic": int(num(p.get("magic"))), "comment": txt(p.get("comment"), 31),
                **{k: num(p.get(k)) for k in ("lots", "open", "sl", "tp", "profit", "opened")}} for p in (j.get("positions") or [])[:100] if isinstance(p, dict)]
        syms = {}
        for k, v in list((j.get("symbols") or {}).items())[:140]:
            if isinstance(v, dict) and 0 < num(v.get("bid")) <= num(v.get("ask")): syms[txt(k, 20)] = {"bid": num(v["bid"]), "ask": num(v["ask"])}
        bots = {}
        for k in ("gold", "sar"):
            x = (j.get("bots") or {}).get(k)
            if isinstance(x, dict):
                beat = num(x.get("heartbeat"))
                bots[k] = {"name": BOTS[k], "state": txt(x.get("state"), 24), "why": txt(x.get("why"), 60), "trend": txt(x.get("trend"), 8), "paused": x.get("paused") is True, "fresh": abs(now - beat) < 120,
                           **{q: num(x.get(q)) for q in ("pnl_today", "pnl_week", "pnl_30d", "trades_30d", "wins_30d", "profit_factor", "open_positions")}}
        offered = None
        if isinstance(j.get("offered"), list):
            offered = [txt(s, 20) for s in j.get("offered")[:140] if txt(s, 20)]
        unmatched = None
        if isinstance(j.get("unmatched"), list):
            unmatched = [txt(s, 20) for s in j.get("unmatched")[:140] if txt(s, 20)]
        self.bridge = {"at": now, "demo": j.get("demo") is True, "algo": j.get("algo") is True, "currency": txt(j.get("currency"), 5), "server": txt(j.get("server")), "login_tail": txt(j.get("login_tail"), 4), "login_hash": txt(j.get("login_hash"), 32), "hedging": j.get("hedging") is not False, "trail": j.get("trail") is True, "stop_latched": j.get("stop_latched") is True,
                       "week_stop_latched": j.get("week_stop_latched") is True,
                       "balance": num(j.get("balance")), "equity": num(j.get("equity")), "day_start": num(j.get("day_start")), "week_start": num(j.get("week_start")), "positions": pos, "symbols": syms, "offered": offered, "unmatched": unmatched, "bots": bots}
        LV.note_tickets(self, now)
        self._note_price_gap(syms, now)
        self.shares.quotes({k: v for k, v in syms.items() if k not in self.src.markets}, now)
        import go_live
        open_ids = {i["id"] for i in B.ideas(self.S.db, "account=? AND state='FILLED'", (B.account_of(self.bridge),))}
        for r in (j.get("results") or [])[:20]:
            if isinstance(r, dict) and B.order_result(self.S.db, r, self.bridge):
                i = B.ideas(self.S.db, "id=?", (str(r.get("id"))[:20],))
                if i:
                    B.note(self.S.db, "order", f"{i[0]['sym']} {i[0]['side']} " + ("placed in MT5" if r.get("ok") is True else "refused by MT5: " + txt(r.get("msg"), 120)), now)
                    if r.get("ok") is True:
                        go_live.note_trade(f"MT5 FILL {i[0]['sym']} {i[0]['side']}", i[0].get("setup") or i[0]["sym"], "trade")
        history.store_deals(self.S.db, self.bridge, j.get("deals"), num(j.get("clock")), now)
        B.settle_filled(self.S.db, self.bridge, now)
        still = {i["id"] for i in B.ideas(self.S.db, "account=? AND state='FILLED'", (B.account_of(self.bridge),))}
        for iid in open_ids - still:
            got = B.ideas(self.S.db, "id=?", (iid,))
            if got:
                go_live.note_trade(f"MT5 CLOSE {got[0]['sym']} {got[0]['side']}", got[0].get("reason") or "position closed", "trade")
        acks = {str(a)[:20] for a in (j.get("acks") or [])[:50]}
        self.cmds = [c for c in self.cmds if c["id"] not in acks and now - c["t"] < 600]
        want = ["XAUUSD"] + [c["sym"] for c in (self.state or {}).get("cards", [])] + [i["sym"] for i in B.ideas(self.S.db, B.ACTIVE)]
        lines = ["OK|1"] + [f"WATCH|{s}|{ALIASES.get(s, '')}" for s in dict.fromkeys(want)][:60]
        lines += [f"WATCH|{s}|" for s in self.shares.watch() if s not in self.src.markets]                       # share spreads, for the paper costs
        lines += [f"NAME|{s}|{ALIASES.get(s, '')}" for s in self.src.markets if s not in want]          # so any open trade can be recognised
        if not self.paused and not go_live.blocked(self.S): lines += B.take_orders(self.S.db, now, self.context(now), lambda i: self.recheck(i, now))
        lines += [f"CMD|{c['id']}|{c['bot']}|{c['cmd']}" for c in self.cmds]                             # repeated until MT5 says it is done
        return "\n".join(lines) + "\n"


async def _limited_body(req,limit):
    """Bound memory before accumulating untrusted chunked request data."""
    raw=bytearray()
    async for chunk in req.stream():
        if len(raw)+len(chunk)>limit: raise HTTPException(413,"Too large")
        raw.extend(chunk)
    return raw

async def _body(req,limit,*,require_json=True):
    if require_json and not req.headers.get("content-type","").lower().startswith("application/json"):
        raise HTTPException(415,"JSON required")
    raw=await _limited_body(req,limit)
    # Preserve MT5's trailing NUL compatibility; reject non-object payloads.
    try:j=json.loads(raw.decode("utf-8","replace").rstrip("\x00"))
    except (ValueError,RecursionError):raise HTTPException(400,"Invalid JSON")
    if not isinstance(j,dict):raise HTTPException(400,"Invalid JSON")
    return j


def install(S):
    app, sc = S.app, Scanner(S)
    S.SCANNER = sc
    no_store = {"Cache-Control": "no-store"}

    async def owner(req, size=2048):
        guard(req); return await _body(req, size)

    def guard(req):
        """Same protection as the alerts page: private sign-in cookie, our own origin, a header other sites cannot send."""
        from broker_access import valid_origin
        if not S.broker_authorized(req): raise HTTPException(401, "Sign in first")
        origin = req.headers.get("origin")
        if (origin and origin != "null" and not valid_origin(origin)) or req.headers.get("x-hazway-request") != "1" or req.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
            raise HTTPException(403, "Open the scanner directly")

    @app.get("/scanner", response_class=HTMLResponse)
    @app.get("/scanner/", response_class=HTMLResponse)
    def scanner_page(): return sc.page()

    @app.get("/scanner-file/{name}")
    def scanner_file(name: str, request: Request):
        if name not in PAGE_FILES: raise HTTPException(404, "Not found")
        data, _, small = page_file(S.HERE, name)
        head = {"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff", "Vary": "Accept-Encoding"}
        if small and "gzip" in request.headers.get("accept-encoding", ""): return Response(small, media_type=PAGE_FILES[name], headers={**head, "Content-Encoding": "gzip"})
        return Response(data, media_type=PAGE_FILES[name], headers=head)

    def scanner_role(request: Request):
        return collab.role(S.broker_authorized(request), request.cookies.get(collab.COOKIE), S.db)

    @app.get("/api/scanner/state")
    def scanner_state(request: Request):
        role = scanner_role(request)
        return JSONResponse(sc.view(role == "owner", role=role), headers=no_store)

    @app.get("/api/scanner/voice-check")
    def scanner_voice_check():
        # Fixed synthetic canary report, not a public transcription endpoint.
        return JSONResponse(voice_probe.REPORT, headers=no_store)

    @app.get("/api/scanner/model-check")
    def scanner_model_check():
        return JSONResponse(model_probe.REPORT, headers=no_store)

    @app.get("/api/scanner/live")
    def scanner_live(request: Request):
        role = scanner_role(request)
        return JSONResponse(LV.snapshot(sc, role == "owner", time.time(), role), headers=no_store)

    @app.post("/api/scanner/paper-action")
    async def scanner_paper_action(request: Request):
        data=await owner(request)
        try:
            trade_id=data["trade_id"]
            if type(trade_id) is not int or trade_id<1: raise ValueError("Invalid paper trade")
            action=data.get("action")
            if action not in ("target","close","partials","partials_be") or data.get("confirm") is not True: raise ValueError("Explicit paper confirmation required")
            target=float(data["target"]) if action=="target" else None
            with sc.paper_lock:
                result=B.manual_paper(S.db,sc.src.markets,time.time(),trade_id,action,target)
            return JSONResponse(result,headers=no_store)
        except (KeyError,TypeError,ValueError,OverflowError) as exc: raise HTTPException(409,str(exc))

    @app.get("/scanner/join", response_class=HTMLResponse)
    def scanner_join_page():
        return HTMLResponse("""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Watch Hazway</title></head><body style="background:#101114;color:#f2f2f2;font:16px system-ui;padding:24px;max-width:420px;margin:auto"><h1>Watch the scanner</h1><p>Enter the invite code. You can see live signals and the risk panel. You cannot approve trades or switch strategies.</p><form method="post"><label for="code">Invite code</label><input id="code" name="code" required autocomplete="one-time-code" style="display:block;width:100%;box-sizing:border-box;padding:12px;margin:12px 0"><button style="padding:12px 16px">Join</button></form></body></html>""", headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"})

    @app.post("/scanner/join")
    async def scanner_join(request: Request):
        from broker_access import valid_origin
        from fastapi.responses import RedirectResponse
        origin = request.headers.get("origin")
        if origin and origin != "null" and not valid_origin(origin): raise HTTPException(403, "Open the scanner directly")
        body=await _limited_body(request,2048)
        from urllib.parse import parse_qs
        code = (parse_qs(body.decode("utf-8", "replace")).get("code") or [""])[0]
        got = collab.accept(S.db, code)
        if not got: raise HTTPException(403, "That invite is not valid")
        B.note(S.db, "collab", "joined as " + got["label"])
        out = RedirectResponse("/scanner", status_code=303)
        out.set_cookie(collab.COOKIE, got["token"], max_age=collab.SESSION_TTL, httponly=True, samesite="strict", secure=request.url.scheme == "https")
        return out

    @app.post("/api/scanner/collab/invite")
    async def scanner_collab_invite(request: Request):
        j = await owner(request)
        got = collab.invite(sc.S.db, j.get("label"))
        B.note(sc.S.db, "collab", "invite for " + got["label"])
        return JSONResponse({"ok": True, "message": "Invite created. Code " + got["code"] + " — shown once.", **got}, headers=no_store)

    @app.post("/api/scanner/collab/revoke")
    async def scanner_collab_revoke(request: Request):
        j = await owner(request)
        ok = collab.revoke(sc.S.db, j.get("id") or 0)
        if ok: B.note(sc.S.db, "collab", "watcher signed out")
        return JSONResponse({"ok": ok, "message": "Watcher signed out." if ok else "That watcher was not found."}, headers=no_store)

    @app.get("/api/scanner/history")
    def scanner_history(request: Request, source: str = "backtest"):
        if source not in ("backtest", "paper", "mt5", "check"): raise HTTPException(400, "Unknown source")
        if source != "backtest" and not S.broker_authorized(request): raise HTTPException(401, "Sign in first")
        if source == "check": return JSONResponse(history.check(S.db, sc.expected()), headers=no_store)
        got = history.get(S.db, source)
        if source == 'mt5': got = {**got, 'gbp_fx': gbp_display.rate(sc, got.get('currency'), time.time())}
        if not S.broker_authorized(request):
            got = {**got, "trades": [t[:5] + [None, None] + t[7:] for t in got["trades"]]}
        return JSONResponse(got, headers=no_store)

    xmap = xaumap.Map(lambda: sc.src.oanda_cfg())

    @app.get("/api/scanner/xaumap")
    async def scanner_xaumap(request: Request, tf: int = 5):
        """The owner's own TradingView indicator, for the gold chart. Drawn only: no trade ever reads it."""
        if not S.broker_authorized(request): raise HTTPException(401, "Sign in first")
        got = await xmap.view(tf)
        if not got: raise HTTPException(503, "Gold candles are not available right now")
        return JSONResponse(got, headers=no_store)

    @app.get("/api/scanner/chart")
    def scanner_chart(request: Request, sym: str = "", tf: int = 60):
        if not S.broker_authorized(request): raise HTTPException(401, "Sign in first")
        got = next((b.chart(sym.upper()[:10]) for b in (sc.shares, *sc.abroad.values()) if sym.upper()[:10] in b.data), None) if sym.upper()[:12] not in sc.src.markets else chart.build(sc, re.sub(r"[^A-Z0-9]", "", sym.upper())[:12], tf, time.time())
        if not got: raise HTTPException(404, "No candles for that market")
        return JSONResponse(got, headers=no_store)

    @app.get("/api/scanner/shares")
    def scanner_shares(request: Request, region: str = "US"):
        if not S.broker_authorized(request): raise HTTPException(401, "Sign in first")
        return JSONResponse({**sc.abroad.get(region, sc.shares).view(), "regions": [b.short() for b in (sc.shares, *sc.abroad.values())]}, headers=no_store)

    @app.get("/api/scanner/gold-review")
    def scanner_gold_review(request: Request):
        if not S.broker_authorized(request): raise HTTPException(401, "Sign in first")
        return JSONResponse({"health":getattr(sc, "gold_health", sc.gold_status),
                             "entries": B.rows(S.db, """SELECT t,text FROM scanner_log
                                  WHERE kind='paper' AND (text LIKE 'XAUUSD BUY opened on paper:%'
                                                       OR text LIKE 'XAUUSD SELL opened on paper:%')
                                  ORDER BY t DESC LIMIT 100"""),
                             "observations": B.rows(S.db, "SELECT * FROM gold_review ORDER BY at DESC LIMIT 100"),
                             "entry_research": G.entry_research_view(S.db),
                             "score_research": gold_score_research.view(S.db, B.rules()["proof_trades"])},
                            headers=no_store)

    @app.get("/api/scanner/gold")
    def scanner_gold(request: Request):
        if not S.broker_authorized(request): raise HTTPException(401, "Sign in first")
        return JSONResponse(chart.gold(sc, time.time()), headers=no_store)

    @app.get("/api/scanner/replay")
    def scanner_replay(request: Request, date: str = ""):
        if not S.broker_authorized(request): raise HTTPException(401, "Sign in first")
        body = gzip.compress(sc.replays.status(replay.day_of(date)), 5)
        return Response(body, media_type="application/json", headers={**no_store, "Content-Encoding": "gzip"})

    @app.post("/api/scanner/replay")
    async def scanner_replay_start(request: Request):
        ok, msg = sc.replays.start(replay.day_of((await owner(request)).get("date")))
        return JSONResponse({"ok": ok, "message": msg}, headers=no_store)

    asker = sc.asker = ask.Asker(sc)

    @app.post("/api/scanner/ask")
    async def scanner_ask(request: Request):
        j = await owner(request, 12288); return JSONResponse(await asker.ask(j.get("q"), j.get("past"), chart=j.get("chart"), voice=j.get("voice") is True), headers=no_store)

    @app.post("/api/scanner/ask/script")
    async def scanner_script(request: Request):
        j = await owner(request, 70000); return JSONResponse(await asker.script(j.get("task"), j.get("name"), j.get("code"), j.get("error")), headers=no_store)

    @app.post("/api/scanner/ask/chart")
    async def scanner_chart(request: Request):
        j = await owner(request, 4096); return JSONResponse(await asker.chart(j.get("q"), j.get("context")), headers=no_store)

    @app.post("/api/scanner/ask/voice")
    async def scanner_voice(request: Request):
        guard(request); sound = bytearray()
        async for part in request.stream():
            sound += part
            if len(sound) > 1_500_000: raise HTTPException(413, "Too long")
        return JSONResponse(await asker.hear(bytes(sound), request.headers.get("content-type"), quality_mode=request.headers.get("x-hazway-voice-quality")=="2"), headers=no_store)

    @app.post("/api/scanner/alert")
    async def scanner_alert(request: Request):
        j = await owner(request)
        if j.get("answer") not in ("yes", "no"): raise HTTPException(400, "Answer yes or no")
        sym, side = re.sub(r"[^A-Z0-9]", "", str(j.get("sym") or "").upper())[:12], "SELL" if j.get("side") == "SELL" else "BUY"
        ok, msg = sc.alert(sym, side, j["answer"] == "yes", "web")
        return JSONResponse({"ok": ok, "message": msg}, headers=no_store)

    @app.post("/api/scanner/styles")
    async def scanner_styles(request: Request):
        j = await owner(request)
        ok, msg = desk.set_style(sc.S.db, str(j.get("key") or "")[:80], j.get("on") is True)
        return JSONResponse({"ok": ok, "message": msg}, headers=no_store)

    def page_guard(req):
        """Jarvis speech is for this page only. Sign-in is not required, so the neural voice works signed out."""
        from broker_access import valid_origin
        origin = req.headers.get("origin")
        from urllib.parse import urlsplit
        try:
            parts=urlsplit(origin or "")
            local=parts.scheme in ("http","https") and parts.hostname in ("localhost","127.0.0.1","::1") and not parts.username and not parts.password and not parts.path and not parts.query and not parts.fragment
        except ValueError:local=False
        if (origin and origin != "null" and not valid_origin(origin) and not local) or req.headers.get("x-hazway-request") != "1" or req.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
            raise HTTPException(403, "Open the scanner directly")

    async def jarvis_tts_body(request: Request):
        page_guard(request)
        ip = (request.client.host if request.client else "") or "local"
        if not jarvis.allow_tts(ip): raise HTTPException(429, "Too many voice requests")
        text, voice = "", None
        if request.method == "GET":
            text, voice = request.query_params.get("text") or "", request.query_params.get("voice")
        else:
            j=await _body(request,8192,require_json=False)
            text,voice=str(j.get("text") or ""),j.get("voice")
        text = str(text).strip()[:400]
        if not text: raise HTTPException(400, "Nothing to say")
        try: audio = await jarvis.speak_mp3(text, voice)
        except Exception: raise HTTPException(503, "Voice is unavailable")
        return Response(audio, media_type="audio/mpeg", headers={**no_store, "X-Jarvis-Voice": jarvis.tts_voice(voice), "X-Jarvis-Provider": jarvis.tts_provider()})

    @app.get("/api/scanner/jarvis/tts")
    async def scanner_jarvis_tts_get(request: Request):
        return await jarvis_tts_body(request)

    @app.post("/api/scanner/jarvis/tts")
    async def scanner_jarvis_tts_post(request: Request):
        return await jarvis_tts_body(request)

    @app.post("/api/scanner/jarvis/ask")
    async def scanner_jarvis_ask(request: Request):
        """Answer a spoken Jarvis question from live Hazway state. Read only."""
        page_guard(request)
        j=await _body(request,65536,require_json=False)
        role = scanner_role(request)
        got = await jarvis_brain.ask(
            sc, role, (j or {}).get("question") or (j or {}).get("q"),
            past=(j or {}).get("past"),
            active_view=(j or {}).get("active_view"),
            active_symbol=(j or {}).get("active_symbol"),
            active_timeframe=(j or {}).get("active_timeframe"),
        )
        return JSONResponse({"ok": True, "answer": got.get("answer") or "", "action": got.get("action")}, headers=no_store)

    @app.post("/api/scanner/jarvis")
    async def scanner_jarvis(request: Request):
        """Parse a Jarvis phrase and return a safe UI plan plus a live spoken summary. Read only."""
        guard(request)
        j=await _body(request,8192,require_json=False)
        q = str(j.get("q") or "")[:400]
        role = scanner_role(request)
        state = sc.view(role == "owner", role=role)
        symbols = [m["s"] for m in state.get("markets") or []]
        intent = jarvis.parse(q, symbols)
        say = jarvis.snapshot(state, intent) if intent.get("do") in ("news", "trades", "status") else intent.get("say")
        return JSONResponse({"ok": True, "intent": intent, "say": say or intent.get("say") or ""}, headers=no_store)

    @app.post("/api/scanner/command")
    async def scanner_command(request: Request):
        j = await owner(request)
        got = desk.command(j.get("q"))
        if not got: return JSONResponse({"ok": False, "message": "That phrase is not a desk command."}, headers=no_store)
        if got["do"] == "pause": sc.set_paused(True); desk.audit(sc.S.db, "owner", "command", "pause", detail=str(j.get("q"))[:120]); msg = "Scanner paused: no new ideas will reach MT5."
        elif got["do"] == "resume": sc.set_paused(False); desk.audit(sc.S.db, "owner", "command", "resume", detail=str(j.get("q"))[:120]); msg = "Scanner running."
        elif got["do"] == "auto_off": sc.set_auto(False); desk.audit(sc.S.db, "owner", "command", "auto off", detail=str(j.get("q"))[:120]); msg = "Auto is off. Ideas wait for your yes."
        elif got["do"] == "auto_on": sc.set_auto(True); desk.audit(sc.S.db, "owner", "command", "auto on", detail=str(j.get("q"))[:120]); msg = "Auto is on. Ideas that pass every check go to MT5 by themselves."
        else: msg = got["say"]
        return JSONResponse({"ok": True, "message": msg, "go": got.get("go"), "say": got["say"]}, headers=no_store)

    @app.post("/api/scanner/memory")
    async def scanner_memory(request: Request):
        j = await owner(request, 8192)
        return JSONResponse({"ok": True, "past": desk.memory_set(sc.S.db, j.get("past"))}, headers=no_store)

    @app.post("/api/scanner/decide")
    async def scanner_decide(request: Request):
        j = await owner(request)
        if j.get("answer") not in ("yes", "no"): raise HTTPException(400, "Answer yes or no")
        ok, msg = sc.decide(str(j.get("id"))[:20], j["answer"] == "yes", "web")
        return JSONResponse({"ok": ok, "message": msg}, headers=no_store)

    @app.post("/api/scanner/control")
    async def scanner_control(request: Request):
        j = await owner(request); bot, cmd = j.get("bot"), j.get("cmd")
        import go_live
        if go_live.blocked(S) and cmd in ("resume", "on"):
            return {"ok": False, "message": "Kill switch is on. Turn it off first."}
        if bot == "scanner" and cmd in ("pause", "resume"):
            sc.set_paused(cmd == "pause"); desk.audit(sc.S.db, "owner", "control", cmd); return {"ok": True, "message": "Scanner paused: no new ideas will reach MT5." if sc.paused else "Scanner running."}
        if bot == "gold" and cmd in ("focus", "all"):
            sc.set_gold_mode(cmd == "focus"); desk.audit(sc.S.db, "owner", "control", "gold mode " + cmd); return {"ok": True, "message": "Gold mode is on. Only XAUUSD is shown and traded." if sc.gold_mode else "Gold mode is off. Every market is back."}
        if bot == "auto" and cmd in ("on", "off"):
            sc.set_auto(cmd == "on"); desk.audit(sc.S.db, "owner", "control", "auto " + cmd); return {"ok": True, "message": "Auto is on. Ideas that pass every check go to MT5 by themselves." if sc.auto else "Auto is off. Ideas wait for your yes."}
        if bot in BOTS and cmd in ("pause", "resume", "kill"):
            if not sc.live_bridge(time.time()): return {"ok": False, "message": "MT5 isn't connected, so the command can't be delivered."}
            sc.cmds = [c for c in sc.cmds if c["bot"] != bot or c["cmd"] == "kill"] + [{"id": secrets.token_hex(5), "t": time.time(), "bot": bot, "cmd": cmd}]
            return {"ok": True, "message": f"{BOTS[bot]}: {cmd} on its way. It repeats until MT5 confirms."}
        raise HTTPException(400, "Unknown command")

    @app.post("/api/scanner/kill")
    async def scanner_kill(request: Request):
        j = await owner(request)
        if not isinstance(j.get("on"), bool): raise HTTPException(400, "Say on or off")
        import go_live
        if j["on"]: go_live.kill(S, "Red button on the site", "you")
        else: go_live.resume(S, "you")
        desk.audit(sc.S.db, "owner", "kill switch", "on" if j["on"] else "off"); await go_live.flush(S)
        return JSONResponse({"ok": True, "on": go_live.blocked(S), "message": "Kill switch is on. No new trades." if j["on"] else "Kill switch is off. Auto stays off until you turn it on."}, headers=no_store)

    @app.post("/api/scanner/mt5/sync")
    async def scanner_mt5(request: Request):
        key, now = os.getenv("HAZWAY_MT5_TOKEN", ""), time.time()
        if len(key) < 24: raise HTTPException(503, "HAZWAY_MT5_TOKEN is not set on the server")
        if not hmac.compare_digest(request.headers.get("x-hazway-mt5", "").encode(), key.encode()):      # the right key is never locked out by someone else's wrong ones
            sc.bad_keys = [t for t in sc.bad_keys if now - t < 60][-100:] + [now]
            if len(sc.bad_keys) > 30: raise HTTPException(429, "Too many wrong keys")
            raise HTTPException(401, "Wrong key")
        out = sc.sync(await _body(request, 131072), now)
        import go_live
        await go_live.flush(S)
        return PlainTextResponse(out, headers=no_store)

    @app.on_event("startup")
    async def scanner_start():
        if os.getenv("SCANNER_ENABLED", "1") != "0":
            from .worker_supervisor import start as continuous_start
            enabled=lambda:os.getenv("SCANNER_ENABLED","1")!="0"
            continuous_start(S,"scanner_task",sc.loop,enabled)
            continuous_start(S,"gold_watch",sc.watch_gold,enabled)
            continuous_start(S,"scanner_mark_task",sc.mark_loop,enabled)
            continuous_start(S,"scanner_zone_task",sc.zone_loop,enabled)
        app.state.jarvis_tts_task = asyncio.create_task(jarvis.prewarm())
        app.state.voice_probe_task = asyncio.create_task(voice_probe.run())
        app.state.model_probe_task = asyncio.create_task(model_probe.run())
    return sc
