"""Download hourly bid and ask history for the Strategy Lab study, from OANDA (needs the OANDA token).

    python tools/fetch_h1.py OUTPUT_FOLDER

One pickle per market: (group, bid rows, ask rows), rows = (time, open, high, low, close, volume). Having both sides means the
study pays the spread that was really there, hour by hour, instead of an assumed one.
"""
import datetime as dt
import os
import pickle
import sys
import time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FX = {"FX MAJORS": "EURUSD GBPUSD USDJPY USDCHF AUDUSD USDCAD NZDUSD",
      "FX CROSSES": "EURGBP EURJPY EURCHF EURAUD EURCAD EURNZD GBPJPY GBPCHF GBPAUD GBPCAD GBPNZD AUDJPY AUDCAD AUDNZD AUDCHF NZDJPY CADJPY CHFJPY NZDCAD CADCHF"}
CFD = {"METALS": {"XAUUSD": "XAU_USD", "XAGUSD": "XAG_USD", "COPPER": "XCU_USD", "XPTUSD": "XPT_USD", "XPDUSD": "XPD_USD",
                  **{"XAG" + c: "XAG_" + c for c in "AUD CAD HKD CHF GBP EUR".split()}},
       "INDICES": {"SPX500": "SPX500_USD", "NAS100": "NAS100_USD", "US30": "US30_USD", "GER40": "DE30_EUR", "UK100": "UK100_GBP",
                   "JPN225": "JP225_USD", "EU50": "EU50_EUR", "FRA40": "FR40_EUR", "AUS200": "AU200_AUD", "HK50": "HK33_HKD",
                   "NETH25": "NL25_EUR", "SWI20": "CH20_CHF", "ESP35": "ESPIX_EUR", "US2000": "US2000_USD", "SG30": "SG30_SGD", "CHINA50": "CN50_USD"},
       "ENERGY": {"USOIL": "WTICO_USD", "UKOIL": "BCO_USD", "NATGAS": "NATGAS_USD"},
       "CRYPTO": {"BTCUSD": "BTC_USD", "ETHUSD": "ETH_USD", "LTCUSD": "LTC_USD"},
       "BONDS & SOFTS": {"SOYBEAN": "SOYBN_USD", "SUGAR": "SUGAR_USD"}}
MORE = {"FX CROSSES": ("SGDJPY HKDJPY USDHKD USDTRY NZDHKD EURTRY CHFZAR USDNOK USDZAR EURNOK CHFHKD NZDSGD CADHKD EURZAR NZDCHF CADSGD AUDHKD GBPZAR AUDSGD USDDKK EURHKD "
                       "EURSEK USDHUF USDPLN ZARJPY GBPHKD USDSGD USDSEK USDMXN USDCZK SGDCHF GBPSGD EURCZK TRYJPY EURSGD EURPLN GBPPLN EURDKK EURHUF USDTHB USDCNH").split()}
JOBS = [(g, s, f"{s[:3]}_{s[3:]}") for d in (FX, MORE) for g, v in d.items() for s in (v.split() if isinstance(v, str) else v)]
JOBS += [(g, s, c) for g, d in CFD.items() for s, c in d.items()]


def one(job, folder, first=2015):
    import oanda_data as OD
    g, s, c = job; f = os.path.join(folder, s + ".pkl")
    if os.path.exists(f): return
    now, sides = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0), []
    for price in ("B", "A"):
        rows = []
        for y in range(first, now.year + 1):
            err = None
            for k in range(5):
                try:
                    start = dt.datetime(y, 1, 1, tzinfo=dt.timezone.utc)
                    rows += [(x["time"], x["open"], x["high"], x["low"], x["close"], x["volume"])
                             for x in OD.candles(c, 60, start, min(start.replace(year=y + 1), now), price=price)]
                    err = None; break
                except Exception as e: err = repr(e)[:90]; time.sleep(3 * (k + 1))
            if err: print("missing", s, y, err, flush=True)
        sides.append(rows)
    if min(map(len, sides)) < 5000: print("too little data, left out", s, len(sides[0]), flush=True); return
    with open(f, "wb") as h: pickle.dump((g, *sides), h)
    print(s, len(sides[0]), len(sides[1]), flush=True)


if __name__ == "__main__":
    os.makedirs(sys.argv[1], exist_ok=True)
    with ThreadPoolExecutor(8) as p: list(p.map(lambda j: one(j, sys.argv[1]), JOBS))
    print("ALL DONE", flush=True)
