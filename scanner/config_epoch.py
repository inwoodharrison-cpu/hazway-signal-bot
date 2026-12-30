"""Report-only scan configuration identity. Never used for eligibility or ordering.

The digest represents the allowlisted scanner configuration at observation,
not a proof that dynamic risk state, execution, or later policy remained fixed.
No prices, credentials, quotes, account balances or volatile clock in digest.
"""
import hashlib
import json
import os
import re

VERSION = "scan-config-epoch-v1"
_HEX40 = re.compile(r"[0-9a-f]{40}")
_HEX64 = re.compile(r"[0-9a-f]{64}")


def digest(manifest):
    raw = json.dumps(manifest, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def valid_id(x):
    return isinstance(x, str) and _HEX64.fullmatch(x) is not None


def valid_stamp(value):
    return (isinstance(value, dict) and value.get("version") == VERSION
            and valid_id(value.get("id")))


def stamp(S, settings, SG, armed, *, build=None):
    """Fail unknown, never throw into the scan. Explicit full deployment SHA required.

    A stable source commit plus actual selected strategy parameters identifies
    code policy; only effective armed names and their modes are included.
    This does not record or infer dynamic guards (open positions, news, quotes).
    """
    try:
        from paper_lineup import as_tested
        import paper_v2 as V2
        import strategy_direct as SD
        import strong_policy as SP
        import structure_gate as G
        import trade_quality as Q
        import precision_engine as P
        import desk_forward as F
        build = os.getenv("RAILWAY_GIT_COMMIT_SHA", "") if build is None else build
        if not isinstance(build, str) or _HEX40.fullmatch(build) is None:
            return None
        mode = S.SIGNAL_MODE
        if mode not in ("paper", "live"):
            return None
        direct = SD.enabled(mode)
        selected = {}
        for session in SG.SESSIONS:
            selected[session] = []
            for name in armed.get(session, []):
                detector, params, tf = SG.LINEUP[name]
                tested = bool(direct and as_tested({"strat": name}, mode))
                selected[session].append({
                    "name": name, "detector": detector.__name__,
                    "params": params, "tf": tf,
                    "entry_mode": (settings.get("entry_mode") or {}).get(name, "market"),
                    "as_tested": tested,
                    "tested_plan": V2.CONFIG.get(name) if tested else None,
                    "detector_stop_override": SG.STOP_OVERRIDE.get(name),
                })
        manifest = {
            "epoch_version": VERSION, "source_build": build,
            "instrument": "XAUUSD", "price_basis": "native OANDA MID model",
            "mode": mode, "strategy_direct": direct, "armed": selected,
            "policy": {
                "core_focus": os.getenv("HAZWAY_CORE", "1") == "1",
                "as_tested_focus": os.getenv("HAZWAY_FOCUS", "1") == "1",
                "entry_zone_pct": S.ZONE_PCT,
                "max_signal_age_s": SP.MAX_SIGNAL_AGE, "chase_pct": SP.CHASE_PCT,
                "stop_pips": [Q.MIN_PIPS, Q.MAX_PIPS] if mode == "paper" else [None, S.MAX_SL_PIPS],
                "max_calls_day": None if mode == "paper" else settings.get("max_per_day"),
                "score_mode": "advisory" if direct else settings.get("min_score"),
                "quality": Q.VERSION, "structure": G.VERSION, "direct": SD.VERSION,
                "pending_fill": V2.FILL_VERSION, "pullback_window_s": V2.PULLBACK_WINDOW,
                "fill_through": V2.FILL_THROUGH, "eod_hour": V2.EOD_HOUR,
                "precision": P.VERSION, "entry_timing": P.ENTRY_TIMING_VERSION,
                "forward": F.VERSION, "integrity": F.BAR_INTEGRITY_VERSION,
                "model_horizon_s": F.HORIZON, "model_cost": F.COST_PRICE,
                "model_ordering": "stop-first-no-entry-bar-target",
            },
        }
        return {"version": VERSION, "id": digest(manifest)}
    except Exception:
        return None


def first_receipt(data, existing, sig, *, decision_receipt=False):
    """Stamp only a new case's first stored receipt, not earlier unstamped cases.

    Repeated candidates may later cross an epoch; flag that separately without
    rewriting the first observation. This is distinct from exact decision-time
    policy or an assertion about missing scans.
    """
    raw = sig.get("_scan_config_epoch")
    current = raw.get("id") if valid_stamp(raw) else None
    if not existing:
        if current is not None:
            data["first_receipt_epoch"] = {"version": VERSION, "id": current}
        return
    prior = data.get("first_receipt_epoch")
    if valid_stamp(prior) and current is not None and current != prior["id"]:
        data["receipt_epoch_changed"] = True
    if valid_stamp(prior) and current is None and decision_receipt:
        data["receipt_epoch_unverified"] = True
