"""Bounded read-only lookup tools for the owner's HazView trading conversation.

Only existing, authorised scanner data and a curated index of repository
modules are exposed. No arbitrary filesystem reads, credentials, order actions,
or configuration changes. All results distinguish research from account P&L.
"""
import datetime as dt
import math
import re
import time
from pathlib import Path

from . import book, chart, gold_guard, gold_score_research, jarvis_brain

ROOT = Path(__file__).resolve().parent.parent
MODULES = {
    "quant/local.js": "Voice and web chat transport; captures displayed public candle context.",
    "quant/callmic.js": "Continuous microphone capture, speech detection and transcription queue.",
    "quant/voice.js": "Call lifecycle, ordered chart commands and conversation.",
    "quant/jarvis.js": "Chart command interpretation, market structure drawings and analysis.",
    "quant/tv.js": "Chart controls, indicators, feed reconciliation, scanner overlays and positions.",
    "quant/marks.js": "Closed-candle market structure, zones, liquidity and Fibonacci.",
    "quant/footprint.js": "Browser separate-venue aggregate-trade footprint and completed-minute coverage; not broker flow.",
    "quant/orderflow.js": "Separate-venue book depth and observed trades; native OANDA quote-liquidity heatmap, distinct data.",
    "broker_feed.py": "Existing OANDA stream and aggregate quoted-liquidity sample availability; not executed exchange volume.",
    "scanner/orderflow_evidence.py": "Bounded minute source receipt admission; inactive collection by default.",
    "scanner/orderflow_profile.py": "Read-only admitted venue profile and migration evidence.",
    "scanner/elder_freeze.py": "Bounded prospective research declarations and observations; independent basis unknown.",
    "scanner/orderflow_status.py": "Read-only aggregate evidence coverage; no provider call, no collector activation.",
    "scanner/scan_funnel.py": "Recorded Signal Bot scan-stage evidence and distinct candidate counts; no inference from missing cycles.",
    "signal_tracking.py": "Gold Signal Bot modeled stored-plan settlement audit, legacy excluded.",
    "quant/quick.js": "Chart-based hypothetical setup boxes; not live trade execution.",
    "scanner/service.py": "Scanner state, owner API, schedule, gold strategies and paper management.",
    "scanner/ask.py": "Grounded conversation and read-only tools using the configured AI.",
    "scanner/ask_knowledge.py": "Read-only chart, research, strategy, agent and project knowledge tools.",
    "scanner/goldrules.py": "Gold entry strategy definitions and validation.",
    "scanner/gold_guard.py": "Gold entry safety and shadow research observation records.",
    "scanner/gold_score_research.py": "Comparison of score-blocked and score-passed shadow candidates.",
    "scanner/sdp_entry_research.py": "Supply/demand entry timing, zone and stop variants.",
    "scanner/live_zone_watch.py": "Live zone reaction observation and research markers.",
    "scanner/liquidity_entry.py": "Liquidity sweep and reclaim validation.",
    "scanner/labrun.py": "Historical strategy testing and forward paper evidence.",
    "scanner/book.py": "Paper ledger, risk gates, partial exits and trade evidence.",
    "workspace_manifest.py": "Canonical app catalogue and same-origin Scanner workspace shell. All programs reuse their existing APIs.",
    "trade_room.py": "Integrated Scanner Trade Room owner-only read model: shared native OANDA prices, canonical zones, scanner evidence, confirmed structure, macro and news; no execution or strategy change. Open /scanner#trade-room.",
    "scanner/trade_room_intel.py": "Advisory closed-bar AMD and observed liquidity research. Not a trade signal.",
    "scanner/chart.py": "Scanner candles, levels, zones and gold macro/news context.",
    "agent_evidence.py": "Recorded per-role candidate votes and transfers, separate current and legacy evidence; no causal P&L attribution.",
    "scanner/desk.py": "Agent and risk telemetry, exposure and feed status.",
    "scanner/jarvis_brain.py": "Scanner Jarvis Q&A and existing chart/repository knowledge.",
    "scanner/sources.py": "Market data adapters and freshness checks.",
    "scanner/history.py": "Backtest, paper and broker history read views.",
    "scanner/hazview_markers.py": "Research and scanner chart marker projection.",
    "scanner/chart_positions.py": "Read-only paper and fresh broker position display.",
    "oanda_data.py": "OANDA candle and streaming quote acquisition.",
    "go_live.py": "Readiness and safety gates.",
    ".agents/skills/quant-trader/SKILL.md": "Native Quant Trader research protocol; current methods are implemented in existing evidence tools, no order permission.",
    "scanner/quant_readiness.py": "Quantitative TP1 research evidence, cost-stress and actual broker parity scorecard; operational health is not real-money clearance.",
    "scanner/gold_candidate_registry.py": "Shared historically positive candidate review and exact-rule forward scanner watch, no publication permission.",
    "scanner/target_study.py": "Paired prospective 100–130-pip first target research, conservative fills and versioned outcome metrics.",
    "scanner/hayz_forward.py": "Shared H1 FVG/swing POI entry-model comparison; only prospective research." ,
    "server.py": "Application routes and integration of Hazway services.",
}

# Existing working destinations, not a claim that the unified visual shell
# or every external data source is already complete. No broker credentials,
# write endpoints, automatic actions or external URLs belong here.
PLATFORM_SECTIONS = (
    ("chart", "HazView charts", "/quant", "owner chart, drawings and indicators"),
    ("auto", "Hazway Auto", "/scanner#auto", "separate modeled paper positions"),
    ("signal", "Gold Signal Bot", "/gold", "published Signal Bot paper calls"),
    ("lab", "Strategy Lab", "/scanner#lab", "strategy evidence and paper trials"),
    ("research", "Research and training", "/training", "current and legacy evidence cohorts"),
    ("orderflow", "Order Flow", "/quant#orderflow", "native broker quote-liquidity and separate-venue research; actual coverage varies"),
    ("replay", "Market Replay", "/quant#replay", "local simulated replay, not live trades"),
    ("risk", "Risk and sizing", "/scanner#settings", "owner safety controls; read before changes"),
    ("coach", "Trading Coach", "/quant#coach", "education and simulated practice"),
    ("performance", "Performance", "/scanner#results", "separate historical, paper and broker sources"),
    ("city", "Hazway City", "/city", "agent operational view, not independent agents"),
    ("jarvis", "Jarvis assistant", "/quant#jarvis", "opens text assistant; voice is user-started"),
)

def project(query):
    from workspace_manifest import MODULES as WORKSPACE_MODULES
    needle = str(query or "").lower()[:120]
    terms = re.findall(r"[a-z0-9]+", needle)
    found = [(p, a) for p, a in MODULES.items() if (ROOT / p).is_file()]
    ranked = sorted(found, key=lambda x: -sum(t in (" ".join(x)).lower() for t in terms))
    return {"scope": "Curated deployed repository module index, not raw source or secret/config access.",
            "modules": [{"file": p, "role": a} for p, a in ranked[:8]],
            "pages": list(dict.fromkeys([route.split("#",1)[0] for _,_,route,_ in PLATFORM_SECTIONS])),
            "sections": [{"id": key,"title": title,"path": route,"scope": scope} for key,title,route,scope in PLATFORM_SECTIONS],
            "workspace_modules":[{"id":m["id"],"title":m["title"],"path":m["href"] if m["native"] else "/scanner#workspace-"+m["id"],"scope":m["description"]} for m in WORKSPACE_MODULES],
            "additional_views":[{"title":"Taken and skipped","path":"/skipped?book=gold","scope":"Separate current and legacy Gold candidate research; Auto execution is a different tab"}],
            "real_order_permission": "none"}

def strategy(v, name):
    rows = (v.get("lab") or {}).get("strategies") or []
    term = str(name or "").lower()[:80]
    selected = [r for r in rows if not term or term in (str(r.get("name")) + " " + str(r.get("group"))).lower()]
    return {"source": "strategy lab historical and separate forward paper evidence",
            "matches": len(selected), "trials": (v.get("lab") or {}).get("trials"),
            "strategies": [{k:r.get(k) for k in ("name","group","tf","exit","status","about","held","train","unseen","paper","edge","beats","passed","proven")} for r in selected[:4]],
            "candidate_registry": (v.get("candidate_registry") or {}).get("candidates",[])[:8],
            "note": "Backtest and unseen history are simulations; paper evidence is not live profit. Candidates require forward evidence and owner review."}

def gold_research(sc, a, v):
    scope = a.get("topic") or "overview"
    db = sc.S.db
    if scope == "entry_timing":
        from precision_engine import report
        with db() as con:
            data=report(con)
        return {"source":"frozen prospective published standard candidates, next feasible open vs original",
                "pairs":{k:v for k,v in (data.get("paired") or {}).items() if k.startswith("next_")},
                "scope":data.get("scope"),"note":"Not actual fills or independent performance; zero paired results are unknown, no promotion."}
    if scope == "signal_outcomes":
        from signal_tracking import summary
        with db() as con:return summary(con)["modeled_result_audit"]
    if scope == "score":
        return {"source":"shadow research", **gold_score_research.view(db, (v.get("rules") or {}).get("proof_trades",30))}
    if scope == "partials":
        return {"source":"versioned paper results", **book.gold_partial_results(db)}
    if scope == "rejections":
        rows = book.rows(db, "SELECT at,candle,setup,side,reason,status,r FROM gold_review ORDER BY at DESC LIMIT 8")
        return {"source":"gold setup rejection and subsequent hypothetical observation", "observations":rows}
    if scope == "entry":
        data = gold_guard.entry_research_view(db); term=str(a.get("variant") or "").lower()[:80]
        rows=[{"variant_stop_target":k,**r} for k,r in data["variants"].items() if (not term or term in k.lower()) and r["observed"]]
        rows.sort(key=lambda r:(-r["closed"],-r["observed"],r["variant_stop_target"]))
        return {"source":data["mode"],"observed_variants":len(rows),"variants":rows[:8],"note":"Sorted by closed sample size, not winner selection; overlapping candidates are not account P&L."}
    g=v.get("gold") or {}
    return {"source":"scanner gold rules and paper statistics","core": (g.get("core") or [])[:6],"entry_research":g.get("entry_research"),"score_research":g.get("score_research"),"candidate_registry":v.get("candidate_registry"),"market_closed":g.get("shut")}

def technical(sc, a, now=None):
    now = now or time.time()
    sym = re.sub(r"[^A-Z0-9]", "", str(a.get("market") or "XAUUSD").upper())[:12]
    m = sc.src.markets.get(sym)
    try: tf=int(a.get("timeframe") or 60)
    except (ValueError, TypeError): tf=60
    if tf not in (1,5,15,30,60,240,1440):return {"error":"Unsupported scanner timeframe"}
    if not m:return {"error":"Market not in scanner"}
    if sym=="XAUUSD" and getattr(m,"source",None)!="oanda":return {"error":"Native OANDA Gold bars are unavailable; no alternate source substituted."}
    rows=jarvis_brain._exact_bars(m,tf,now)
    if not rows:return {"error":"Scanner has no exact confirmed bars for that timeframe; use the displayed HazView chart when supplied."}
    exact = a.get("bar_utc")
    if exact:
        try:
            t=dt.datetime.fromisoformat(str(exact).replace("Z","+00:00"))
            if t.tzinfo is None:return {"error":"Supply an explicit UTC offset for the candle time"}
            ts=t.timestamp()
        except (ValueError,TypeError,OverflowError):return {"error":"Invalid candle time"}
        row=next((r for r in reversed(rows) if r[0]==ts),None)
        return {"market":sym,"timeframe_minutes":tf,"source":"confirmed scanner bars","bar_t_open_high_low_close":list(row[:5]) if row else None}
    contiguous,gap=jarvis_brain._recent_contiguous(rows,tf,sym)
    analysis=jarvis_brain.analyze_bars(contiguous[-160:])
    q=m.quote or {}
    if sym=="XAUUSD":
        try:
            from trading_intelligence import _fresh_oanda
            native=sc.S.shared_quote()
            quote_fresh=_fresh_oanda(native,now);quote_timestamp=native.get("timestamp") if quote_fresh else None
        except (AttributeError,TypeError,KeyError,ValueError):
            quote_fresh=False;quote_timestamp=None
    else:
        qts=q.get("ts")
        quote_fresh=bool(jarvis_brain._finite(qts) and -3<=now-qts<=15 and chart.quote_live(q,now))
        quote_timestamp=qts if quote_fresh else None
    def rounded(x):
        if isinstance(x,float):return round(x, sc.digits(sym)+1)
        if isinstance(x,list):return [rounded(z) for z in x]
        return x
    return {"market":sym,"timeframe_minutes":tf,"source":"scanner confirmed candles, not necessarily currently displayed chart",
            "last_bar_t_open_high_low_close":list(rows[-1][:5]),"last_closed_at":rows[-1][0]+tf*60,
            "technical":{k:rounded(x) for k,x in (analysis or {}).items()},
            "key_levels":chart.levels(m.bars.get(1440) or [],now),
            "quote_is_live":quote_fresh,"quote_timestamp":quote_timestamp,
            "coverage":{"contiguous_completed_bars":len(contiguous),"gap_before_window":gap,
                        "state":"historical" if now-(rows[-1][0]+tf*60)>tf*60+60 else "observed"},
            "basis":"Two complete 15m constituents per 30m candle" if tf==30 else "Native completed candles",
            "note":"EMA50 is unavailable until 50 complete bars exist; technical indicators are advisory."}

def native_heatmap_status(sc, stamp):
    """Only aggregate availability from the existing broker stream, never buckets."""
    broker=getattr(getattr(sc,"S",None),"BROKER",None)
    unknown={"version":"oanda-quoted-liquidity-v1","state":"unavailable"}
    if broker is None:
        return unknown
    try:
        result=broker.liquidity_status(stamp)
        if not isinstance(result,dict) or result.get("version")!="oanda-quoted-liquidity-v1":
            return unknown
        state=result.get("state")
        count=result.get("sample_count")
        interval=result.get("sample_interval_s")
        window=result.get("history_window_s")
        if state not in ("observed","unavailable") or not all(type(v) is int for v in (count,interval,window)):
            return unknown
        if not (0<interval<=window<=86400 and 0<=count<=window//interval+1):
            return unknown
        return {"version":unknown["version"],"state":state,"sample_count":count,
                "sample_interval_s":interval,"history_window_s":window}
    except Exception:
        return unknown

def orderflow_status(sc,now=None):
    """Same aggregate read-only status as the application endpoint."""
    from .orderflow_status import cached_summary
    path=getattr(getattr(sc,"S",None),"DB_PATH",None)
    stamp=time.time() if now is None else now
    if path:
        from .quote_activity import cached_summary as quote_activity
        data=dict(cached_summary(path,int(stamp*1000)))
        data["oanda_quote_activity_proxy"]=quote_activity(str(path)+".oanda-quote-audit.sqlite3",stamp)
    else:
        data={"database_state":"unavailable","venue_evidence":{"state":"unavailable"},"prospective":{"state":"unavailable"},
              "live_source_validation":"not_assessed","cross_venue_basis":"unknown"}
    data["oanda_quoted_liquidity"]=native_heatmap_status(sc,stamp)
    return data

def local_heatmap_question(question):
    q=" ".join(str(question or "").lower().strip().split()).rstrip("?!.")
    heatmap=r"(?:oanda )?(?:quote(?:d)?[- ]liquidity |liquidity )?heat[ -]?map"
    return bool(re.fullmatch(r"(?:is (?:the )?"+heatmap+r"(?: data)? (?:working|live|available|connected|collecting)|what(?:'s| is) (?:the )?"+heatmap+r" (?:status|coverage)|how (?:much|many samples of) (?:the )?"+heatmap+r" data (?:is available|have we (?:collected|recorded)))",q))

def local_orderflow_question(question):
    """Only unambiguous standalone status questions; no drawing, multi-action or market analysis."""
    if local_heatmap_question(question):
        return True
    q=" ".join(str(question or "").lower().strip().split()).rstrip("?!.")
    return bool(re.fullmatch(r"(?:what(?:'s| is) (?:the )?(?:server )?(?:order[ -]?flow|footprint) (?:status|coverage)|"
                             r"is (?:the )?(?:server )?(?:order[ -]?flow|footprint)(?: data)? (?:working|live|available|connected|collecting)|"
                             r"(?:how much|how many minutes of) (?:server )?(?:order[ -]?flow|footprint) (?:data (?:have we|has it) (?:collected|recorded)|data is available))",q))

def heatmap_status_text(heatmap):
    samples=heatmap.get("sample_count")
    if heatmap.get("state")=="observed" and type(samples) is int and samples>0:
        text=f"OANDA quoted-liquidity heatmap: {samples} retained samples, sampled at {heatmap['sample_interval_s']}s intervals over up to {heatmap['history_window_s']/60:g} minutes."
    elif type(samples) is int:
        text=f"OANDA quoted-liquidity heatmap is currently unavailable; {samples} retained samples are not a live reading."
    else:
        text="OANDA quoted-liquidity heatmap availability is unknown."
    return text+" Broker-quoted liquidity is not exchange resting orders or executed volume."

def local_orderflow_answer(sc,now=None,question=None):
    r=orderflow_status(sc,now)
    v=r.get("venue_evidence") or {}; recent=v.get("recent") or {}
    ledger=r.get("prospective") or {}; counts=ledger.get("counts")
    if recent:
        coverage=f"{recent['receipt_checked_minutes']} of {recent['expected_completed_minutes']} recent completed minutes have checked venue receipts."
    elif v.get("state") in ("not_initialized","empty"):
        coverage="The server has no initialized retained venue evidence."
    else:coverage="Retained server order-flow coverage is unavailable."
    if isinstance(counts,dict):
        coverage+=f" {counts.get('frozen',0)} prospective records are frozen; {counts.get('uninspected_cases',0)} were not inspected."
    else:coverage+=" Prospective server records are not available."
    quote=r.get("oanda_quote_activity_proxy") or {}
    metrics=quote.get("quote_activity") or {}
    if quote.get("state")=="observed_contiguous_samples" and metrics:
        coverage+=f" OANDA quote proxy: {metrics['up_midpoint']} up and {metrics['down_midpoint']} down midpoint observations, not executed volume."
    heatmap=heatmap_status_text(r.get("oanda_quoted_liquidity") or {})
    if local_heatmap_question(question):
        return heatmap+" "+coverage+" Separate executed venue research is not OANDA or COMEX flow; browser rendering and cross-venue basis are not verified by this check."
    return coverage+" "+heatmap+" Executed venue research is not OANDA or COMEX flow. Live browser connection and cross-venue basis are not verified by this check."

def scan_funnel_status(sc,now=None):
    from .scan_funnel import cached_summary
    path=getattr(getattr(sc,"S",None),"DB_PATH",None)
    return cached_summary(path,time.time() if now is None else now)

def local_funnel_question(question):
    q=" ".join(str(question or "").lower().strip().split()).rstrip("?!.")
    return bool(re.fullmatch(r"why (?:isn't|is not|hasn't|has not) (?:the )?(?:gold )?signal bot (?:trading|making trades|calling trades|finding trades|made a trade|called a trade)",q)
                or re.fullmatch(r"(?:(?:show(?: me)?|what is|what's) )?(?:the )?(?:london (?:midpoint )?|overlap (?:s/d |sd |supply and demand |zone )?)input coverage",q))

def local_funnel_answer(sc,now=None):
    v=scan_funnel_status(sc,now);c=v.get("counts");f=v.get("versioned_stage_counts")
    if not isinstance(c,dict) or not c.get("valid_cycles"):
        return "I don't have classifiable recent Signal Bot scan records. That does not establish whether the bot missed a setup. Hazway Auto is a separate paper ledger."
    arm=v.get("arming_coverage")
    text=""
    if isinstance(arm,dict):
        latest=arm.get("latest_versioned")
        if isinstance(latest,dict):
            session=latest.get("session","UNKNOWN")
            label="unknown session" if session=="UNKNOWN" else session
            if latest.get("armed")==0:
                text+=f"The latest versioned Signal Bot scan ({label}, {latest['age_s']:g}s ago) recorded zero strategies armed for that session. "
                if latest.get("detected")==0:
                    text+="It had no active strategies to look for setups in that session. "
                else:text+="It still recorded detections; these can span session boundaries. "
            else:
                text+=f"The latest versioned Signal Bot scan ({label}, {latest['age_s']:g}s ago) recorded {latest['armed']} armed strategies and {latest['detected']} detections. "
        text+=f"Of the versioned cycles, {arm['unarmed_cycles']} had no armed strategies and {arm['armed_no_detection']} had armed strategies but no detections. Older cycles do not establish arming. "
    else:text+="Arming evidence is unavailable for these records. "
    text+=(f"Over the last {v['hours']} hours, {c['valid_cycles']} recorded Signal Bot scan cycles had usable audit evidence; "
          f"{c['cycles_no_detected']} had no fresh candidates. {c['distinct_detected']} distinct candidates were detected and {c['distinct_timing_held']} had a recorded timing hold.")
    if isinstance(f,dict) and "published" in f:
        text+=f" New-version cycles logged {f['published']} published receipts and {f['pending']} waiting for a pullback."
    else:text+=" Publication-stage counts are not available for these older scans."
    obs=v.get("detector_observation_coverage")
    if isinstance(obs,dict):
        latest=obs.get("latest")
        counts=latest.get("counts") if isinstance(latest,dict) else None
        known=obs.get("known_cycles");unknown=obs.get("unknown_cycles")
        valid_count=lambda n:type(n) is int and n>=0
        if isinstance(counts,dict) and all(valid_count(counts.get(k)) for k in ("raw","expired","eligible")):
            text+=f" Latest armed-detector receipt: {counts['raw']} raw outputs, {counts['expired']} expired, {counts['eligible']} fresh before timing and risk checks. Raw outputs can be repeated historical detections, not missed trades."
        else:text+=" Detailed counts are unavailable for the latest detector receipt."
        if valid_count(known) and valid_count(unknown):
            text+=f" Count receipts: {known} with evidence, {unknown} unknown."
    else:text+=" Detailed detector counts are unavailable for older or missing records."
    london=v.get("london_midpoint_input_coverage")
    latest=london.get("latest") if isinstance(london,dict) else None
    cv=latest.get("coverage") if isinstance(latest,dict) else None
    labels={"range_input_incomplete":"range inputs incomplete","waiting_first_london_close":"waiting for the first M15 close",
            "london_prefix_input_incomplete":"London inputs incomplete","aligned_inputs_available":"due inputs aligned",
            "window_elapsed":"decision window elapsed"}
    from zoneinfo import ZoneInfo
    def uk_clock(t):
        if type(t) not in (int,float) or not math.isfinite(t):return None
        try:return dt.datetime.fromtimestamp(t,ZoneInfo("Europe/London")).strftime("%H:%M")
        except (ValueError,OSError,OverflowError):return None
    if isinstance(cv,dict) and isinstance(cv.get("state"),str) and cv["state"] in labels and all(
            type(cv.get(k)) is int and cv[k]>=0 for k in ("range_aligned_m15","range_expected_m15","london_contiguous_m15","london_due_m15")):
        stamp=uk_clock(latest.get("at"));first=uk_clock(cv.get("first_possible_confirmation_at"))
        text+=" Latest recorded London midpoint inputs"+(f" at {stamp} UK" if stamp else "")+f": {labels[cv['state']]}; Asia {cv['range_aligned_m15']}/{cv['range_expected_m15']} M15 aligned, London {cv['london_contiguous_m15']}/{cv['london_due_m15']} due M15 contiguous."
        if first:text+=f" First possible confirmation {first} UK, not a trade."
        text+=" Timestamp coverage only; a due candle may still be arriving and alignment does not prove a setup."
    else:text+=" London midpoint input coverage is unavailable for the latest applicable or older records."
    overlap=v.get("overlap_sd_input_coverage")
    ol=overlap.get("latest") if isinstance(overlap,dict) and overlap.get("version")=="overlap-sd-zone-input-v1" else None
    ov=ol.get("coverage") if isinstance(ol,dict) else None
    input_labels={"waiting_first_overlap_close":"waiting for the first overlap M5 close",
                  "overlap_input_incomplete":"due M5 inputs incomplete",
                  "detector_hour_alignment_uncertain":"detector H1 alignment uncertain",
                  "insufficient_zone_history":"insufficient zone history",
                  "aligned_inputs_available":"due inputs aligned"}
    zone_labels={"no_unconsumed_observed_zones":"no unconsumed zones in the observed slice",
                 "rejections_survived_detector_cap":"rejections survived the detector filters",
                 "rejections_filtered_by_spacing_or_cap":"rejections filtered by spacing or the detector cap",
                 "rejection_geometry_not_accepted":"rejection geometry was not accepted",
                 "first_encounters_without_rejection":"first encounters without rejection",
                 "waiting_first_touch":"waiting for first touch"}
    num=lambda info,keys:isinstance(info,dict) and all(type(info.get(k)) is int and info[k]>=0 for k in keys)
    if isinstance(ov,dict) and isinstance(ov.get("state"),str) and ov["state"] in input_labels and num(ov,("session_due_m5","session_contiguous_m5","detector_h1","aligned_detector_h1")):
        ts=uk_clock(ol.get("at"))
        text+=" Latest recorded overlap S/D zone-rejection inputs"+(f" at {ts} UK" if ts else "")+f": {input_labels[ov['state']]}; {ov['session_contiguous_m5']}/{ov['session_due_m5']} due M5 contiguous and {ov['aligned_detector_h1']}/{ov['detector_h1']} detector H1 buckets aligned."
        if isinstance(ov.get("zone_state"),str) and ov["zone_state"] in zone_labels and num(ov,("zone_pool","waiting","broken","touch_no_rejection","rejection_build_held","rejection_built","spaced_rejections","risk_cap_rejections")):
            text+=f" Zone trace: {zone_labels[ov['zone_state']]}; {ov['zone_pool']} zones inspected, {ov['waiting']} waiting, {ov['broken']} broken, {ov['touch_no_rejection']} first touches without rejection, {ov['rejection_build_held']} rejection geometry held, {ov['rejection_built']} built, {ov['spaced_rejections']} after spacing and {ov['risk_cap_rejections']} after the detector cap."
            text+=" This is the finite observed detector slice, not a count of unique missed opportunities or validated trades."
        else:text+=" Zone encounter evidence is unavailable."
    else:text+=" Overlap S/D input and reaction coverage is unavailable for the latest applicable or older records."
    return text+" Missing cycles or unobserved trades cannot prove there was no opportunity. Hazway Auto is separate."

def local_signal_coverage_question(question):
    q=" ".join(re.sub(r"[^a-z0-9 ]+"," ",str(question or "").lower()).split())
    if not re.match(r"^(what|which|how|are|is|why|tell me)\b",q):return False
    if re.search(r"\b(?:open|draw|remove|clear|set|change|place|execute|enter|close|buy|sell|order|deposit|then|and)\b",q):return False
    return bool(re.search(r"\bsignal bot\b",q) and re.search(r"\b(?:armed|arming|coverage|active strategies|strategies active)\b",q))

def local_signal_coverage_answer(sc,now=None):
    from .signal_coverage import current
    c=current(sc.S,time.time() if now is None else now)
    if c["state"]=="unavailable":
        return "No fresh completed Signal Bot scan with arming evidence is available. Gold Auto is separate; missing coverage does not mean no setups."
    if c["state"]=="unarmed":
        return f"The latest completed Signal Bot scan for {c['session']} recorded zero armed strategies. This is not proof that the market had no opportunity. Gold Auto has separate conditions."
    names=c.get("strategies")
    detail=(" Armed: "+", ".join(names[:12])+("." if len(names)<=12 else " (first 12 shown).")) if names else " Exact strategy names were not retained in this scan."
    return f"The latest completed Signal Bot scan for {c['session']} recorded {c['armed']} armed strategies and {c['detected']} detected candidates."+detail+" Detection is not a published trade or profitability proof. Gold Auto is separate."

def trade_room_context(sc,now=None):
    """Same read-only native model as the Trade Room, bounded for Jarvis.
    No provider calls, no raw candle dump, no execution action or strategy change.
    """
    now=time.time() if now is None else now
    try:
        import trade_room as R
        data=R.shared_snapshot(sc.S,now)
        a=data["analysis"];q=data["quote"];f=data["fundamentals"];p=data["poi"];plan=data["shared_plan"]
        return {"state":q.get("state"),"as_of":data.get("as_of"),"source":q.get("source"),
                "quote":q.get("price"),"quote_at":q.get("at"),"structure":data.get("verdict"),"snapshot_id":plan.get("snapshot_id"),"reaction":plan.get("reaction"),
                "amd":{"phase":a.get("amd",{}).get("phase"),"direction":a.get("amd",{}).get("direction"),
                       "reason":a.get("amd",{}).get("reason") or a.get("reason")},
                "poi":{"state":p.get("state"),"next":plan.get("coach"),"selected":plan.get("poi"),"research":plan.get("research_poi"),"zones":p.get("zones",[])[:3]},
                "targets":{"observed_above":a.get("targets",{}).get("observed_above",[])[:2],
                           "observed_below":a.get("targets",{}).get("observed_below",[])[:2],
                           "projected":a.get("targets",{}).get("projected",[])[:2],"shared_plan":plan.get("targets",[])[:4],"draws":plan.get("draws",[])[:3]},
                "fundamental":{"bias":f.get("bias"),"available":f.get("available"),"possible":f.get("possible"),"score":f.get("score")},
                "scanner":data.get("scanner_context",{}),"sessions":data.get("sessions",[])[:3],
                "scope":"Same current Hazway Trade Room observations. Scanner verdicts are recorded evidence; AMD and structural levels are advisory, not orders. Projected levels are hypothetical. Closed quotes only where specified."}
    except Exception:
        return {"state":"unavailable","scope":"Current Trade Room context unavailable. No trade or forecast inferred."}

def local_trade_room_question(question):
    """Only explicit read-only questions about the current workspace context."""
    q=re.sub(r"[^a-z0-9 ]+"," ",str(question or "").lower())
    q=" ".join(q.split())
    if not re.match(r"^(what|what s|whats|which|where|is|are|how|tell me|show me)\b",q):return False
    if re.search(r"\b(?:open|draw|remove|clear|set|change|place|execute|enter|close|buy|sell|order|deposit|then|and)\b",q):return False
    if not re.search(r"\b(?:amd|poi|point of interest|trade room|scanner decision)\b",q):return False
    return bool(re.search(r"\b(?:current|now|today|live|stage|phase|watching|active|status|bias|setup|decision|at the moment)\b",q))

def local_trade_room_answer(sc,now=None,question=None):
    d=trade_room_context(sc,now)
    if d.get("state")!="streaming":
        return "The live Trade Room feed is unavailable or stale. I can't verify the current AMD stage or zone; wait for fresh native data."
    amd=d.get("amd") or {};structure=d.get("structure") or "unknown"
    ans=f"Current structure: {structure}. AMD: {amd.get('phase') or 'indeterminate'}."
    if amd.get("reason"):ans+=" "+str(amd["reason"])[:160]+"."
    z=(d.get("poi") or {}).get("selected")
    if z:
        top=z.get("top");bottom=z.get("bottom")
        if type(top) in (float,int) and type(bottom) in (float,int):
            ans+=f" Selected shared scanner {z.get('side','zone')}: {bottom:.2f}–{top:.2f} USD ({z.get('kind','zone')})."
    else:ans+=" No fresh canonical scanner zone is recorded."
    research=(d.get("poi") or {}).get("research")
    if research:ans+=f" H1 fixed-width FVG research zone: {research['bottom']:.2f}–{research['top']:.2f} USD; not a scanner signal."
    if (d.get("poi") or {}).get("next"):ans+=" "+str(d["poi"]["next"])[:140]
    return ans+" Research only; not a trade instruction."

def quant_readiness(sc):
    try:
        import training_center
        return training_center.readiness(sc.S)["quant_readiness"]
    except Exception:
        return {"live_ready":False,"state":"unavailable","checks":[]}

def local_quant_readiness_question(question):
    q=" ".join(str(question or "").lower().strip().split()).rstrip("?! .")
    return bool(re.fullmatch(r"(?:(?:show(?: me)?|what is|what's) (?:the )?)?(?:quant trader|quant|live trading|real money) readiness",q)
                or re.fullmatch(r"(?:is (?:hazway|the bot|it)|are we) ready (?:for|to start) (?:live trading|real money)",q))

def local_quant_readiness_answer(sc):
    r=quant_readiness(sc)
    if r.get("state")=="unavailable":return "Real-money readiness evidence is unavailable. No clearance can be inferred."
    blockers=[c["name"] for c in r.get("checks",[]) if c.get("ok") is not True]
    return ("Hazway is not cleared for real-money trading. "+str(r.get("modeled_entries",0))+
            " prospective modeled entries; "+str(r.get("research_screen_passes",0))+
            " research cohorts passed the preliminary screen. Remaining evidence: "+("; ".join(blockers) or "independent review")+
            ". A green operational scanner or demo heartbeat does not establish actual fills or a profitable strategy.")

def lookup(sc,name,a,v):
    if name=="project_knowledge":return project(a.get("query"))
    if name=="trade_room_context":return trade_room_context(sc)
    if name=="orderflow_status":return orderflow_status(sc)
    if name=="strategy_evidence":return strategy(v,a.get("strategy"))
    if name=="gold_research":return gold_research(sc,a,v)
    if name=="chart_technical":return technical(sc,a)
    if name=="gold_drivers":
        d=chart.gold(sc,time.time())
        return {"source":"existing scanner news and macro collection, check timestamps","drivers":d.get("drivers"),"news_at":d.get("news_at"),"headlines":[{k:x.get(k) for k in ("title","at")} for x in (d.get("news") or [])[:5]],"events":(d.get("events") or [])[:5]}
    if name=="desk_status":
        area=a.get("area")
        if area=="quant_readiness":return quant_readiness(sc)
        if area=="scan_funnel":return scan_funnel_status(sc)
        if area=="agent_evidence":
            from agent_evidence import report
            from contextlib import closing
            with closing(sc.S.db()) as con:
                con.execute("PRAGMA query_only=ON")
                con.execute("PRAGMA busy_timeout=250")
                result=report(con,list(getattr(sc.S,"DESK_TRANSFERS",())))
            role=str(a.get("role") or "").lower()[:50]
            out={k:result[k] for k in ("cases_examined","role_coverage","forward_integrity","transfer_coverage","scope")}
            if role:out["requested_role"]=result["roles"].get(role)
            return out
        if area=="agents":return {"agents":v.get("agents"),"roster":(sc.desk_health() or [])[:12]}
        if area=="risk":return {"paper_risk":v.get("risk"),"rules":v.get("rules"),"kill":v.get("kill"),"note":"No changes made"}
        if area=="positions":
            return {"paper_open":(v.get("paper_open") or [])[:6],"mt5_reported":bool((v.get("mt5") or {}).get("live")),"note":"Paper positions are simulated; fresh MT5 detail is separate in the scanner."}
        return {"ready":v.get("ready"),"feed":v.get("feed"),"scan_timestamp":v.get("ts"),"session":v.get("session"),"news":v.get("news"),"anomalies":(v.get("anomalies") or [])[:5],"gold_mode":v.get("gold_mode")}
    return {"error":"no such tool"}
