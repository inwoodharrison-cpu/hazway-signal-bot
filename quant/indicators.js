/* Built-in indicators. Each is ordinary Pine that runs in HazView's own engine, so any of them can be opened and edited. */
const INDICATORS = (() => {
  const I = (id, group, name, body, overlay = true) => ({ id: 'b-' + id, group, name, code: `//@version=6\nindicator("${name}", overlay=${overlay})\n${body}\n` });
  const ma = (id, fn, name) => I(id, 'Moving averages', name, `len = input.int(50, "Length", minval=1)\nplot(ta.${fn}(close, len), "${name}", color=#2962ff, linewidth=2)`);
  return [
    { id: 'b-sdp', group: 'Hazway', name: 'Hazway SDP Plus', about: 'S support · R resistance · 1 base + separate holds, capped at 5 · SWEEP wick rejection · FLIP retest after break', file: 'lib/sdp-levels.txt' },
    { id: 'b-liq', group: 'Supply, demand and liquidity', name: 'Liquidity + Supply/Demand (BSL / SSL)', about: 'Buy-side and sell-side liquidity pools at equal highs and lows, sweeps when price takes them, and supply and demand zones only where the 4-hour chart has already turned price back at least twice (they vanish once broken)', file: 'lib/hazway-liquidity-sd.txt' },
    { id: 'b-struct', group: 'Supply, demand and liquidity', name: 'Market structure (BOS / CHoCH)', about: 'Swing highs and lows labelled HH HL LH LL, break of structure when the trend continues, change of character when it flips', file: 'lib/hazway-structure.txt' },
    { id: 'b-sesr', group: 'Supply, demand and liquidity', name: 'Session highs and lows (Asia, London, New York)', about: 'The range each session has made so far, to trade sweeps and breaks of', file: 'lib/hazway-sessions-range.txt' },
    { id: 'b-sdp7', group: 'Hazway', name: 'SDP V7', about: 'Your own indicator', file: 'lib/sdp-v7.txt' },
    { id: 'b-map', group: 'Hazway', name: 'XAU Map V4 Plus', about: 'Your own indicator (final version, from TradingView). The 1 minute sniper part needs 1 minute history, so it stays empty here', file: 'lib/xau-map-v4.txt' },
    { id: 'b-tp', group: 'Hazway', name: 'Hazway TP', about: 'Your own indicator, the final TP version (hazway TP v59)', file: 'lib/hazway-tp.txt' },
    { id: 'b-conf', group: 'Hazway', name: 'Hazway Confluence', about: 'Your own indicator, final version (v5)', file: 'lib/hazway-confluence.txt' },
    { id: 'b-zsdp', group: 'Hazway', name: 'Hazway Zones + SDP', about: 'Your own indicator: zones, sweeps and flips with SDP', file: 'lib/hazway-zones-sdp.txt' },
    { id: 'b-keylv', group: 'Hazway', name: 'Hazway Key Levels Live', about: 'Your own indicator, final version (v24)', file: 'lib/hazway-key-levels.txt' },
    { id: 'b-gpro', group: 'Hazway', name: 'Hazway Gold Pro', about: 'Your own indicator. Runs on every timeframe; its rules were tuned on 5 minute gold', file: 'lib/hazway-gold-pro.txt' },
    { id: 'b-scalp', group: 'Hazway', name: 'Hazway Pro Scalper', about: 'Your own indicator, final version (v3)', file: 'lib/hazway-pro-scalper.txt' },
    { id: 'b-fusion', group: 'Hazway', name: 'Hazway Fusion', about: 'Your own indicator, final version (backtest audit build)', file: 'lib/hazway-fusion.txt' },
    { id: 'b-pull', group: 'Hazway', name: 'Hazway 15m Trend Pullback', about: 'Your own indicator', file: 'lib/hazway-trend-pullback.txt' },
    { id: 'b-livepct', group: 'Hazway', name: 'Hazway Live %', about: 'Your own indicator', file: 'lib/hazway-live-pct.txt' },
    { id: 'b-sdpbot', group: 'Hazway', name: 'Hazway SDP Bot', about: 'Your own indicator, the one that feeds the signal bot', file: 'lib/hazway-sdp-bot.txt' },
    ma('sma', 'sma', 'Simple moving average'), ma('ema', 'ema', 'Exponential moving average'), ma('wma', 'wma', 'Weighted moving average'), ma('hma', 'hma', 'Hull moving average'),
    I('emas', 'Moving averages', 'EMA 20 / 50 / 200', `plot(ta.ema(close, 20), "EMA 20", color=#2962ff)\nplot(ta.ema(close, 50), "EMA 50", color=#ff9800)\nplot(ta.ema(close, 200), "EMA 200", color=#ab47bc, linewidth=2)`),
    I('bb', 'Bands and channels', 'Bollinger Bands', `len = input.int(20, "Length", minval=2)\nm = input.float(2.0, "Deviations", step=0.1)\n[basis, up, dn] = ta.bb(close, len, m)\nplot(basis, "Middle", color=#ff9800)\nplot(up, "Upper", color=#2962ff)\nplot(dn, "Lower", color=#2962ff)`),
    I('kc', 'Bands and channels', 'Keltner Channels', `len = input.int(20, "Length", minval=1)\nm = input.float(2.0, "Multiplier", step=0.1)\nb = ta.ema(close, len)\nr = ta.atr(len)\nplot(b, "Middle", color=#2962ff)\nplot(b + m * r, "Upper", color=#2962ff)\nplot(b - m * r, "Lower", color=#2962ff)`),
    I('dc', 'Bands and channels', 'Donchian Channels', `len = input.int(20, "Length", minval=1)\nu = ta.highest(high, len)\nl = ta.lowest(low, len)\nplot(u, "Upper", color=#2962ff)\nplot(l, "Lower", color=#2962ff)\nplot((u + l) / 2, "Middle", color=#ff9800)`),
    I('st', 'Trend', 'Supertrend', `m = input.float(3.0, "Factor", step=0.1)\nlen = input.int(10, "ATR length", minval=1)\n[line, dir] = ta.supertrend(m, len)\nplot(dir < 0 ? line : na, "Up", color=#089981, style=plot.style_linebr, linewidth=2)\nplot(dir > 0 ? line : na, "Down", color=#f23645, style=plot.style_linebr, linewidth=2)`),
    I('ichi', 'Trend', 'Ichimoku', `mid(n) => (ta.highest(high, n) + ta.lowest(low, n)) / 2\nc = mid(9)\nb = mid(26)\nplot(c, "Conversion", color=#2962ff)\nplot(b, "Base", color=#b71c1c)\nplot((c + b) / 2, "Lead A", color=#089981, offset=26)\nplot(mid(52), "Lead B", color=#f23645, offset=26)`),
    I('sar', 'Trend', 'Parabolic SAR', `plot(ta.sar(0.02, 0.02, 0.2), "SAR", color=#2962ff, style=plot.style_cross)`),
    I('pivots', 'Levels', 'Daily pivot points', `[h, l, c] = request.security(syminfo.tickerid, "D", [high[1], low[1], close[1]], lookahead=barmerge.lookahead_on)\np = (h + l + c) / 3\nplot(p, "Pivot", color=#ff9800, style=plot.style_linebr)\nplot(2 * p - l, "R1", color=#f23645, style=plot.style_linebr)\nplot(2 * p - h, "S1", color=#089981, style=plot.style_linebr)\nplot(p + (h - l), "R2", color=#f23645, style=plot.style_linebr)\nplot(p - (h - l), "S2", color=#089981, style=plot.style_linebr)`),
    I('pdhl', 'Levels', 'Previous day high and low', `[h, l] = request.security(syminfo.tickerid, "D", [high[1], low[1]], lookahead=barmerge.lookahead_on)\nplot(h, "Previous high", color=#f23645, style=plot.style_linebr)\nplot(l, "Previous low", color=#089981, style=plot.style_linebr)`),
    I('swing', 'Levels', 'Support and resistance', `n = input.int(10, "Bars each side", minval=2)\nph = ta.pivothigh(high, n, n)\npl = ta.pivotlow(low, n, n)\nvar float r = na\nvar float s = na\nif not na(ph)\n    r := ph\nif not na(pl)\n    s := pl\nplot(r, "Resistance", color=#f23645, style=plot.style_linebr, linewidth=2)\nplot(s, "Support", color=#089981, style=plot.style_linebr, linewidth=2)`),
    I('fvg', 'Levels', 'Fair value gaps', `up = low > high[2] and close[1] > high[2]\ndn = high < low[2] and close[1] < low[2]\nif up\n    box.new(bar_index - 2, low, bar_index + 12, high[2], bgcolor=color.new(#089981, 80), border_color=color.new(#089981, 60))\nif dn\n    box.new(bar_index - 2, low[2], bar_index + 12, high, bgcolor=color.new(#f23645, 80), border_color=color.new(#f23645, 60))`),
    I('sess', 'Levels', 'Trading sessions', `asia = not na(time(timeframe.period, "0000-0700", "Europe/London"))\nlon = not na(time(timeframe.period, "0700-1200", "Europe/London"))\nny = not na(time(timeframe.period, "1300-1700", "Europe/London"))\nbgcolor(asia ? color.new(#ab47bc, 93) : lon ? color.new(#2962ff, 93) : ny ? color.new(#ff9800, 93) : na)`),
    I('rsi', 'Oscillators', 'Relative strength index', `len = input.int(14, "Length", minval=1)\nplot(ta.rsi(close, len), "RSI", color=#7e57c2, linewidth=2)\nhline(70, "Overbought", color=#787b86)\nhline(50, "Middle", color=#787b86)\nhline(30, "Oversold", color=#787b86)`, false),
    I('macd', 'Oscillators', 'MACD', `[m, s, h] = ta.macd(close, 12, 26, 9)\nplot(h, "Histogram", color=h >= 0 ? #26a69a : #ef5350, style=plot.style_columns)\nplot(m, "MACD", color=#2962ff)\nplot(s, "Signal", color=#ff6d00)`, false),
    I('stoch', 'Oscillators', 'Stochastic', `k = ta.sma(ta.stoch(close, high, low, 14), 3)\nplot(k, "%K", color=#2962ff)\nplot(ta.sma(k, 3), "%D", color=#ff6d00)\nhline(80)\nhline(20)`, false),
    I('atr', 'Oscillators', 'Average true range', `plot(ta.atr(input.int(14, "Length", minval=1)), "ATR", color=#f23645)`, false),
    I('cci', 'Oscillators', 'Commodity channel index', `plot(ta.cci(hlc3, 20), "CCI", color=#2962ff)\nhline(100)\nhline(-100)`, false),
    I('mom', 'Oscillators', 'Momentum', `plot(ta.mom(close, input.int(10, "Length", minval=1)), "Momentum", color=#2962ff)\nhline(0)`, false),
    I('roc', 'Oscillators', 'Rate of change', `plot(ta.roc(close, input.int(9, "Length", minval=1)), "ROC", color=#2962ff)\nhline(0)`, false),
    I('wpr', 'Oscillators', 'Williams %R', `plot(ta.wpr(14), "%R", color=#7e57c2)\nhline(-20)\nhline(-80)`, false),
    I('adx', 'Oscillators', 'ADX and DMI', `[plus, minus, adx] = ta.dmi(14, 14)\nplot(adx, "ADX", color=#f50057)\nplot(plus, "+DI", color=#2962ff)\nplot(minus, "-DI", color=#ff6d00)`, false),
    I('ribbon', 'Trend', 'EMA ribbon', `c = ta.ema(close, 21)\nplot(ta.ema(close, 8), "8", color=#26a69a)\nplot(ta.ema(close, 13), "13", color=#26a69a)\nplot(c, "21", color=#4caf50)\nplot(ta.ema(close, 34), "34", color=#ff9800)\nplot(ta.ema(close, 55), "55", color=#f23645)\nbgcolor(ta.ema(close, 8) > ta.ema(close, 55) ? color.new(#26a69a, 94) : color.new(#f23645, 94))`),
    I('trend', 'Trend', 'Trend direction (EMA 50 / 200)', `fast = ta.ema(close, input.int(50, "Fast", minval=1))\nslow = ta.ema(close, input.int(200, "Slow", minval=2))\nup = fast > slow\nplot(fast, "Fast", color=up ? #089981 : #f23645, linewidth=2)\nplot(slow, "Slow", color=#787b86, linewidth=2)\nbgcolor(up ? color.new(#089981, 93) : color.new(#f23645, 93))\nplotshape(ta.crossover(fast, slow), "Golden cross", shape.triangleup, location.belowbar, color=#089981)\nplotshape(ta.crossunder(fast, slow), "Death cross", shape.triangledown, location.abovebar, color=#f23645)`),
    I('tstr', 'Trend', 'Trend strength (ADX background)', `[plus, minus, adx] = ta.dmi(14, 14)\nstrong = adx > input.int(25, "Strong above", minval=1)\nbgcolor(strong ? (plus > minus ? color.new(#089981, 88) : color.new(#f23645, 88)) : color.new(#787b86, 95))\nplot(ta.ema(close, 50), "EMA 50", color=#2962ff)`),
    I('linreg', 'Trend', 'Linear regression channel', `len = input.int(100, "Length", minval=5)\nm = input.float(2.0, "Deviations", step=0.1)\nmid = ta.linreg(close, len, 0)\nd = ta.stdev(close, len) * m\nplot(mid, "Middle", color=#2962ff, linewidth=2)\nplot(mid + d, "Upper", color=#f23645)\nplot(mid - d, "Lower", color=#089981)`),
    I('chand', 'Trend', 'Chandelier exit (trailing stop)', `len = input.int(22, "Length", minval=1)\nm = input.float(3.0, "ATR multiplier", step=0.1)\nlong = ta.highest(high, len) - ta.atr(len) * m\nshort = ta.lowest(low, len) + ta.atr(len) * m\nplot(long, "Long stop", color=#089981)\nplot(short, "Short stop", color=#f23645)`),
    I('macross', 'Trend', 'Moving average cross signals', `f = ta.ema(close, input.int(9, "Fast", minval=1))\ns = ta.ema(close, input.int(21, "Slow", minval=2))\nplot(f, "Fast", color=#2962ff)\nplot(s, "Slow", color=#ff9800)\nbuy = ta.crossover(f, s)\nsell = ta.crossunder(f, s)\nplotshape(buy, "Buy", shape.triangleup, location.belowbar, color=#089981)\nplotshape(sell, "Sell", shape.triangledown, location.abovebar, color=#f23645)\nalertcondition(buy, "Buy", "Fast crossed above slow")\nalertcondition(sell, "Sell", "Fast crossed below slow")`),
    I('dcbreak', 'Trend', 'Breakout signals (Donchian)', `len = input.int(20, "Length", minval=2)\nu = ta.highest(high, len)[1]\nl = ta.lowest(low, len)[1]\nplot(u, "High", color=#089981)\nplot(l, "Low", color=#f23645)\nplotshape(close > u, "Breakout up", shape.triangleup, location.belowbar, color=#089981)\nplotshape(close < l, "Breakout down", shape.triangledown, location.abovebar, color=#f23645)`),
    I('vwap', 'Volume', 'VWAP', `plot(ta.vwap(hlc3), "VWAP", color=#ff9800, linewidth=2)`),
    I('obv', 'Volume', 'On balance volume', `o = ta.obv\nplot(o, "OBV", color=#2962ff)\nplot(ta.ema(o, 21), "Signal", color=#ff9800)`, false),
    I('mfi', 'Volume', 'Money flow index', `plot(ta.mfi(hlc3, input.int(14, "Length", minval=1)), "MFI", color=#7e57c2)\nhline(80)\nhline(20)`, false),
    I('vol', 'Volume', 'Volume with average', `plot(volume, "Volume", color=close >= open ? color.new(#26a69a, 40) : color.new(#ef5350, 40), style=plot.style_columns)\nplot(ta.sma(volume, input.int(20, "Average", minval=1)), "Average", color=#ff9800)`, false),
    I('srsi', 'Oscillators', 'Stochastic RSI', `r = ta.rsi(close, 14)\nk = ta.sma(ta.stoch(r, r, r, 14), 3)\nplot(k, "%K", color=#2962ff)\nplot(ta.sma(k, 3), "%D", color=#ff6d00)\nhline(80)\nhline(20)`, false),
    I('ao', 'Oscillators', 'Awesome oscillator', `v = ta.sma(hl2, 5) - ta.sma(hl2, 34)\nplot(v, "AO", color=v >= v[1] ? #26a69a : #ef5350, style=plot.style_columns)`, false),
    I('tsi', 'Oscillators', 'True strength index', `pc = ta.change(close)\nt = 100 * ta.ema(ta.ema(pc, 25), 13) / ta.ema(ta.ema(math.abs(pc), 25), 13)\nplot(t, "TSI", color=#2962ff)\nplot(ta.ema(t, 7), "Signal", color=#ff9800)\nhline(0)`, false),
    I('rsima', 'Oscillators', 'RSI with moving average', `r = ta.rsi(close, input.int(14, "Length", minval=1))\nplot(r, "RSI", color=#7e57c2, linewidth=2)\nplot(ta.sma(r, 14), "Average", color=#ff9800)\nhline(70)\nhline(50)\nhline(30)`, false),
    I('sqz', 'Volatility', 'Squeeze (Bollinger inside Keltner)', `len = input.int(20, "Length", minval=2)\n[b, bu, bl] = ta.bb(close, len, 2.0)\nr = ta.atr(len) * 1.5\nk = ta.ema(close, len)\nsq = bu < k + r and bl > k - r\nmom = close - ta.sma(close, len)\nplot(mom, "Momentum", color=mom >= 0 ? (mom >= mom[1] ? #26a69a : #b2dfdb) : (mom <= mom[1] ? #ef5350 : #ffcdd2), style=plot.style_columns)\nplot(0, "Squeeze", color=sq ? #f23645 : #089981, linewidth=3, style=plot.style_circles)`, false),
    I('bbw', 'Volatility', 'Bollinger bandwidth', `len = input.int(20, "Length", minval=2)\n[b, bu, bl] = ta.bb(close, len, 2.0)\nplot((bu - bl) / b * 100, "Bandwidth %", color=#2962ff)`, false),
    I('hv', 'Volatility', 'ATR percent', `plot(ta.atr(input.int(14, "Length", minval=1)) / close * 100, "ATR %", color=#f23645)`, false),
    { ...I('efficiency', 'Volatility', 'Directional price efficiency', `// Signed net price change / observed close-to-close path. No volume or trade-flow estimate.
len = input.int(20, "Lookback (closed bars)", minval=2, maxval=200)
closedPrice = barstate.isconfirmed ? close : na
path = math.sum(math.abs(ta.change(closedPrice)), len)
net = closedPrice - closedPrice[len]
eff = na(path) or na(net) ? na : path == 0 ? 0 : math.max(-100, math.min(100, 100 * net / path))
plot(barstate.isconfirmed ? eff : na, "Price efficiency %", color=eff > 0 ? #089981 : eff < 0 ? #f23645 : #787b86, linewidth=2)
hline(100, "All upward", color=#089981)
hline(0, "No net direction", color=#787b86)
hline(-100, "All downward", color=#f23645)`, false), about: 'Closed-bar price path efficiency: +100 all upward, -100 all downward, near zero mostly back-and-forth or flat. Uses observed closes, not executed volume or a trading signal.' },
    I('round', 'Levels', 'Round number levels', `step = input.float(10.0, "Step", minval=0.0001)\nbase = math.floor(close / step) * step\nplot(base, "Below", color=color.new(#787b86, 40), style=plot.style_linebr)\nplot(base + step, "Above", color=color.new(#787b86, 40), style=plot.style_linebr)`),
    I('wk', 'Levels', 'Previous week high and low', `[h, l] = request.security(syminfo.tickerid, "W", [high[1], low[1]], lookahead=barmerge.lookahead_on)\nplot(h, "Week high", color=#f23645, style=plot.style_linebr)\nplot(l, "Week low", color=#089981, style=plot.style_linebr)`),
    I('dopen', 'Levels', 'Daily open', `var float d = na\nif dayofmonth != dayofmonth[1] or na(d)\n    d := open\nplot(d, "Daily open", color=#ff9800, style=plot.style_linebr, linewidth=2)`)
  ];
})();
const NEW_INDICATOR = `//@version=6
indicator("My indicator", overlay=true)
len = input.int(20, "Length", minval=1)
line1 = ta.ema(close, len)
plot(line1, "Line", color=#2962ff, linewidth=2)
buy = ta.crossover(close, line1)
sell = ta.crossunder(close, line1)
plotshape(buy, "Buy", shape.triangleup, location.belowbar, color=#089981)
plotshape(sell, "Sell", shape.triangledown, location.abovebar, color=#f23645)
alertcondition(buy, "Buy", "Price crossed up")
`;
