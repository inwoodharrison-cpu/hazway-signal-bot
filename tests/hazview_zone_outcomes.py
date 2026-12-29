"""The Gold call markers window shows how entering at each zone touch would have gone."""
from playwright.sync_api import sync_playwright
from hazview_mobile_browser import load
SUMMARY = {"rule":"entry at the touch, stop 1.0 past the zone (at least 1.5 risk), target 2.0R, give up after 12h; a candle reaching both counts as the stop",
  "all_touches":{"touches":12,"finished":10,"win_rate":.6,"avg_r":.8,"avg_mfe_r":1.4,"avg_mae_r":.7},
  "later_confirmed":{"touches":5,"finished":4,"win_rate":.75,"avg_r":1.25,"avg_mfe_r":1.9,"avg_mae_r":.5},
  "never_confirmed":{"touches":7,"finished":6,"win_rate":.5,"avg_r":.33,"avg_mfe_r":1.1,"avg_mae_r":.9}}
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(viewport={"width":1366,"height":850})
    load(page, lambda pg: pg.route("**/api/zone-watch-outcomes", lambda r: r.fulfill(json=SUMMARY)))
    page.evaluate("TVCmd('gold call markers')")
    page.wait_for_function("document.querySelector('#watchOutcomes span') && /Never confirmed/.test(document.querySelector('#watchOutcomes span').textContent)", timeout=15000)
    t = page.inner_text("#watchOutcomes")
    assert "All touches: 12 touches, 10 finished, 60% reached the target, average +0.8R" in t, t
    assert "nothing is traded from this" in t.lower()
    print("PASS zone touch outcomes show in the Gold call markers window")
    b.close()
