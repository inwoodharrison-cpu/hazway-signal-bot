"""Download hourly bid and ask history for the Strategy Lab study (Dukascopy, free, no key).

    python tools/fetch_h1.py OUTPUT_FOLDER

One pickle per market: (group, bid rows, ask rows), rows = (time, open, high, low, close, volume). Having both sides means the
study pays the spread that was really there, hour by hour, instead of an assumed one.
"""
import datetime as dt
import logging
import os
import pickle
import sys
import time
from concurrent.futures import ThreadPoolExecutor

FX = {"FX MAJORS": "EURUSD GBPUSD USDJPY USDCHF AUDUSD USDCAD NZDUSD",
      "FX CROSSES": "EURGBP EURJPY EURCHF EURAUD EURCAD EURNZD GBPJPY GBPCHF GBPAUD GBPCAD GBPNZD AUDJPY AUDCAD AUDNZD AUDCHF NZDJPY CADJPY CHFJPY NZDCAD CADCHF"}
CFD = {"METALS": {"XAUUSD": "XAU-USD", "XAGUSD": "XAG-USD", "COPPER": "COPPER.CMD-USD", "XPTUSD": "XPT.CMD-USD"},
       "INDICES": {"SPX500": "USA500.IDX-USD", "NAS100": "USATECH.IDX-USD", "US30": "USA30.IDX-USD", "GER40": "DEU.IDX-EUR", "UK100": "GBR.IDX-GBP",
                   "JPN225": "JPN.IDX-JPY", "EU50": "EUS.IDX-EUR", "FRA40": "FRA.IDX-EUR", "AUS200": "AUS.IDX-AUD", "HK50": "HKG.IDX-HKD"},
       "ENERGY": {"USOIL": "LIGHT.CMD-USD", "UKOIL": "BRENT.CMD-USD", "NATGAS": "GAS.CMD-USD"},
       "CRYPTO": {"BTCUSD": "BTC-USD", "ETHUSD": "ETH-USD", "LTCUSD": "LTC-USD"}}
JOBS = [(g, s, f"{s[:3]}-{s[3:]}") for g, v in FX.items() for s in v.split()] + [(g, s, c) for g, d in CFD.items() for s, c in d.items()]


# The rest of what the live bot trades through OANDA, where Dukascopy has it. OANDA only: Kraken coins are not in the live Lab.
MORE = {"FX CROSSES": {x: f"{x[:3]}-{x[3:]}" for x in ("SGDJPY HKDJPY USDHKD USDTRY NZDHKD EURTRY CHFZAR USDNOK USDZAR EURNOK CHFHKD NZDSGD CADHKD EURZAR NZDCHF CADSGD AUDHKD GBPZAR AUDSGD USDDKK EURHKD "
                           "EURSEK USDHUF USDPLN ZARJPY GBPHKD USDSGD USDSEK USDMXN USDCZK SGDCHF GBPSGD EURCZK TRYJPY EURSGD EURPLN GBPPLN EURDKK EURHUF USDTHB USDCNH").split()},
        "METALS": {"XPDUSD": "XPD.CMD-USD", **{"XAG" + c: "XAG-" + c for c in "AUD CAD HKD CHF GBP EUR".split()}},
        "INDICES": {"NETH25": "NLD.IDX-EUR", "SWI20": "CHE.IDX-CHF", "ESP35": "ESP.IDX-EUR", "US2000": "USSC2000.IDX-USD", "SG30": "SGD.IDX-SGD", "CHINA50": "CHI.IDX-USD"},
        "BONDS & SOFTS": {"SOYBEAN": "SOYBEAN.CMD-USX", "SUGAR": "SUGAR.CMD-USD"}}
JOBS += [(g, s, c) for g, d in MORE.items() for s, c in d.items()]


def one(job, folder, first=2015):
    import dukascopy_python as D
    logging.getLogger("dukascopy").setLevel(logging.ERROR)
    g, s, c = job; f = os.path.join(folder, s + ".pkl")
    if os.path.exists(f): return
    today, sides = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0), []
    for side in (D.OfferSide.BID, D.OfferSide.ASK):
        rows = []
        for y in range(first, today.year + 1):
            err = None
            for k in range(5):
                try:
                    rows += [(int(x.timestamp.timestamp()), x.open, x.high, x.low, x.close, x.volume)
                             for x in D.fetch_candles(c, 1, D.TimeUnit.HOUR, side, dt.datetime(y, 1, 1), min(dt.datetime(y + 1, 1, 1), today))]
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
