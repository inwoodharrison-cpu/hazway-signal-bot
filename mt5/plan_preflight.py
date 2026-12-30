"""DEMO-only arithmetic mirror for the standalone MT5 plan preflight.

No terminal dependency, network, account balance, risk-based sizing or orders.
Inputs are explicitly hypothetical totals and supplied broker grid strings.
"""
VERSION = "mt5-demo-volume-preflight-v1"
PLAN_VERSION = "gold-paper-plan-v1"
SCALE = 100_000_000
MAX_WHOLE = 1_000_000
MAX_LEGS = 8


def units(value):
    """Parse exact unsigned decimal text with at most eight fractional digits."""
    if not isinstance(value, str) or not 1 <= len(value) <= 16:
        return None
    parts = value.split(".")
    if len(parts) > 2 or not parts[0] or any(not ("0" <= x <= "9") for x in parts[0]):
        return None
    whole = 0
    for x in parts[0]:
        digit = ord(x) - 48
        if whole > (MAX_WHOLE - digit) // 10:
            return None
        whole = whole * 10 + digit
    frac = "" if len(parts) == 1 else parts[1]
    if len(parts) == 2 and (not frac or len(frac) > 8 or any(not ("0" <= x <= "9") for x in frac)):
        return None
    tail = int(frac.ljust(8, "0"))
    if whole == MAX_WHOLE and tail:
        return None
    return whole * SCALE + tail


def format_units(value):
    return f"{value // SCALE}.{value % SCALE:08d}"


def _gcd(a, b):
    while b:
        a, b = b, a % b
    return a


def _result(state, legs=None):
    # Even a fully representable volume proves only this arithmetic; not margin,
    # price/stop/fill, account, broker entitlement, or exit management.
    return {"version": VERSION, "state": state, "activation": False,
            "wire_version": "not_implemented", "legs": legs}


def allocate(total, minimum, maximum, step, kinds, fractions):
    """Mirror MQL volume-only validation; rejected maps have no allocations."""
    total, minimum, maximum, step = map(units, (total, minimum, maximum, step))
    if any(v is None or v <= 0 for v in (total, minimum, maximum, step)):
        return _result("invalid_specs_or_total")
    if minimum > maximum or minimum % step or maximum % step:
        return _result("invalid_spec_grid")
    if total < minimum or total > maximum or total % step:
        return _result("outside_total_grid")
    if not isinstance(kinds, (tuple, list)) or not isinstance(fractions, (tuple, list)):
        return _result("invalid_legs")
    n = len(kinds)
    if not 1 <= n <= MAX_LEGS or len(fractions) != n:
        return _result("invalid_legs")
    f = []
    for i, (kind, fraction) in enumerate(zip(kinds, fractions)):
        if kind not in ("target", "runner") or (kind == "runner" and i != n - 1):
            return _result("invalid_legs")
        value = units(fraction)
        if value is None or not 0 < value <= SCALE:
            return _result("invalid_legs")
        f.append(value)
    if sum(f) != SCALE:
        return _result("fraction_sum_not_one")
    steps = total // step
    out = []
    for kind, fraction, value in zip(kinds, fractions, f):
        # Reduce fraction before multiplication, so the intermediate can never
        # overflow the MQL long limit. Never round a leg or shift residual steps.
        common = _gcd(value, SCALE)
        den, num = SCALE // common, value // common
        if steps % den:
            return _result("fraction_not_representable")
        leg_steps = (steps // den) * num
        volume = leg_steps * step
        if volume < minimum or volume > maximum or volume % step:
            return _result("leg_outside_grid")
        out.append({"kind": kind, "fraction": fraction, "steps": leg_steps,
                    "volume": format_units(volume)})
    if sum(x["steps"] for x in out) != steps:
        return _result("fraction_not_representable")
    return _result("volume_only_representable", out)


def preflight_plan(plan, total, minimum, maximum, step):
    """Adapter for the frozen explicit paper plan (never a wire command).

    Copy target strings without evaluating their prices or geometry. A described
    plan's BE/trail/lock/deadline remain in the original plan, not certified here.
    A partially settled plan cannot use this fresh-total allocation.
    """
    if not isinstance(plan, dict) or plan.get("version") != PLAN_VERSION:
        return _result("plan_unknown")
    if (plan.get("state") != "described" or plan.get("source_book") not in ("signal", "auto")
            or plan.get("side") not in ("BUY", "SELL")
            or plan.get("activation") is not False or plan.get("wire_version") != "not_implemented"
            or type(plan.get("partial_tiers_already_filled")) is not int
            or plan["partial_tiers_already_filled"] != 0):
        return _result("plan_unknown")
    legs = plan.get("legs")
    if not isinstance(legs, list) or not 1 <= len(legs) <= MAX_LEGS:
        return _result("invalid_legs")
    kinds, fractions, targets = [], [], []
    for leg in legs:
        if not isinstance(leg, dict) or "target" not in leg:
            return _result("invalid_legs")
        kind, fraction, target = leg.get("kind"), leg.get("fraction"), leg["target"]
        if kind == "target":
            # Target remains opaque; validate decimal text and positivity only.
            parsed = units(target)
            if parsed is None or parsed <= 0:
                return _result("invalid_legs")
        elif kind == "runner":
            if target is not None:
                return _result("invalid_legs")
        else:
            return _result("invalid_legs")
        kinds.append(kind);fractions.append(fraction);targets.append(target)
    if plan.get("uncapped_runner") is not ("runner" in kinds):
        return _result("plan_unknown")
    result = allocate(total, minimum, maximum, step, kinds, fractions)
    if result["legs"] is not None:
        for item, target in zip(result["legs"], targets):
            item["target"] = target
    return result
