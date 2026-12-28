/* Built-in indicators. Each is ordinary Pine that runs in HazView's own engine, so any of them can be opened and edited. */
const INDICATORS = (() => {
  const I = (id, group, name, body, overlay = true) => ({ id: 'b-' + id, group, name, code: `//@version=6\nindicator("${name}", overlay=${overlay})\n${body}\n` });
  const ma = (id, fn, name) => I(id, 'Moving averages', name, `len = input.int(50, "Length", minval=1)\nplot(ta.${fn}(close, len), "${name}", color=#2962ff, linewidth=2)`);
  return [
    { id: 'b-sdp', group: 'Hazway', name: 'Hazway SDP Plus', about: 'S support · R resistance · 1 base + separate holds, capped at 5 · SWEEP wick rejection · FLIP retest after break', file: 'lib/sdp-levels.txt' },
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
    I('adx', 'Oscillators', 'ADX and DMI', `[plus, minus, adx] = ta.dmi(14, 14)\nplot(adx, "ADX", color=#f50057)\nplot(plus, "+DI", color=#2962ff)\nplot(minus, "-DI", color=#ff6d00)`, false)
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
