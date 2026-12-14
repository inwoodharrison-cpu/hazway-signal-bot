"""Deterministic offline regression checks for the V18 completion patch.
Uses no live provider credentials, signals or Telegram calls.
"""
def run():
    from opportunity_review import self_test as opportunity_test
    from decision_audit import self_test as decision_test
    from desk_forward import entry_variants,comparison_metrics
    from spot_stream import SpotStream
    counts={"opportunity":opportunity_test(),"decision":decision_test()}
    buy=entry_variants({"side":"BUY","entry":100,"sl":96,"tp1":108,"tp2":112})
    sell=entry_variants({"side":"SELL","entry":100,"sl":104,"tp1":92,"tp2":88})
    assert buy["retracement_25"]["entry"]==99 and buy["retracement_50"]["entry"]==98
    assert sell["retracement_25"]["entry"]==101 and sell["retracement_50"]["entry"]==102
    assert buy["retracement_50"]["sl"]==96 and sell["retracement_50"]["tp2"]==88
    m=comparison_metrics([{"status":"TP2","R":2.25,"cost_R":.25},{"status":"unfilled"},{"status":"data_gap"}])
    assert m["classifiable"]==2 and m["unfilled"]==1 and m["net_R_per_classifiable_candidate"]==1.125 and m["stress_2x_cost_R"]==1
    counts["entry"]=4
    stream=SpotStream();stream.connected=True
    assert stream.ingest({"event":"price","symbol":"XAU/USD","timestamp":100,"price":2500},"XAU/USD",100)
    assert stream.snapshot(115)["fresh"] and not stream.snapshot(116)["fresh"]
    assert not stream.ingest({"event":"price","symbol":"XAU/USD","timestamp":100,"price":2500},"XAU/USD",116)
    assert stream.rejected_prices==1 and stream.last_valid_at==100
    counts["stream"]=4
    import sqlite3
    from training_center import schema
    con=sqlite3.connect(":memory:")
    con.execute("CREATE TABLE training_attempts(day TEXT PRIMARY KEY,started REAL,state TEXT)")
    con.execute("INSERT INTO training_attempts VALUES('2026-12-14',1,'blocked')")
    schema(con);schema(con)
    assert con.execute("SELECT attempts FROM training_attempts").fetchone()[0]==1
    con.close()
    counts["migration"]=1
    from chronological_training import self_test as chronological_test
    counts["chronological"]=chronological_test()
    return counts
