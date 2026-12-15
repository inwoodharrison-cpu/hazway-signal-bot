"""One authoritative XAU/USD feed for the whole desk, with automatic failover.

Order (FEED_ORDER, default "oanda,dukascopy,twelve_data"):
  1. OANDA v20 pricing stream + OANDA candles (once the token authenticates)
  2. Dukascopy ticks + Dukascopy candles (free, keyless)
  3. Twelve Data REST + WebSocket (daily credit budget, used last)

Each cycle uses ONE provider for quote, minutes, five-minute and daily
history. Providers are never spliced. A provider is only usable when its quote
is fresh (<=15 s) and its closed one-minute history is complete for the last
hour and no more than 75 s behind, the same test the paper observer already
used. Twelve Data's REST path keeps its existing checks in agents.live_candles.
"""
import os
import time
from collections import deque

from agent_market_data import validated_snapshot, scheduled_closed
from strong_policy import closed_minutes, complete_fives

LABELS = {"oanda": "OANDA XAU_USD", "dukascopy": "Dukascopy spot XAU/USD",
          "twelve_data": "Twelve Data spot"}


def _closed(rows):
    return [x for x in rows or [] if x.get("complete") is True]


class FeedManager:
    def __init__(self, broker=None, dukas=None):
        self.broker = broker
        self.dukas = dukas
        self.order = [p.strip() for p in os.getenv("FEED_ORDER", "oanda,dukascopy,twelve_data").split(",")
                      if p.strip() in LABELS] or ["oanda", "dukascopy", "twelve_data"]
        self.active = None
        self.active_since = None
        self.events = deque(maxlen=50)
        self.reasons = {}
        self.failovers = 0
        self.td_blocked_until = 0
        self.td_block_reason = None

    # ── provider adapters ──────────────────────────────────────
    def _provider(self, name, now):
        if name == "oanda":
            b = self.broker
            if b is None:
                return None, "not configured"
            snap = b.snapshot(now)
            if not getattr(b, "environment", None):
                return None, snap.get("auth_hint") or snap.get("state") or "not authenticated"
            if not snap["fresh"]:
                return None, "quote not fresh (" + str(snap.get("state")) + ")"
            q = snap["quote"]; hist = b.history
            label = "OANDA " + b.environment + " XAU_USD"
        elif name == "dukascopy":
            d = self.dukas
            if d is None:
                return None, "not configured"
            snap = d.snapshot(now)
            if not snap["fresh"]:
                return None, "quote not fresh (" + str(snap.get("state")) + ")"
            q = snap["quote"]; hist = d.history; label = LABELS["dukascopy"]
        else:
            return None, "handled by Twelve Data REST path"
        quote = {"price": q["price"], "timestamp": q["timestamp"], "received_at": q["received_at"],
                 "seq": q.get("seq", 0), "status": "STREAMING", "streaming": True}
        got = validated_snapshot(label, quote, _closed(hist.get(1)), _closed(hist.get(1440)), now)
        if not got:
            rows=closed_minutes(_closed(hist.get(1)),now)
            recent=[b["time"] for b in rows[-60:]]
            missing=[t for t in range(recent[0],recent[-1]+60,60)
                     if t not in set(recent) and not scheduled_closed(t,label)] if recent and recent[-1]-recent[0]<=4*86400 else []
            detail={"provider":name,"closed_counts":{str(tf):len(_closed(v)) for tf,v in hist.items()},
                    "valid_minutes":len(rows),"complete_fives":len(complete_fives(rows)),
                    "last_close_age_s":round(now-rows[-1]["time"]-60,2) if rows else None,
                    "missing_open_minutes":len(missing),"first_missing":missing[0] if missing else None}
            if now-getattr(self,"_diagnostic_at_"+name,0)>=30:
                setattr(self,"_diagnostic_at_"+name,now)
                print("HAZWAY_FEED_HISTORY_REJECT",detail,flush=True)
            return None, "closed one-minute history incomplete or behind"
        got["provider"] = name
        got["fives_long"] = [{k: x[k] for k in ("time", "open", "high", "low", "close")}
                             for x in _closed(hist.get(5))]
        got["daily"] = [{k: x[k] for k in ("time", "open", "high", "low", "close")} for x in got["daily"]]
        return got, None

    def quote(self, name, now=None):
        """Fresh quote from one named provider only (never another provider's)."""
        now = time.time() if now is None else now
        src = self.broker if name == "oanda" else self.dukas if name == "dukascopy" else None
        if src is None:
            return None
        snap = src.snapshot(now)
        return dict(snap["quote"]) if snap["fresh"] and snap.get("quote") else None

    def bars(self, name, now=None):
        if name == "oanda" and self.broker is not None:
            return self.broker.snapshot(now)["bars"]
        if name == "dukascopy" and self.dukas is not None:
            return self.dukas.forming_bars(now)
        return {}

    # ── selection ─────────────────────────────────────────────
    def select(self, now=None):
        now = time.time() if now is None else now
        chosen = None
        for name in self.order:
            if name == "twelve_data":
                continue
            snap, why = self._provider(name, now)
            if snap and chosen is None:
                chosen = snap
                self.reasons[name] = "in use"
            elif snap:
                self.reasons[name] = "healthy standby"
            else:
                self.reasons[name] = why
        if chosen:
            self._switch(chosen["provider"], now, None)
        elif "twelve_data" not in self.order:
            self._switch(None, now, "configured provider unavailable")
        return chosen

    def note_twelve_data(self, ok, why=None, now=None):
        now = time.time() if now is None else now
        self.reasons["twelve_data"] = "in use" if ok else (why or "unavailable")
        self._switch("twelve_data" if ok else None, now, why)

    def _switch(self, name, now, why):
        if name == self.active:
            return
        prev = self.active
        self.active, self.active_since = name, now
        if prev is not None:
            self.failovers += 1
        detail = {k: v for k, v in self.reasons.items() if k != name}
        self.events.appendleft({"at": now, "from": prev, "to": name,
                                "reason": (detail.get(prev) if prev else None) or why or "start"})
        print("HAZWAY_FEED_FAILOVER", {"from": prev, "to": name}, flush=True)

    # ── Twelve Data credit governor ────────────────────────────
    def td_allowed(self, now=None):
        now = time.time() if now is None else now
        return "twelve_data" in self.order and now >= self.td_blocked_until

    def td_refused(self, message, now=None):
        """Stop hammering Twelve Data after it refuses; daily credits reset 00:00 UTC."""
        now = time.time() if now is None else now
        m = (message or "").lower()
        if "run out of api credits for the day" in m or "daily" in m and "credit" in m:
            self.td_blocked_until = (int(now) // 86400 + 1) * 86400 + 60
            self.td_block_reason = "daily credits used up; resets 00:00 UTC"
        elif "credit" in m or "too many" in m or "limit" in m:
            self.td_blocked_until = now + 65
            self.td_block_reason = "per-minute limit; retry in 65 s"

    def status(self, now=None):
        now = time.time() if now is None else now
        return {"order": list(self.order), "active": self.active,
                "active_label": LABELS.get(self.active) if self.active != "oanda" or not self.broker
                else "OANDA " + str(getattr(self.broker, "environment", None) or "?") + " XAU_USD",
                "active_for_s": round(now - self.active_since) if self.active_since else None,
                "failovers": self.failovers, "providers": dict(self.reasons),
                "twelve_data_blocked_for_s": max(0, round(self.td_blocked_until - now)),
                "twelve_data_block_reason": self.td_block_reason if self.td_blocked_until > now else None,
                "events": [dict(e) for e in list(self.events)[:15]]}


FEED = None


def init(broker, dukas):
    global FEED
    FEED = FeedManager(broker, dukas)
    return FEED
