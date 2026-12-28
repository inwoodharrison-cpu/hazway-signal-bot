/* Starter scripts written for this app, plus the owner's own indicators (loaded on demand from lib/). */
const V6 = '//@version=6\n';
const LIB = [
{ id: 'ema', name: 'Trend cross with ATR stop', about: 'Two moving averages cross, stop from recent movement', code: V6 + `strategy("Trend cross with ATR stop", overlay=true)
fast = input.int(20, "Fast average", minval=2)
slow = input.int(60, "Slow average", minval=5)
stopX = input.float(2.0, "Stop in ATRs", step=0.1)
rr = input.float(2.0, "Reward to risk", step=0.1)
f = ta.ema(close, fast)
s = ta.ema(close, slow)
a = ta.atr(14)
plot(f, "Fast", color=#6fd3e8)
plot(s, "Slow", color=#d7bb80)
if ta.crossover(f, s)
    strategy.entry("Buy", strategy.long)
    strategy.exit("Buy out", "Buy", stop=close - a * stopX, limit=close + a * stopX * rr)
if ta.crossunder(f, s)
    strategy.entry("Sell", strategy.short)
    strategy.exit("Sell out", "Sell", stop=close + a * stopX, limit=close - a * stopX * rr)
` },
{ id: 'channel', name: 'Channel breakout', about: 'Trades a close through the recent high or low', code: V6 + `strategy("Channel breakout", overlay=true)
len = input.int(96, "Channel length", minval=5)
stopX = input.float(2.5, "Stop in ATRs", step=0.1)
rr = input.float(2.5, "Reward to risk", step=0.1)
hi = ta.highest(high, len)[1]
lo = ta.lowest(low, len)[1]
a = ta.atr(14)
plot(hi, "Channel high", color=#3cc88f)
plot(lo, "Channel low", color=#f0616d)
if close > hi and strategy.position_size <= 0
    strategy.entry("Buy", strategy.long)
    strategy.exit("Buy out", "Buy", stop=close - a * stopX, limit=close + a * stopX * rr)
if close < lo and strategy.position_size >= 0
    strategy.entry("Sell", strategy.short)
    strategy.exit("Sell out", "Sell", stop=close + a * stopX, limit=close - a * stopX * rr)
` },
{ id: 'london', name: 'London range break', about: 'Breaks the Asian range after London opens, flat by the evening', code: V6 + `strategy("London range break", overlay=true)
rr = input.float(2.0, "Reward to risk", step=0.1)
minR = input.float(4.0, "Smallest range ($)", step=0.5)
maxR = input.float(30.0, "Largest range ($)", step=0.5)
tz = "Europe/London"
asia = not na(time(timeframe.period, "0000-0700", tz))
lonOpen = not na(time(timeframe.period, "0700-1100", tz))
var float hi = na
var float lo = na
var bool done = false
if asia and not asia[1]
    hi := high
    lo := low
    done := false
else if asia
    hi := math.max(hi, high)
    lo := math.min(lo, low)
plot(asia ? na : hi, "Range high", color=#6fd3e8, style=plot.style_linebr)
plot(asia ? na : lo, "Range low", color=#6fd3e8, style=plot.style_linebr)
size = hi - lo
good = lonOpen and not done and size >= minR and size <= maxR
if good and close > hi
    done := true
    strategy.entry("Buy", strategy.long)
    strategy.exit("Buy out", "Buy", stop=(hi + lo) / 2, limit=close + (close - (hi + lo) / 2) * rr)
if good and close < lo
    done := true
    strategy.entry("Sell", strategy.short)
    strategy.exit("Sell out", "Sell", stop=(hi + lo) / 2, limit=close - ((hi + lo) / 2 - close) * rr)
if hour(time, tz) >= 20
    strategy.close_all("End of day")
` },
{ id: 'sweep', name: 'Sweep and reverse', about: 'Price takes out a swing point, then closes back inside', code: V6 + `strategy("Sweep and reverse", overlay=true)
len = input.int(10, "Swing size", minval=2)
rr = input.float(2.0, "Reward to risk", step=0.1)
buf = input.float(0.5, "Room beyond the wick ($)", step=0.1)
ph = ta.pivothigh(high, len, len)
pl = ta.pivotlow(low, len, len)
var float sh = na
var float sl = na
if not na(ph)
    sh := ph
if not na(pl)
    sl := pl
buy = not na(sl) and low < sl and close > sl and close > open
sell = not na(sh) and high > sh and close < sh and close < open
plotshape(buy, "Swept low", shape.triangleup, location.belowbar, #3cc88f)
plotshape(sell, "Swept high", shape.triangledown, location.abovebar, #f0616d)
if buy and strategy.position_size == 0
    strategy.entry("Buy", strategy.long)
    strategy.exit("Buy out", "Buy", stop=low - buf, limit=close + (close - low + buf) * rr)
if sell and strategy.position_size == 0
    strategy.entry("Sell", strategy.short)
    strategy.exit("Sell out", "Sell", stop=high + buf, limit=close - (high + buf - close) * rr)
if buy
    sl := na
if sell
    sh := na
` },
{ id: 'rsi', name: 'RSI with trend filter', about: 'Shows RSI in its own pane with the higher timeframe trend', code: V6 + `indicator("RSI with trend filter")
len = input.int(14, "Length", minval=2)
r = ta.rsi(close, len)
trend = request.security(syminfo.tickerid, "240", ta.ema(close, 50))
plot(r, "RSI", color = close > trend ? #3cc88f : #f0616d, linewidth=2)
hline(70, "High", color=#8fa6b3)
hline(30, "Low", color=#8fa6b3)
alertcondition(ta.crossover(r, 30) and close > trend, "RSI back above 30 in an uptrend")
` },
{ id: 'v4', name: 'XAU Map v4 Plus (yours)', about: 'Your indicator, final version from TradingView', file: 'lib/xau-map-v4.txt' }, { id: 'sdp7', name: 'Hazway SDP v7 (yours)', about: 'Your indicator, from your bot repo', file: 'lib/sdp-v7.txt' }, { id: 'sdp4', name: 'Hazway SDP v4 (yours)', about: 'Your indicator, from your bot repo', file: 'lib/sdp-v4.txt' },
{ id: 'fibx', name: 'XAUUSD Fib + Intermarket (yours)', about: 'Your strategy, final version from TradingView', file: 'lib/xau-fib-intermarket.txt' }];
