"""Bounded, GET-only acceptance check of Hazway's public surface.

Run after deploy: python -m tools.platform_health_audit --expect-build <short SHA>.
No owner cookies, orders, strategy mutations, new provider calls or raw records
are written. Operational checks do not establish profitability or device parity.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request,urlopen
from workspace_manifest import MODULES

BASE="https://hazway-signal-bot-production.up.railway.app"
PAGES=tuple(sorted({m["href"].split("#",1)[0] for m in MODULES}|{"/","/trade-room","/city-v9"}))
STATUS=(
    "/health","/api/workspace/modules","/api/scanner/state","/api/desk/feed",
    "/api/desk/scan-funnel","/api/desk/readiness","/api/desk/candidates","/api/desk/roles",
    "/api/desk/intelligence","/api/desk/orderflow-status","/api/desk/push-status",
    "/api/desk/verification","/api/training/status","/api/desk/execution-review",
    "/api/desk/strategy-direct","/api/desk/quality","/api/desk/latency","/api/desk/broker-feed",
    "/api/city/desk","/api/groups","/api/competition?book=gold","/api/competition?book=auto",
    "/api/review?book=auto","/api/skipped?book=auto",
)
OWNER_GATES={
    "/api/replay/days":(401,403),"/api/chart-quoted-liquidity":(401,403),
    "/api/desk/shared-plan":(401,403),"/api/scanner/history?source=paper":(401,403),
    "/notifications/key":(401,403),  # Device status itself is POST-only; tested separately.
}

def _read(base,path,timeout=20):
    try:
        req=Request(base+path,headers={"Accept":"text/html" if path in PAGES else "application/json","Cache-Control":"no-cache"})
        with urlopen(req,timeout=timeout) as r:
            ct=r.headers.get("Content-Type","")
            if path in PAGES:return {"status":r.status,"html":ct.startswith("text/html")}
            if path in OWNER_GATES:return {"status":r.status}  # never inspect a private body
            raw=r.read(4*1024*1024+1)
            if len(raw)>4*1024*1024: return {"status":r.status,"error":"oversized response"}
            obj=json.loads(raw)
            if not isinstance(obj,dict):return {"status":r.status,"error":"unexpected JSON shape"}
            return {"status":r.status,"data":obj}
    except HTTPError as exc:return {"status":exc.code}
    except Exception as exc:return {"status":None,"error":type(exc).__name__}

def evaluate(responses,*,now,expected_build=None):
    """Return evidence only; stale/closed/research-only are distinguished."""
    failures=[]; warnings=[]; info={}
    def fail(msg):failures.append(msg)
    def warn(msg):warnings.append(msg)
    for path in PAGES:
        r=responses.get(path,{})
        if r.get("status")!=200 or r.get("html") is not True:fail(f"HTML route unavailable: {path}")
    for path in STATUS:
        r=responses.get(path,{})
        if r.get("status")!=200 or not isinstance(r.get("data"),dict):fail(f"Status route unavailable: {path}")
    for path,accepted in OWNER_GATES.items():
        if responses.get(path,{}).get("status") not in accepted:fail(f"Anonymous owner gate not enforced: {path}")
    def data(path):
        obj=responses.get(path,{}).get("data")
        return obj if isinstance(obj,dict) else {}
    h=data("/health");s=data("/api/scanner/state");f=data("/api/desk/feed");c=data("/api/desk/candidates");r=data("/api/desk/roles")
    cat=data("/api/workspace/modules");o=data("/api/desk/orderflow-status");p=data("/api/desk/push-status")
    read=data("/api/desk/readiness")
    # Treat malformed/missing health fields as errors, rather than false defaults.
    feed=h.get("feed") or {}
    if h.get("ok") is not True:fail("Runtime health not confirmed")
    if expected_build and h.get("build")!=expected_build:fail("Unexpected deployed build")
    if h.get("signal_mode")!="paper" or any(feed.get(k) is not False for k in ("scanner_live","auto_live","ea_allow_real_default")) or s.get("auto_live") is not False:
        fail("Paper-only lock is not confirmed")
    if h.get("db_persistent") is not True:fail("Database persistence not confirmed")
    if h.get("db_path") is not None:fail("Anonymous health exposed the database path")
    if h.get("faults"):fail("Runtime reported faults")
    intel=data("/api/desk/intelligence")
    if any((intel.get("quote") or {}).get(k) is not None for k in ("price","bid","ask")):
        fail("Anonymous reasoning exposed a private quote")
    if (intel.get("risk") or {}).get("spread_usd") is not None:
        fail("Anonymous reasoning exposed an owner-only spread")
    market=(s.get("session") or {}).get("open")
    if s.get("error") is not False:fail("Scanner reports error or unknown error state")
    if s.get("ready") is not True:
        (warn if market is False else fail)("Scanner not warmed/ready")
    if s.get("gold_mode") is not True:warn("Gold-only scanner mode not reported")
    module_fields=("id","href","owner","native")
    try:
        actual={tuple(m[k] for k in module_fields) for m in cat["modules"]}
        expected={tuple(m[k] for k in module_fields) for m in MODULES}
        if actual!=expected or len(cat["modules"])!=len(MODULES):fail("Workspace catalogue differs from source")
    except (KeyError,TypeError,ValueError):fail("Workspace catalogue malformed")
    if not isinstance(market,bool):fail("Gold market-open status unavailable")
    elif market:
        if (f.get("feed") or {}).get("active")!="oanda" or f.get("quote_status")!="STREAMING":fail("Open Gold market lacks active OANDA streaming feed")
        age=(feed.get("gold_quote") or {}).get("age_s")
        if not isinstance(age,(int,float)) or isinstance(age,bool) or not 0<=age<=15:fail("Gold quote too old or not measured")
        scan_age=(f.get("scanner") or {}).get("candles_age_s")
        if not isinstance(scan_age,(int,float)) or isinstance(scan_age,bool) or not 0<=scan_age<=180:fail("Confirmed scanner history not fresh")
        # Compare the last completed detector session with the display only when
        # both are recent and on the same canonical UK strategy boundary.
        latest=(s.get("signal_coverage") or {})
        receipt_time=latest.get("sampled_at")
        if latest.get("state") in ("armed","unarmed") and isinstance(receipt_time,(int,float)) and not isinstance(receipt_time,bool):
            from strategies import session_of
            scan_stamp=s.get("ts")
            if (isinstance(scan_stamp,(int,float)) and not isinstance(scan_stamp,bool) and 0<=now-scan_stamp<=180
                    and 0<=now-receipt_time<=180 and session_of(scan_stamp)==session_of(receipt_time)):
                if (s.get("session") or {}).get("label")!="GOLD OPEN · "+session_of(scan_stamp):fail("Displayed Gold session disagrees with the strategy clock")
        # Research watches can be idle between due candle closes; distinguish
        # a restart, a missing receipt, and a detector check failure.
        last=c.get("last_due_receipt")
        age_active=(f.get("feed") or {}).get("active_for_s")
        warm=isinstance(age_active,(int,float)) and age_active<660
        if c.get("count") and not isinstance(last,dict):
            (warn if warm else fail)("No due research-check receipt yet")
        elif isinstance(last,dict):
            if last.get("errors") or last.get("checked")!=last.get("due"):fail("Last due research watch did not complete cleanly")
            ids=last.get("checked_ids")
            if not isinstance(ids,list) or not all(isinstance(x,str) for x in ids) or len(ids)!=len(set(ids)) or len(ids)!=last.get("checked"):fail("Research watch check receipt IDs inconsistent")
            t=last.get("checkpoint")
            if not isinstance(t,(int,float)) or isinstance(t,bool) or not -3<=now-t<=660:
                (warn if warm else fail)("Research watch due receipt stale or malformed")
    if c.get("publication") is not False or c.get("activation") is not False:fail("Research-only registry publication/activation guard not confirmed")
    roles=r.get("roles")
    if not isinstance(roles,dict) or r.get("total")!=len(roles):fail("Agent roster count inconsistent")
    elif any(not isinstance(x,dict) or (x.get("worker") and x.get("worker_state")!="running") for x in roles.values()):fail("Registered agent worker not running or malformed roster")
    # Calendar blackout or a closed market is intentional; a missing role or
    # feed while open is a fault. Notification-service acceptance isn't proof of display.
    for x in read.get("checks") or []:
        name=x.get("name")
        if x.get("ok") is not True:
            if name=="Calendar" or (market is False and name in ("Market","Live spot","Confirmed scanner")):warn(f"Intentional or unverified readiness condition: {name}")
            else:warn(f"Operational readiness check not clear: {name}")
    devices=p.get("subscribed_devices")
    if not isinstance(devices,int) or isinstance(devices,bool) or devices<1:warn("No registered phone push device verified")
    else:warn("Phone display requires installed-device confirmation; service acceptance is not proof")
    if o.get("live_source_validation")!="verified":warn("Executed separate-venue order flow unverified")
    if (data("/api/desk/verification").get("result")) is None:warn("Post-deploy verification receipt pending")
    q=read.get("quant_readiness") or {}
    info.update(build=h.get("build"),paper_only=h.get("signal_mode")=="paper" and all(feed.get(k) is False for k in ("scanner_live","auto_live","ea_allow_real_default")) and s.get("auto_live") is False,
                market_open=market,modules=len(MODULES),html_routes=len(PAGES),status_routes=len(STATUS),owner_gates=len(OWNER_GATES),
                latest_signal_coverage={k:(s.get("signal_coverage") or {}).get(k) for k in ("state","session","sampled_at","armed","detected","strategies")},research_watch_count=c.get("count"),
                research_due_receipt={k:(c.get("last_due_receipt") or {}).get(k) for k in ("checkpoint","available","due","checked","errors","detections")},role_count=r.get("total"),worker_count=r.get("registered_worker_loops"),
                operational_ready=read.get("ready"),real_money_readiness=q.get("state"),
                forward_research_screen_passes=q.get("research_screen_passes"))
    # Avoid publishing raw provider data/rows even if endpoints change shape.
    return {"state":"issues found" if failures else "no failures in tested public checks",
            "at":now,"scope":"GET-only public route, privacy, freshness, arming and safety checks; not device/broker/strategy proof",
            "failures":failures,"warnings":warnings,"summary":info}

def run(base=BASE,*,expected_build=None):
    u=urlsplit(base)
    if u.scheme not in ("http","https") or not u.netloc or u.username or u.password or u.query or u.fragment:
        raise ValueError("Use a plain HTTP(S) base URL")
    base=base.rstrip("/")
    paths=PAGES+STATUS+tuple(OWNER_GATES)
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses=dict(zip(paths,pool.map(lambda path:_read(base,path),paths)))
    return evaluate(responses,now=time.time(),expected_build=expected_build)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base",default=BASE);parser.add_argument("--expect-build")
    args=parser.parse_args()
    result=run(args.base,expected_build=args.expect_build)
    print(json.dumps(result,indent=2,allow_nan=False))
    raise SystemExit(1 if result["failures"] else 0)
