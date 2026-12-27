import csv
# name|area|priority|before|after|notes
R="""Candle, bar, line, area, baseline, column types|chart|must|yes
Heikin Ashi, Renko, Kagi, line break, point and figure, range|chart|should|yes
Seconds, minutes, hours, days, weeks, months and custom intervals|chart|must|yes
Deep history and go to date|data|must|yes
Live ticking price|data|must|partial||not yet proven with the market open
Symbol search and watchlist|data|must|yes
Exchange-licensed stock and futures feeds|data|could|skip||paid data, cannot be copied free
Compare symbols overlaid on the chart|chart|must|no|yes
Spread chart|chart|could|yes
Indicators menu with built-ins|indicators|must|yes
Write your own Pine indicators and strategies|indicators|must|yes
Strategy tester and report|indicators|must|yes
Indicator templates|indicators|should|no|yes
Volume profile and TPO|indicators|should|yes
Auto chart patterns|indicators|could|yes
Community script library|social|could|skip||other users' scripts
Social feed, ideas, streams|social|could|skip||needs a community
Trend, ray, horizontal, vertical, channel lines|drawing|must|yes
Trend angle, disjoint, flat top and regression channels|drawing|should|no|yes
Fib retracement, extension, time zones|drawing|must|yes
Fib channel, fan, arcs, circles and Gann tools|drawing|should|no|yes
Pitchfork variants|drawing|should|partial|yes
Chart patterns: XABCD, ABCD, head and shoulders, triangle|drawing|should|no|yes
Elliott wave tools|drawing|should|no|yes
Shapes: path, polyline, rotated rectangle, arc, highlighter|drawing|should|partial|yes
Notes, callouts, flags and arrows|drawing|should|partial|yes
Emoji and stickers|drawing|could|no|yes
Long and short position, ranges, measure|drawing|must|yes
Anchored VWAP and fixed range volume profile|drawing|should|no|yes
Drawing settings: levels, fill, exact coordinates|drawing|must|partial|yes
Favourite drawing tools bar|drawing|should|no|yes
Magnet, lock, hide, keep drawing, eraser, undo, redo|drawing|must|partial|yes
Copy, paste and nudge drawings|drawing|should|no|yes
Object tree|panels|must|no|yes
Data window|panels|should|no|yes
Price alerts|alerts|must|yes
Indicator alerts|alerts|must|yes
Alerts from drawn lines|alerts|should|no|yes
Alerts to phone when the page is closed|alerts|should|no|no|needs a server-side alert runner
Bar replay|replay|must|yes
Paper trading|trading|must|yes
Broker order ticket from the chart|trading|could|skip||real money stays with the MT5 bot
Multi-chart layouts, saved layouts and sync|layout|must|yes
Chart settings: symbol, status line, scales, canvas|settings|must|yes
Colour picker with any colour|settings|must|yes
Saved settings templates|settings|should|yes
Time zones|settings|must|yes
Price scale: auto, log, percent, indexed, invert|settings|must|partial|yes
Session shading and previous day levels|settings|should|no|yes
Zoom and scroll buttons on the chart|chart|should|no|yes
Keyboard shortcuts|general|should|partial|yes
Right-click menu|general|must|yes
Picture of the chart|general|must|yes
Download chart data|general|should|yes
Screener|panels|should|partial||covers the listed markets only
News and economic calendar|panels|should|partial||headlines only
Company financials, options chain, yield curves|panels|could|skip||paid data
Full screen, light and dark theme|general|must|yes
Phone and desktop|general|must|yes
Built-in assistant and voice|general|could|yes
Bot trades drawn on the chart|trading|could|yes"""
import sys
after = len(sys.argv)>1
w=csv.writer(open('features.csv','w'))
w.writerow('feature,area,priority,original,clone,notes'.split(','))
for l in R.split('\n'):
    p=l.split('|')+['']*3
    name,area,pri,before,aft,note=p[:6]
    c = (aft or before) if after else before
    w.writerow([name,area,pri,'yes',c,note])
