# HazView voice capability vocabulary
This is a map of actual in-app controls, not a claim that HazView implements every TradingView feature. Chart annotations use confirmed candles and do not place trades. The installed menu/tool and indicator catalog is provided to Jarvis at request time so future library additions are recognised by name.

| Typical spoken terms | Actual local action |
|---|---|
| trend line, rising support / falling resistance | intact confirmed swing-based trend lines |
| order blocks (OB), bullish/bearish blocks | last opposite candle before confirmed displacement / structure break; intact zones |
| fair value gap, FVG, imbalance; inverse FVG / IFVG | three-candle gap; inverse gap after a closed-through original gap |
| supply/demand, support/resistance, S/R, key zones | confirmed bases, swings and clusters |
| BOS, break of structure; CHoCH, MSS, change of character | confirmed close through a known swing; opposite direction break for structure change |
| liquidity, equal highs/lows; liquidity sweeps, stop hunts | untouched liquidity levels versus wick beyond a confirmed swing with close back inside |
| HH/HL/LH/LL, swing highs/lows | labelled confirmed pivots |
| premium/discount/equilibrium, dealing range | recent confirmed swing midpoint, upper/lower halves |
| Fib, Fibonacci retracement, golden pocket | price-swing anchored retracement and fib-entry overlay |
| channels, ray, pitchfork, Gann, ruler, rectangle, anchored VWAP, range volume profile, Elliott or XABCD | select the exact installed drawing tool; tools needing points wait for a placement rather than inventing anchors |
| SMA/EMA/WMA/HMA, Bollinger/Keltner/Donchian, Supertrend, Ichimoku, SAR, RSI, MACD, Stochastic, ATR, CCI, ROC, ADX/DMI, Williams %R, daily pivots, sessions, Hazway indicators | direct installed indicator catalog lookup and add/remove |
| Chart type, market, timeframe, layout, replay, compare, watchlist, alerts, screener, object tree, data window, drawing tools, templates, tests, scripts, reports, paper account | actual workspace panel/control, no completion narration |
| Settings: candles, status line, scales and lines, canvas, looks; price line, OHLC, volume, log/percent, countdown, session shading, grid, watermark, text size, decimals, time zone, crosshair, colours | actual chart settings subtab and switches; direct changes save, or explicit Save/Cancel in an open editor |

Sources consulted for terminology and UI coverage:
- TradingView [drawing tools](https://www.tradingview.com/support/solutions/43000703396-drawing-tools-available-on-tradingview/)
- TradingView [chart configuration](https://www.tradingview.com/support/solutions/43000748166-how-to-configure-your-supercharts/)
- TradingView [technical analysis essentials](https://www.tradingview.com/support/solutions/43000759577-the-technical-analysis-essentials-with-tradingview/)
- TradingView [layouts](https://www.tradingview.com/support/solutions/43000746975-tradingview-layouts-a-quick-guide/)
- TradingView [indicator tools](https://www.tradingview.com/support/solutions/43000543626-tradingview-indicators-simple-steps-to-get-started/)

The SMC/ICT labels above describe HazView's own deterministic annotation rules. They are not evidence of an edge or a prediction, and none grants authority to place real orders.
