"""Owner-only, read-only MT5 position projection for HazView.

No orders are prepared or sent. A disconnected connector is unknown, not flat.
Paper positions stay on their separate paper ledger.
"""
import math
from . import book as B
from . import gbp_display


def _num(x, *, positive=False):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        return None
    if positive and x <= 0:
        return None
    return float(x)


def snapshot(sc, sym, now, private):
    if not private:
        return {"state": "private", "positions": []}
    bridge = sc.live_bridge(now) if sc else None
    if not bridge:
        return {"state": "disconnected", "positions": []}
    at = _num(bridge.get("at"))
    if at is None or not 0 <= now-at <= B.BRIDGE_FRESH:
        return {"state": "disconnected", "positions": []}
    fx = gbp_display.rate(sc, bridge.get("currency"), now)
    positions = []
    demo = bridge.get("demo") is True
    for p in bridge.get("positions") or []:
        if p.get("sym") != sym or p.get("side") not in ("BUY", "SELL"):
            continue
        entry, lots = _num(p.get("open"), positive=True), _num(p.get("lots"), positive=True)
        ticket = str(p.get("ticket") or "")
        if not ticket or entry is None or lots is None:
            continue
        opened = _num(p.get("opened"), positive=True)
        if opened is None or not 1e9 < opened <= now:
            opened = None
        positions.append({
            "id": "mt5:" + ticket, "kind": "mt5", "side": p["side"],
            "status": "OPEN", "source": "MT5 DEMO" if demo else "MT5 LIVE",
            "setup": B.MAGIC.get(p.get("magic"), "Manual / other"),
            "entry": entry, "sl": _num(p.get("sl"), positive=True),
            "tp1": _num(p.get("tp"), positive=True), "opened": opened,
            "closed_at": None, "observed_at": at, "lots": lots,
            "profit": _num(p.get("profit")), "currency": bridge.get("currency") or "",
            "profit_gbp": gbp_display.amount(_num(p.get("profit")), fx), "gbp_estimated": fx["estimated"],
            "gbp_expires_at": fx["expires_at"],
        })
    return {"state": "connected", "demo": demo, "checked_at": at,
            "positions": positions}
