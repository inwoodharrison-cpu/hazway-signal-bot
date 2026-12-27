"""How many of the live 120 have five years of OANDA H1, versus the old Dukascopy list.

    python tools/oanda_five_year.py

Needs OANDA_PRACTICE_TOKEN and OANDA_PRACTICE_ACCOUNT_ID (or OANDA_API_TOKEN / OANDA_ACCOUNT_ID).
One small request per OANDA market: the first H1 bar on or after 1 Jan 2015. Five years means that bar is at least five
years old. Crypto on the 120 comes from Kraken and is counted as not returned by OANDA.
"""
import os
import sys
import time

import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from scanner import universe as U
from fetch_h1 import JOBS

START = 1420070400                    # 1 Jan 2015, same as the Lab
YEAR = 31557600
HOSTS = {"practice": "https://api-fxpractice.oanda.com/v3", "live": "https://api-fxtrade.oanda.com/v3"}


def cfg():
    tok = (os.getenv("OANDA_PRACTICE_TOKEN") or os.getenv("OANDA_API_TOKEN") or "").strip()
    acct = (os.getenv("OANDA_PRACTICE_ACCOUNT_ID") or os.getenv("OANDA_ACCOUNT_ID") or "").strip()
    env = "live" if os.getenv("OANDA_API_TOKEN") and not os.getenv("OANDA_PRACTICE_TOKEN") else "practice"
    if not (tok and acct):
        return None
    return HOSTS[env], tok, acct


def first_bar(client, root, tok, code, t0):
    r = client.get(f"{root}/instruments/{code}/candles", headers={"Authorization": "Bearer " + tok},
                   params={"price": "M", "granularity": "H1", "from": str(int(t0)), "count": 1}, timeout=20)
    if r.status_code in (400, 404):
        return None, r.status_code
    r.raise_for_status()
    rows = [x for x in r.json().get("candles") or [] if x.get("complete") and x.get("time")]
    if not rows:
        return None, r.status_code
    return rows[0]["time"], r.status_code


def iso_ts(s):
    from datetime import datetime, timezone
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def main():
    now = time.time()
    cut = now - 5 * YEAR
    duka = {s for _, s, _ in JOBS}
    c = cfg()
    if not c:
        print("blocked: no OANDA token in this environment")
        print("five_year=unknown checked=0 of 120")
        print("dukascopy_jobs", len(duka))
        return 2
    root, tok, acct = c
    with httpx.Client() as client:
        r = client.get(f"{root}/accounts/{acct}/instruments", headers={"Authorization": "Bearer " + tok}, timeout=30)
        r.raise_for_status()
        found = U.from_oanda(r.json().get("instruments"))
    scan = U.select(found + U.from_kraken(), U.TARGET)
    full, short, missing, kraken, new = [], [], [], [], []
    with httpx.Client() as client:
        for i, m in enumerate(scan):
            if m.source != "oanda":
                kraken.append(m.sym); continue
            try:
                t, _ = first_bar(client, root, tok, m.code, START)
            except httpx.HTTPStatusError:
                missing.append(m.sym); continue
            if t is None:
                missing.append(m.sym)
            elif iso_ts(t) <= cut:
                full.append(m.sym)
            else:
                short.append((m.sym, t[:10]))
            if m.sym not in duka:
                new.append(m.sym)
            time.sleep(.12)
            if i % 20 == 19:
                print(f"... {i + 1}/{len(scan)}", flush=True)
    print(f"five_year={len(full)} of {len(scan)}")
    print(f"short={len(short)} missing={len(missing)} kraken={len(kraken)}")
    print(f"dukascopy_jobs={len(duka)} oanda_also_on_duka={sum(m.sym in duka for m in scan if m.source == 'oanda')}")
    print("new_vs_dukascopy", len(new), " ".join(sorted(new)) or "(none)")
    print("short_list", " ".join(f"{s}:{d}" for s, d in short) or "(none)")
    print("missing_list", " ".join(sorted(missing)) or "(none)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
