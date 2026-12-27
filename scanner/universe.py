"""Which markets are scanned, what group each belongs to, and what each price source calls it.

OANDA's own instrument list decides what is available: nothing is assumed to exist. Crypto comes from Kraken.
Yahoo is a delayed fallback with no bid/ask, so a market priced from it can be ranked but never ordered.
"""
from dataclasses import dataclass, field

TARGET = 120
GROUPS = ["FX MAJORS", "METALS", "INDICES", "FX CROSSES", "CRYPTO", "ENERGY", "BONDS & SOFTS"]
MAJORS = ("EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "USDCAD", "NZDUSD")
METALS = ("XAU", "XAG", "XPT", "XPD")

# OANDA CFD name -> (our symbol, group, currencies whose news moves it, badge, description)
OANDA_CFD = {
    "NAS100_USD": ("NAS100", "INDICES", ("USD",), "Nasdaq 100"), "SPX500_USD": ("SPX500", "INDICES", ("USD",), "S&P 500"),
    "US30_USD": ("US30", "INDICES", ("USD",), "Dow 30"), "US2000_USD": ("US2000", "INDICES", ("USD",), "Russell 2000"),
    "DE30_EUR": ("GER40", "INDICES", ("EUR",), "DAX 40"), "UK100_GBP": ("UK100", "INDICES", ("GBP",), "FTSE 100"),
    "FR40_EUR": ("FRA40", "INDICES", ("EUR",), "CAC 40"), "EU50_EUR": ("EU50", "INDICES", ("EUR",), "Euro Stoxx 50"),
    "ESPIX_EUR": ("ESP35", "INDICES", ("EUR",), "Spain 35"), "NL25_EUR": ("NETH25", "INDICES", ("EUR",), "Netherlands 25"),
    "CH20_CHF": ("SWI20", "INDICES", ("CHF",), "Swiss 20"), "JP225_USD": ("JPN225", "INDICES", ("JPY", "USD"), "Nikkei 225"),
    "JP225Y_JPY": ("JPN225Y", "INDICES", ("JPY",), "Nikkei 225 (yen)"), "AU200_AUD": ("AUS200", "INDICES", ("AUD",), "ASX 200"),
    "HK33_HKD": ("HK50", "INDICES", ("CNY",), "Hang Seng"), "CN50_USD": ("CHINA50", "INDICES", ("CNY",), "China A50"),
    "CHINAH_HKD": ("CHINAH", "INDICES", ("CNY",), "China H-shares"), "SG30_SGD": ("SG30", "INDICES", ("SGD",), "Singapore 30"),
    "TWIX_USD": ("TWIX", "INDICES", ("USD",), "Taiwan index"), "IN50_USD": ("IN50", "INDICES", ("USD",), "India 50"),
    "WTICO_USD": ("USOIL", "ENERGY", ("USD",), "WTI crude"), "BCO_USD": ("UKOIL", "ENERGY", ("USD",), "Brent crude"),
    "NATGAS_USD": ("NATGAS", "ENERGY", ("USD",), "Natural gas"), "XCU_USD": ("COPPER", "METALS", ("USD", "CNY"), "Copper"),
    "CORN_USD": ("CORN", "BONDS & SOFTS", ("USD",), "Corn"), "WHEAT_USD": ("WHEAT", "BONDS & SOFTS", ("USD",), "Wheat"),
    "SOYBN_USD": ("SOYBEAN", "BONDS & SOFTS", ("USD",), "Soybeans"), "SUGAR_USD": ("SUGAR", "BONDS & SOFTS", ("USD",), "Sugar"),
    "USB02Y_USD": ("US02Y", "BONDS & SOFTS", ("USD",), "US 2Y note"), "USB05Y_USD": ("US05Y", "BONDS & SOFTS", ("USD",), "US 5Y note"),
    "USB10Y_USD": ("US10Y", "BONDS & SOFTS", ("USD",), "US 10Y note"), "USB30Y_USD": ("US30Y", "BONDS & SOFTS", ("USD",), "US 30Y bond"),
    "DE10YB_EUR": ("BUND", "BONDS & SOFTS", ("EUR",), "German bund"), "UK10YB_GBP": ("GILT", "BONDS & SOFTS", ("GBP",), "UK gilt"),
}
METAL_NAME = {"XAU": "Gold", "XAG": "Silver", "XPT": "Platinum", "XPD": "Palladium"}
METAL_BADGE = {"XAU": "Au", "XAG": "Ag", "XPT": "Pt", "XPD": "Pd"}
CCY_SIGN = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "CHF": "₣", "AUD": "A$", "NZD": "N$", "CAD": "C$"}

# Kraken pair -> our symbol. Real volume and a live bid/ask, no key needed.
KRAKEN = {"XBTUSD": ("BTCUSD", "Bitcoin"), "ETHUSD": ("ETHUSD", "Ethereum"), "SOLUSD": ("SOLUSD", "Solana"),
          "XRPUSD": ("XRPUSD", "XRP"), "ADAUSD": ("ADAUSD", "Cardano"), "XDGUSD": ("DOGEUSD", "Dogecoin"),
          "LTCUSD": ("LTCUSD", "Litecoin"), "LINKUSD": ("LINKUSD", "Chainlink"), "AVAXUSD": ("AVAXUSD", "Avalanche"),
          "DOTUSD": ("DOTUSD", "Polkadot"), "BCHUSD": ("BCHUSD", "Bitcoin Cash"), "UNIUSD": ("UNIUSD", "Uniswap"),
          "ATOMUSD": ("ATOMUSD", "Cosmos"), "XLMUSD": ("XLMUSD", "Stellar"), "AAVEUSD": ("AAVEUSD", "Aave"),
          "TRXUSD": ("TRXUSD", "Tron")}
# Only used to fill the list up to TARGET when the broker account offers fewer markets.
RESERVE = {"SUIUSD": "Sui", "NEARUSD": "Near", "HBARUSD": "Hedera", "ETCUSD": "Ethereum Classic", "FILUSD": "Filecoin", "ALGOUSD": "Algorand", "ICPUSD": "Internet Computer",
           "APTUSD": "Aptos", "ARBUSD": "Arbitrum", "OPUSD": "Optimism", "INJUSD": "Injective", "TIAUSD": "Celestia", "FETUSD": "Fetch", "GRTUSD": "The Graph",
           "CRVUSD": "Curve", "LDOUSD": "Lido", "COMPUSD": "Compound", "SNXUSD": "Synthetix", "SANDUSD": "Sandbox", "MANAUSD": "Decentraland", "IMXUSD": "Immutable", "PEPEUSD": "Pepe", "SHIBUSD": "Shiba Inu"}

_YF_CROSS = ("EURGBP EURJPY EURCHF EURAUD EURCAD EURNZD GBPJPY GBPCHF GBPAUD GBPCAD GBPNZD AUDJPY AUDCAD AUDCHF AUDNZD "
             "NZDJPY NZDCAD NZDCHF CADJPY CADCHF CHFJPY USDSGD USDHKD USDNOK USDSEK USDDKK USDMXN USDZAR USDTRY USDPLN "
             "USDHUF USDCZK USDTHB EURNOK EURSEK EURPLN EURHUF EURTRY EURSGD EURZAR GBPSGD GBPZAR GBPPLN SGDJPY "
             "HKDJPY ZARJPY AUDSGD NZDSGD EURCZK EURHKD GBPHKD AUDHKD EURDKK").split()
_YF_CFD = {
    "GC=F": ("XAUUSD", "METALS", ("USD",), "Gold futures"), "SI=F": ("XAGUSD", "METALS", ("USD",), "Silver futures"),
    "PL=F": ("XPTUSD", "METALS", ("USD",), "Platinum futures"), "PA=F": ("XPDUSD", "METALS", ("USD",), "Palladium futures"),
    "HG=F": ("COPPER", "METALS", ("USD", "CNY"), "Copper futures"),
    "NQ=F": ("NAS100", "INDICES", ("USD",), "Nasdaq futures"), "ES=F": ("SPX500", "INDICES", ("USD",), "S&P futures"),
    "YM=F": ("US30", "INDICES", ("USD",), "Dow futures"), "RTY=F": ("US2000", "INDICES", ("USD",), "Russell futures"),
    "^GDAXI": ("GER40", "INDICES", ("EUR",), "DAX 40"), "^FTSE": ("UK100", "INDICES", ("GBP",), "FTSE 100"),
    "^FCHI": ("FRA40", "INDICES", ("EUR",), "CAC 40"), "^STOXX50E": ("EU50", "INDICES", ("EUR",), "Euro Stoxx 50"),
    "^IBEX": ("ESP35", "INDICES", ("EUR",), "Spain 35"), "^AEX": ("NETH25", "INDICES", ("EUR",), "Netherlands 25"),
    "^SSMI": ("SWI20", "INDICES", ("CHF",), "Swiss 20"), "NKD=F": ("JPN225", "INDICES", ("JPY", "USD"), "Nikkei futures"),
    "^AXJO": ("AUS200", "INDICES", ("AUD",), "ASX 200"), "^HSI": ("HK50", "INDICES", ("CNY",), "Hang Seng"),
    "^NSEI": ("IN50", "INDICES", ("USD",), "India 50"),
    "CL=F": ("USOIL", "ENERGY", ("USD",), "WTI futures"), "BZ=F": ("UKOIL", "ENERGY", ("USD",), "Brent futures"),
    "NG=F": ("NATGAS", "ENERGY", ("USD",), "Natural gas futures"), "HO=F": ("HEATOIL", "ENERGY", ("USD",), "Heating oil futures"),
    "RB=F": ("GASOLINE", "ENERGY", ("USD",), "Gasoline futures"),
    "ZC=F": ("CORN", "BONDS & SOFTS", ("USD",), "Corn futures"), "ZW=F": ("WHEAT", "BONDS & SOFTS", ("USD",), "Wheat futures"),
    "ZS=F": ("SOYBEAN", "BONDS & SOFTS", ("USD",), "Soybean futures"), "SB=F": ("SUGAR", "BONDS & SOFTS", ("USD",), "Sugar futures"),
    "KC=F": ("COFFEE", "BONDS & SOFTS", ("USD",), "Coffee futures"),
    "CT=F": ("COTTON", "BONDS & SOFTS", ("USD",), "Cotton futures"), "ZN=F": ("US10Y", "BONDS & SOFTS", ("USD",), "US 10Y futures"),
    "ZB=F": ("US30Y", "BONDS & SOFTS", ("USD",), "US 30Y futures"), "ZF=F": ("US05Y", "BONDS & SOFTS", ("USD",), "US 5Y futures"),
}


@dataclass
class Market:
    sym: str
    group: str
    source: str               # oanda | kraken | yahoo
    code: str                 # the source's own name
    name: str
    currencies: tuple
    badge: str = ""
    digits: int = 5
    bars: dict = field(default_factory=dict)      # minutes -> list of closed bars (t,o,h,l,c,v), oldest first
    fetched: dict = field(default_factory=dict)   # minutes -> boundary the last good download covered
    quote: dict | None = None                     # bid, ask, mid, ts, tradeable (bid/ask None when the source has none)

    @property
    def always_open(self):
        return self.group == "CRYPTO"


def badge_for(sym, group):
    if group == "METALS" and sym[:3] in METAL_BADGE:
        return METAL_BADGE[sym[:3]]
    if group == "CRYPTO":
        return {"BTCUSD": "₿", "ETHUSD": "Ξ"}.get(sym, sym[:2].title())
    if group.startswith("FX"):
        quote = sym[3:]
        return CCY_SIGN.get(quote if sym.startswith("USD") else sym[:3], sym[:2])
    return {"INDICES": "Ix", "ENERGY": "Oi", "BONDS & SOFTS": "Cm", "METALS": "Cu"}.get(group, sym[:2])


def _priority(m):
    """Lower comes first when the list has to be cut to TARGET."""
    if m.code in RESERVE and m.source == "kraken": return 9
    if m.group == "FX MAJORS": return 0
    if m.group == "METALS" and (m.sym.endswith("USD") or m.sym == "COPPER"): return 1
    if m.group in ("INDICES", "ENERGY"): return 2
    if m.group == "CRYPTO": return 3
    core = {"EUR", "GBP", "USD", "JPY", "AUD", "NZD", "CAD", "CHF"}
    if m.group == "FX CROSSES": return 4 if set(m.currencies) <= core else 6
    return 5 if m.group == "BONDS & SOFTS" else 7


def from_oanda(instruments):
    out = []
    for x in instruments or []:
        code = x.get("name") or ""
        digits = int(x.get("displayPrecision") or 5)
        if code in OANDA_CFD:
            sym, group, ccy, name = OANDA_CFD[code]
        elif code.count("_") == 1 and all(len(p) == 3 for p in code.split("_")):
            a, b = code.split("_")
            sym = a + b
            if a in METALS:
                if b in METALS: continue                    # gold priced in silver is a ratio, not a market to trade here
                group, ccy, name = "METALS", (b,), f"{METAL_NAME[a]} in {b}"
            elif a in ("BTC", "ETH", "LTC", "BCH"):
                continue                                    # Kraken supplies crypto, with real volume
            elif x.get("type") == "CURRENCY":
                group = "FX MAJORS" if sym in MAJORS else "FX CROSSES"
                ccy, name = (a, b), f"{a}/{b}"
            else:
                continue
        else:
            continue
        out.append(Market(sym, group, "oanda", code, name, tuple(ccy), badge_for(sym, group), digits))
    return out


def kraken_ws(sym):
    """Kraken WebSocket v2 name for one of our USD coin symbols: BTCUSD -> BTC/USD."""
    return (sym[:-3] + "/USD") if sym.endswith("USD") and len(sym) > 3 else sym


def from_kraken():
    return [Market(sym, "CRYPTO", "kraken", code, name, ("USD",), badge_for(sym, "CRYPTO"), 5) for code, (sym, name) in {**KRAKEN, **{c: (c, n) for c, n in RESERVE.items()}}.items()]


def from_yahoo():
    out = []
    for s in MAJORS + tuple(_YF_CROSS):
        group = "FX MAJORS" if s in MAJORS else "FX CROSSES"
        out.append(Market(s, group, "yahoo", s + "=X", f"{s[:3]}/{s[3:]}", (s[:3], s[3:]), badge_for(s, group), 3 if s.endswith("JPY") else 5))
    for code, (sym, group, ccy, name) in _YF_CFD.items():
        out.append(Market(sym, group, "yahoo", code, name, ccy, badge_for(sym, group), 2))
    return out


def select(markets, target=TARGET):
    """At most `target` markets, one per symbol, most traded first."""
    seen, out = set(), []
    for m in sorted(markets, key=lambda m: (_priority(m), m.sym)):
        if m.sym not in seen:
            seen.add(m.sym); out.append(m)
    return out[:target]
