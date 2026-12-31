"""Tells the owner, in private Telegram messages, when something breaks and how the day went. Each problem is sent once, then once more when it is fixed."""
import datetime as dt
import json
import math
from zoneinfo import ZoneInfo

from . import book as B

UK = ZoneInfo("Europe/London")
MT5_QUIET, PRICE_QUIET, SCAN_QUIET, SUMMARY_HOUR = 5 * 60, 10 * 60, 10 * 60, 21


class Watch:
    def __init__(self, sc, now):
        self.sc, self.db, self.start = sc, sc.S.db, now
        with self.db() as con: r = con.execute("SELECT v FROM settings WHERE k='scanner_alerts'").fetchone()
        try: self.st = json.loads(r[0]) if r else {}
        except ValueError: self.st = {}
        self.prices_ok = self.scan_ok = now

    def save(self):
        with self.db() as con: con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('scanner_alerts',?)", (json.dumps(self.st),))

    def flip(self, key, bad, broken, fixed):
        """A message only when something changes, and it survives a server restart, so nothing is sent twice."""
        if bad == bool(self.st.get(key)): return []
        self.st[key] = bad; return [broken if bad else fixed] if bad or fixed else []

    def check(self, now, scanned=True):
        sc, out, before = self.sc, [], json.dumps(self.st)
        b, day = sc.bridge, dt.datetime.fromtimestamp(now, UK)
        known = b or B.rows(self.db, "SELECT 1 FROM settings WHERE k='scanner_mt5_account'")
        if known:
            quiet = now - (b["at"] if b else self.start)
            if quiet > MT5_QUIET or (b and quiet <= B.BRIDGE_FRESH):
                out += self.flip("mt5", quiet > MT5_QUIET, "⚠️ <b>MT5 has disconnected.</b> No new trades can be placed. Open trades keep their stop and target at the broker, but time limits and moving stops wait for it. Check the PC is on and MT5 is open.", "✅ MT5 is connected again.")
        gold=bool(getattr(sc,"gold_mode",False))
        if gold:
            from agent_market_data import scheduled_closed
            from .sources import quote_live
            opened=not scheduled_closed(now,"oanda")
            m=sc.src.markets.get("XAUUSD")
            q=getattr(m,"quote",None)
            feed=getattr(m,"source",None)=="oanda" and bool(q and q.get("streaming")) and quote_live(q,now,300)
            if not opened:
                # Scheduled closure is neither an outage nor proof of recovery.
                self.prices_ok=self.scan_ok=now
                # Clear old open-market alerts silently; a fresh outage on
                # reopening requires another real grace interval.
                self.st.pop("prices",None);self.st.pop("scan",None)
            else:
                if feed:self.prices_ok=now
                out+=self.flip("prices",now-self.prices_ok>PRICE_QUIET,"⚠️ <b>Live Gold prices have stopped.</b> OANDA stream unavailable; entries need fresh price evidence.","✅ Live Gold prices are back.")
                if scanned:self.scan_ok=now
                out+=self.flip("scan",now-self.scan_ok>SCAN_QUIET,"⚠️ <b>The scanner has stopped working.</b> It keeps retrying by itself.","✅ The scanner is working again.")
        else:
            # Keep the multi-market desk's weekend behaviour, but never accept
            # a future provider timestamp or mask stale price with receive time.
            def recent(m):
                try:
                    q=m.quote or {};ts=float(q["ts"])
                    return math.isfinite(ts) and -3<=now-ts<300
                except (AttributeError,KeyError,TypeError,ValueError,OverflowError):return False
            fresh={src:sum(recent(m) for m in sc.src.markets.values() if m.source==src) for src in ("oanda","kraken")}
            st=sc.src.status;feed=fresh["kraken"]>0 and str(st.get("oanda","")).startswith(("live","not connected"))
            if feed:self.prices_ok=now
            out+=self.flip("prices",now-self.prices_ok>PRICE_QUIET,"⚠️ <b>Live prices have stopped.</b> New trades on those markets are blocked until they return.","✅ Live prices are back.")
            if scanned:self.scan_ok=now
            out+=self.flip("scan",now-self.scan_ok>SCAN_QUIET,"⚠️ <b>The scanner has stopped working.</b> It keeps retrying by itself.","✅ The scanner is working again.")
        if b and now - b["at"] <= B.BRIDGE_FRESH:
            base = b.get("day_start") or 0; lost = (b["equity"] - base) / base * 100 if base > 0 else 0
            if (b.get("stop_latched") or lost <= -B.rules()["daily_stop_pct"]) and self.st.get("stop") != str(day.date()):
                self.st["stop"] = str(day.date()); out.append(f"🛑 <b>Daily loss limit reached</b> ({lost:+.1f}% today). Kill switch is on. Resume with /resume or the kill page.")
        for i in B.ideas(self.db, "state='CHECK'"):
            if i["id"] not in self.st.get("asked", []):
                self.st["asked"] = (self.st.get("asked", []) + [i["id"]])[-50:]; out.append(f"⚠️ <b>{i['sym']} {i['side']}: MT5 never confirmed this order.</b> Check MT5 to see if it opened.")
        if day.hour >= SUMMARY_HOUR and self.st.get("summary") != str(day.date()):
            self.st["summary"] = str(day.date()); out.append(self.summary(now, day))
        if json.dumps(self.st) != before: self.save()
        return out

    def summary(self, now, day):
        t0 = day.replace(hour=0, minute=0, second=0, microsecond=0).timestamp(); b = self.sc.bridge
        closed=B.rows(self.db,"SELECT sym,r FROM scanner_paper WHERE status!='OPEN' AND closed>=? ORDER BY r DESC",(t0,))
        done=[x for x in closed if type(x["r"]) in (int,float) and math.isfinite(x["r"])]
        live=B.rows(self.db,"SELECT * FROM scanner_paper WHERE status='OPEN'")
        sent = B.rows(self.db, "SELECT COUNT(*) n FROM scanner_ideas WHERE sent>=? AND state IN ('FILLED','CLOSED')", (t0,))[0]["n"]
        out = [f"📊 <b>Hazway Auto, {day.strftime('%A %-d %B')}</b>"]
        out.append(f"Paper: {sum(x['r'] for x in done):+.2f}R from {len(done)} closed ({sum(x['r'] > 0 for x in done)} won). Best {done[0]['sym']} {done[0]['r']:+.2f}R, worst {done[-1]['sym']} {done[-1]['r']:+.2f}R." if done else "Paper: no resolved returns recorded today.")
        if len(closed)>len(done):out.append(f"Closed paper rows with unknown return: {len(closed)-len(done)} (excluded).")
        if live:
            from .paper_display import projection
            vals=[]
            for x in live:
                market=self.sc.src.markets.get(x["sym"])
                if projection(x,market,now,False)["mark_status"]=="recorded":vals.append(x["live_r"])
            out.append(f"Still open on paper: {len(live)} · {len(vals)} fresh marks"+(f", {sum(vals):+.2f}R on fresh marks" if vals else "")+
                       (f" · {len(live)-len(vals)} stale/unknown marks excluded" if len(vals)<len(live) else "")+".")
        if b and now - b["at"] <= MT5_QUIET and b.get("day_start"):
            from .gbp_display import rate,amount
            fx=rate(self.sc,b.get("currency"),now)
            pnl=amount(b["equity"]-b["day_start"],fx)
            value=(f"{'estimated ' if fx.get('estimated') else ''}{'+' if pnl>=0 else '-'}£{abs(pnl):.2f}" if pnl is not None else "GBP amount unavailable (no verified conversion)")
            out.append(f"MT5 {'demo' if b['demo'] else 'real'} account: {value} today, all bots together. Scanner trades placed: {sent}.")
        else: out.append("MT5: not connected.")
        bad = [n for k, n in (("prices", "prices"), ("scan", "the scanner")) if self.st.get(k)]
        if bad: out.append("Needs a look: " + " and ".join(bad) + ".")
        return "\n".join(out)
