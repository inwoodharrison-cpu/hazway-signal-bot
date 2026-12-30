"""DEMO-only arithmetic mirror for the standalone MT5 plan preflight.

No terminal dependency, network, account balance, risk-based sizing or orders.
Inputs are explicitly hypothetical totals and supplied broker grid strings.
"""
from decimal import Decimal, InvalidOperation
import re

VERSION = "mt5-demo-volume-preflight-v1"
PLAN_VERSION = "gold-paper-plan-v1"
SCALE = 100_000_000
MAX_WHOLE = 1_000_000
MAX_LEGS = 8
SIGNAL_VERSION = "post-publication-minute-mid-v2"
AUTO_QUARTER = "gold-25x4-be-v1"
AUTO_LEGACY = "gold-40-40-20-be-v1"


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


def _price_text(value):
    """Validate described price geometry without altering the original string."""
    if not isinstance(value,str) or len(value)>30 or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,16})?",value):
        return None
    try:
        price=Decimal(value)
        return price if 0<price<=Decimal("1000000000000") else None
    except InvalidOperation:
        return None


def preflight_plan(plan, total, minimum, maximum, step):
    """Narrow adapter for an explicitly described fresh source plan.

    Enforce current source-version/profile, exact declared target fractions and
    no filled legs; copy target strings without changing entries or risk.
    This is arithmetic only, not authenticating the supplied record, not a
    wire plan, and not certifying BE/trail/lock/deadline or actual execution.
    Unsupported actual runners stay rejected; allocate() can check synthetic
    runner arithmetic separately but never certifies its exit management.
    """
    if not isinstance(plan, dict) or plan.get("version") != PLAN_VERSION:
        return _result("plan_unknown")
    if (plan.get("state") != "described" or plan.get("source_book") not in ("signal", "auto")
            or plan.get("side") not in ("BUY", "SELL")
            or plan.get("activation") is not False or plan.get("wire_version") != "not_implemented"
            or type(plan.get("partial_tiers_already_filled")) is not int
            or plan["partial_tiers_already_filled"] != 0
            or plan.get("uncapped_runner") is not False):
        return _result("plan_unknown")
    early,lock=plan.get("early_be"),plan.get("profit_lock")
    if (plan.get("recorded_effective_stop") != plan.get("initial_stop")
            or not isinstance(early,dict) or early.get("mode") not in ("none","disabled")
            or not isinstance(lock,dict) or lock.get("mode") != "none"):
        return _result("unsupported_recorded_exit_state")
    legs = plan.get("legs")
    if not isinstance(legs, list) or not 1 <= len(legs) <= 4:
        return _result("invalid_legs")
    kinds, fractions, targets = [], [], []
    prices = []
    for leg in legs:
        if not isinstance(leg, dict) or leg.get("kind")!="target" or leg.get("filled") is not False:
            return _result("invalid_legs")
        price = _price_text(leg.get("target"))
        if price is None:
            return _result("invalid_legs")
        kinds.append("target");fractions.append(leg.get("fraction"))
        targets.append(leg["target"]);prices.append(price)
    version=plan.get("source_version");policy=plan.get("source_policy")
    if plan["source_book"]=="signal" and version==SIGNAL_VERSION:
        if len(legs)==1 and policy in ("single","eod","stored_target_model"):
            expected=[SCALE]
        elif len(legs)==2 and policy in ("part","stored_target_model"):
            expected=[SCALE//2]*2
        else:
            return _result("invalid_source_profile")
    elif plan["source_book"]=="auto" and version==policy==AUTO_QUARTER:
        expected=[SCALE//4]*4
    elif plan["source_book"]=="auto" and version==policy==AUTO_LEGACY:
        expected=[SCALE*2//5,SCALE*2//5,SCALE//5]
    else:
        return _result("invalid_source_profile")
    if [units(x) for x in fractions]!=expected:
        return _result("invalid_source_profile")
    e=_price_text(plan.get("entry"));stop=_price_text(plan.get("initial_stop"))
    sign=1 if plan["side"]=="BUY" else -1
    if e is None or stop is None or (stop>=e if sign==1 else stop<=e):
        return _result("invalid_target_geometry")
    # Compare prices directly, avoiding a precision loss from subtracting
    # large Decimal operands under their default context.
    if sign==1:
        ordered=e<prices[0] and all(a<b for a,b in zip(prices,prices[1:]))
    else:
        ordered=e>prices[0] and all(a>b for a,b in zip(prices,prices[1:]))
    if not ordered:
        return _result("invalid_target_geometry")
    result = allocate(total, minimum, maximum, step, kinds, fractions)
    if result["legs"] is not None:
        for item, target in zip(result["legs"], targets):
            item["target"] = target
    return result
