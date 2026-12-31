"""The one authoritative XAU/USD feed: OANDA's pricing stream and OANDA's own candles.

A cycle is only usable when the quote is fresh (<=15 s) and the closed one-minute history is complete for
the last hour and no more than 75 s behind. With nothing usable the desk makes no calls; it never borrows
another provider's price.
"""
import os
import time
from collections import deque

from agent_market_data import validated_snapshot, scheduled_closed
from strong_policy import closed_minutes, complete_fives

LABELS = {"oanda": "OANDA XAU_USD"}


def _closed(rows):
    return [x for x in rows or [] if x.get("complete") is True]


class FeedManager:
    def __init__(self, broker=None):
        self.broker = broker
        self.order = ["oanda"]
        self.active = None
        self.active_since = None
        self.events = deque(maxlen=50)
        self.reasons = {}
        self.failovers = 0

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
        else:
            return None, "unknown provider"
        quote = {"price": q["price"], "timestamp": q["timestamp"], "received_at": q["received_at"],
                 "seq": q.get("seq", 0), "status": "STREAMING", "streaming": True}
        got = validated_snapshot(label, quote, _closed(hist.get(1)), _closed(hist.get(1440)), now)
        if not got:
            rows=closed_minutes(_closed(hist.get(1)),now)
            recent=[b["time"] for b in rows[-60:]]
            observed=set(recent)
            missing=[t for t in range(recent[0],recent[-1]+60,60)
                     if t not in observed and not scheduled_closed(t,label)] if recent and recent[-1]-recent[0]<=4*86400 else []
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
        """Fresh quote from the named provider only."""
        now = time.time() if now is None else now
        if name != "oanda" or self.broker is None:
            return None
        snap = self.broker.snapshot(now)
        return dict(snap["quote"]) if snap["fresh"] and snap.get("quote") else None

    def bars(self, name, now=None):
        if name == "oanda" and self.broker is not None:
            return self.broker.snapshot(now)["bars"]
        return {}

    # ── selection ─────────────────────────────────────────────
    def select(self, now=None):
        now = time.time() if now is None else now
        chosen = None
        for name in self.order:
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
        else:
            self._switch(None, now, "configured provider unavailable")
        return chosen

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

    def status(self, now=None):
        now = time.time() if now is None else now
        return {"order": list(self.order), "active": self.active,
                "active_label": LABELS.get(self.active) if self.active != "oanda" or not self.broker
                else "OANDA " + str(getattr(self.broker, "environment", None) or "?") + " XAU_USD",
                "active_for_s": round(now - self.active_since) if self.active_since else None,
                "failovers": self.failovers, "providers": dict(self.reasons),
                "events": [dict(e) for e in list(self.events)[:15]]}


FEED = None


def init(broker):
    global FEED
    FEED = FeedManager(broker)
    return FEED
