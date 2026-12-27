# Hazway market scanner

Automated trading software at `/scanner`: a 120-market scanner, a Strategy Lab, the gold signal bot and the MT5 bots under one set of risk limits.

```
OANDA + Kraken prices -> four checks -> 0-100 score -> ranking -> shortlist -> five gates -> auto (or your yes) -> MT5
gold signal bot's approved calls ----------------------------------------------^
```

## What it does
| Stage | Rule | Code |
|---|---|---|
| Scan | Every 60 s, M15 / H1 / H4 / D1, 120 markets. OANDA's own list decides what exists; Kraken supplies crypto and fills any gaps. Live bid/ask streams: OANDA pricing stream for the OANDA markets, Kraken WebSocket ticker for the coins. Streamed quotes use the gold feed's 15 s stale / 3 s future / out-of-order reject. REST candles stay for history. REST quote polls only if a stream drops. Yahoo stays delayed ranking if OANDA is down. When MT5 is connected, only symbols the broker matched (including aliases such as DJ30, SP500, USOUSD, BTCUSD) can be sent; Kraken coins the broker does not list stay on paper. | `scanner/sources.py`, `universe.py`, `service.ALIASES` |
| Score and rank | Trend 35, momentum 30, structure 20, volume 15. Rules, not an AI model and not a win probability. | `engine.score`, `engine.rank` |
| Strategy Lab | Tests over a thousand strategies across every market group each week and trades the ones that pass. See below. | `lab.py`, `labrun.py` |
| Gate 1 | Score 70+ for scanner setups; still in favour for Lab strategies | `book.run_gates` |
| Gate 2 | Candles valid, trend and volatility recomputed in separate code, live price, known spread under 12% of hourly ATR, no high-impact news in its currency, clean entry, at least 1:2 on scanner setups | `engine.verify` |
| Gate 3 | 1.0% a trade, 2% daily stop (latches the kill switch), 5% weekly stop (latches until Monday 00:00 UK), 4 open, nothing any other bot already holds or that is the same bet. Non-crypto entries stop after Friday 12:00 UK and `close_by` never runs past Friday 20:30 UK. The ceilings are in code. | `book.risk_block`, `go_live` |
| Gate 4 | Real money: 30+ closed paper trades, still above zero with 2.5 standard errors taken off, measured across days and marked only at every 30th trade. Demo: a setup that already passed gates 1-3 may go on, still demo-only until it is proven. | `book.judge`, `book.run_gates` |
| Gate 5 | Auto sends it on demo. With Auto off it waits for a tap on the page or in private Telegram. A real account still needs `SCANNER_LIVE`, `SCANNER_AUTO_LIVE` and the EA switch. | `service.run_auto` |

Every market gets a verdict on every scan, so "blocked x of 120" really is all of them. Right before an order leaves, it is checked again: same MT5 account, news, session, and every limit.

## Automation
- **Demo:** Auto is on from the start. Lab trial and proven strategies may go to MT5 demo, and a scanner setup may go once its own rolling paper expectancy is positive. A Lab trial with 10 or more closed paper/demo trades and rolling expectancy at or below zero is paused from demo Auto. Unproven scanner setups with no edge stay on paper. Pause, Auto off, the kill switch, the 2% daily-loss latch and the 5% weekly latch still stop new trades. Quality checks stay strict. Risk is 1.0% a trade, 4 open, live price, spread, news and session. Real-account locks (`SCANNER_LIVE=0`, `SCANNER_AUTO_LIVE=0`, `InpAllowRealAccount=false`) stay in place.
- **Real account:** a strategy that passed the Lab trades at half size (0.5%); a setup proven on live prices trades at full size (1.0%). Trial strategies and scanner setups never touch it. All of these must also be true: `SCANNER_LIVE=1`, `SCANNER_AUTO_LIVE=1` (or a tap from you), `InpAllowRealAccount=true` in the EA, and a net profit over the last five years (`lab.five_year`, enforced in `book.run_gates`). Missing years are a no. Paper proof alone cannot clear that bar. Demo automation does not turn those switches on.
- Lab strategies trade round the clock because that is how they were tested. Scanner setups on OANDA FX, metals, indices, energy, bonds and gold keep London and New York hours. Kraken crypto pairs trade all week, including weekends. Non-crypto trades still flatten before Friday 20:30 UK so they cannot gap through the weekend; new non-crypto entries stop after Friday 12:00 UK.

## The Strategy Lab
5,040 versions of 24 published strategies (Donchian, Connors, Bollinger, Supertrend, MACD, Ichimoku and so on; sources are in `lab.SOURCE`), tested on 47 markets with hourly bid and ask prices since 2015: about 23 million simulated trades.

**What was found, including the failures**
1. Picking on the last three years failed on unseen quarters: 252 trades, -0.07R (± 0.11). `tools/lab_study.py`
2. Picking on all past history, with a higher bar, is what runs live. One strategy passed, and was later held back (below). `tools/lab_longrun.py`
3. A third rule, scoring a strategy together with its neighbours, was chosen on 2019-2022 from 96 combinations and checked on 2023-2026. It is what runs now. Details, and why to be careful with it, are under Results and replays.

| Status | Group | Strategy | Trades | Average | t |
|---|---|---|---|---|---|
| Demo trial (held back) | Indices | Stretch fade 2.5 (long, quick exit) | 464 | +0.25R | 3.77 |
| Demo trial | Metals | Breakout retest 50 (long, timed exit) | 172 | +0.16R | 2.14 |
| Demo trial | Metals | Fair value gap 100 (long, quick exit) | 262 | +0.13R | 1.94 |

**Nothing is cleared for real money.** Buying sharp index dips passed every check on 2015 to 2026: +0.25R a trade, up in 10 of 12 years. Then it was run on 1999 to 2014 daily prices, which it had never seen: 588 trades, -0.10R each, -60R in total, losing on 13 of 15 indices and still losing with no costs at all. Those years held two crashes. It has only worked in a mostly rising market, so `lab.HELD` stops it from ever counting as passed. It stays on demo and paper, and can still earn clearance with live results.

**New kinds of strategy tried on 25 Dec 2026** (`tools/new_ideas.py`), variants fixed beforehand, chosen on the first part of the data and scored once on the rest. All five failed:
| Idea | t on the part it never saw |
|---|---|
| Monthly trend following, 79 markets since 1999 | +0.7 |
| Buying the strongest, selling the weakest | -3.0 |
| Only owning a market above its 200-day average | +0.1 |
| Indices over the month end | -1.1 |
| Pairs of related markets closing a gap | -2.9 |

The trial strategies have not passed anything. Out of 5,040, some would look this good by luck.

**Other studies**
- The scanner's own setups: 1,031 trades over 60 days, -0.10R (± 0.05). They stay on paper. `tools/scanner_study.py`
- Daily breakouts over 25 years: lost before and after 2015. `tools/trend_study.py`
- The gold signal bot's strategies on 2017 to 2023, which they were not picked on, in their live sessions: London breakout +22R (993 trades), S/D zone +2R (108), VWAP pullback -26R (1,320), Liquidity sweep -45R (224). The last two were stopped on 25 Dec 2026. The first two are about break-even. `tools/unseen_gold.py`

On the server the Lab repeats the full study weekly with OANDA prices, adds and retires strategies itself, and drops any that clearly lose over 30+ paper trades.

## Setting it up
1. Server variable `HAZWAY_MT5_TOKEN`: 24 or more random characters. The rest of the settings are in `.env.example`.
2. Copy `mt5/Hazway_Bridge_EA.mq5` into MT5's `MQL5/Experts` folder and compile it in MetaEditor (F7).
3. MT5: Tools > Options > Expert Advisors > allow WebRequest for `https://hazway-signal-bot-production.up.railway.app`.
4. Open a spare chart, drop the EA on it, and paste the same key into `InpKey`. The other bots stay on their own charts.

`Hazway_Gold_EA` and `XAU_SAR_EA` show their status on the page and take pause, resume and close from it, through the files they already use. `XAU_Straddle_EA` has no such files, so its trades show and count towards the limits but it can't be paused remotely. If the account loses 2% in a day the kill switch latches: scanner paused, Auto off, gold and SAR told to close, until you `/resume` or POST `/api/resume`.

## Go-live controls
- **Anywhere kill:** set `HAZWAY_KILL_TOKEN` (24+ characters). Open `https://your-host/kill?token=...` on your phone and tap KILL. Same token on `POST /api/kill`. Telegram, from the owner chat only: `/kill` `/resume` `/gostatus`. GET never kills (so link previews are safe). Does not use the owner cookie.
- **Daily loss kills the bot:** MT5 2% (`SCANNER_DAILY_STOP_PCT`), gold city day limit (`HAZWAY_CITY_DAY_LIMIT_R`, default 3R), or paper 2% when MT5 is away. This is a latch, not only “no new trades”.
- **Weekly loss blocks new trades:** 5% (`WEEKLY_LOSS_LIMIT_PCT`, ceiling 5) from Monday 00:00 UK, on MT5 (`InpWeeklyStopPct`) and on paper when MT5 is away. Latches until the next Monday 00:00 UK.
- **Independent watch:** `go_live.watch_loop` runs even if the scanner task dies. It re-enforces the latch, runs desk Watch (MT5 / prices / scan stopped) so those alerts do not die with the scan loop, alerts on a dead scanner loop, a stale scan in session hours, and a silent MT5 report, and sends queued trade alerts.
- **Health feed:** `GET /health` stays `ok: true` for Railway. It also reports scanner source mode (OANDA / Kraken / Yahoo), gold stream vs `POLLED SPOT`, `SCANNER_LIVE` / `SCANNER_AUTO_LIVE` as read-only flags, and process vs env `HAZWAY_SIGNAL_MODE`. Yahoo mode and polled gold are listed under `faults`.
- **Trade alerts:** every paper open/close and every MT5 fill/close, private Telegram plus Web Push. `SCANNER_TRADE_ALERTS=0` turns those off. Kill and health alerts still send.
- This module does **not** set `SCANNER_LIVE`.

## Known limits
- OANDA is the only source with FX, index and metal spreads. If it is down at start-up, Yahoo's delayed prices rank markets but gate 2 stops every card.
- Broker index and oil prices can differ from OANDA's. The EA keeps the planned stop and target distances from its own price and refuses if the gap is over half the stop.
- Bank holidays are caught by "price is not live", not a holiday calendar.
- The first Lab run on the server takes a while (about 1,500 small downloads). Markets are fetched several at a time (`SCANNER_LAB_FETCH`, default 8) and scored on every core (`SCANNER_LAB_JOBS`). Strategies, costs, slippage and the five-year bar are unchanged. The bundled results are used until it finishes.
- Crypto strategies were tested on three coins and are applied to all of Kraken's.
- Paper trades ignore the 15-minute candle they open in. Open paper trades are marked from live quotes every few seconds, not only on the 60-second scan. If those marks stall, Auto shows it under Anomalies.
- `XAU_Straddle_EA`, `XAU_SAR_EA` and `Hazway_Gold_EA` are unchanged.

## Checks
`python -m unittest tests.test_scanner tests.test_go_live` · `python tools/lab_study.py DATA` · `python tools/scanner_study.py candles.pkl` · `python tools/trend_study.py daily.pkl` · `python tools/unseen_gold.py gold.json silver.json dxy.json`

## Results and replays

- **Backtest** (`scanner/history_seed.json`, made by `tools/lab_history.py`): each quarter from 2019 the Lab picks from earlier prices only, every call it would have made is simulated with real spreads, and the live limits are applied. On 82 markets: 350 trades, +42R, 55% winners, worst drop 14R. By year: 2019 none, 2020 0, 2021 +18, 2022 -5, 2023 -3, 2024 +4, 2025 +17, 2026 +10. All of the profit is from index dips (+43R); everything else together lost a little.
- **It was +55R on 47 markets.** More markets made it worse, which is the more honest number. Left out: coins (the live Lab doesn't test them), 17 OANDA markets with no history before 2019 on Dukascopy (mostly silver and Hong Kong or Singapore dollar crosses), and a few Dukascopy doesn't have. Including the short ones gave +40R. Broken prices on Japan 225, dollar/yuan and silver/Aussie are now removed (`clean`); on the old 47 markets that alone took +55R to +46R.
- The live Lab picks from OANDA's prices on 104 markets, so its strategies can differ from these.
- **How it got better** (`tools/lab_improve.py`): the first rule made +9R from 799 trades with a 44R drop. 96 ways of picking and sizing were compared on 2019-2022 only, and the winner checked on 2023-2026. The winner scores a strategy together with its neighbours (same idea, other settings). In the unseen half it made about the same as the old rule (+26R) with half the trades and a third of the drop (7R, not 19R). Fair warning: across the 96, doing well in the first half said nothing about the second, so the size of the gain is partly luck. The open-trade limit stayed at 4.
- **What the profit is:** mostly one idea, buying sharp dips in stock indices, in years when indices mostly rose. A long bear market would hurt it. t = 2.0 after 96 tries is weak evidence.
- **Does the live bot make those calls?** (`tools/lab_match.py`): the live code, seeing only its usual 400 bars, was run on every bar since 2019. 4,152 calls, all the same, none missing. The first run found 166 Momentum trades the live bot would never have taken, because the rule counted bars from the start of whatever history was loaded. It now goes by the calendar, and a test covers all 24 families.
- An earlier version started in 2018 and lost 182R that year, because strategies were "passing" on under three years of crypto prices. The Lab now needs at least five years of history and a net profit over the last five, so the results start in 2019. That floor was added after seeing the loss, then raised so live money cannot skip the recent five.
- **Live check** (`history.check`): paper and MT5 trades from Lab strategies next to what the backtest predicts, the prices really filled, and orders refused. Ten trades before any verdict; "worse" or "better" means more than two standard errors away.
- **Paper** is every idea that passed the checks. **MT5** is the account's own closed trades (EA 1.20 sends the last 400 days), after costs, stored in `scanner_deals`. Both count only trades opened from 25 December 2026, 13:17 UTC, at the owner's request (`FRESH` in `scanner/history.py`).
- **Replay** (`scanner/replay.py`) runs one past day through the same engine in 15-minute steps on a throwaway database. It only sees candles that had closed, uses strategies picked before that quarter, and a test checks that changing the future changes nothing. No news filter (old calendars aren't kept) and no Kraken coins (no old candles).
- 22 July 2026 replayed with real prices: the auto trader took no trades. Seven paper-only scanner trades made +0.39R. The days around it were worse on paper: 21 July -4.1R, 23 July -8.2R. That is why scanner setups stay on paper.
- The replay found a real bug: spread was measured against the hourly range, which wrongly blocked daily strategies with wide stops. It is now measured against the trade's own stop.

## Alerts
Private Telegram messages (`scanner/alerts.py`): MT5 disconnected for 5 minutes, prices or the scanner stopped for 10, daily loss limit reached, an order MT5 never confirmed, and a summary at 9pm UK. Each problem is sent once, then once when it is fixed. If the whole server is down it can't send anything. `SCANNER_ALERTS=0` turns them off.

Trade-by-trade alerts and the kill latch are in `go_live.py` (see Go-live controls). `python -m unittest tests.test_go_live` covers them.

## New look
The "New look" button in the header switches the Live screen between the original (the default) and a more readable one: three numbers on top, a closer scanner on phones, and cards for the five strongest and weakest markets. The choice is remembered in that browser only. It changes nothing but the page.

## Strategy writer, luck check and reject log
- **Strategy writer** (`scanner/writer.py`, study: `tools/writer_study.py`). Builds rules from fixed blocks, writes them as Python and runs exactly that text. Judged on 2015 to 2021 with costs, near settings, other exits and doubled costs; 2022 onwards is only opened at the end. Pass marks were fixed before the first run. **First run: 6,000 written, 99 markets, 0 kept** (2,058 too few trades, 3,690 lost after costs, 251 could be luck, 1 failed on unseen years). 300 more are tried with each weekly Lab run. A kept one is only ever on trial: it can never be marked passed.
- **Luck check** (`history.luck`). The record's own trades redrawn 10,000 times in runs of ten. Backtest: 2.1% of runs lose money, and the drop to plan for is 22R, not the 14R that happened.
- **Reject log** (`book.log_checks`). For each market and direction, the furthest check reached that day and why it stopped. Kept 30 days, owner only.
- **Tried and left out:** market mood filter (index dips lost in all three moods before 2015); machine learning on daily bars, retrained yearly (2,416 unseen trades, +0.007R each, t 0.13, 153R worst drop); PyPortfolioOpt risk split (+38.2R with a 20.3R drop, against +41.6R and 13.7R). Indicators agree with TA-Lib to six decimals.
- **Too many tries** (`lab.luck_bar`). The best of N worthless strategies still looks good, so a Lab strategy must also beat the score luck alone would give the best of every version tried (3.69 for 5,040) before it can be marked passed.
- **Also tried and left out:** freqtrade's protections at its documented settings, one candle a day (all four together +26.0R with a 22.9R drop, against +41.6R and 13.7R).

## Ask Hazway
- **Typed questions** go to `POST /api/scanner/ask` (`scanner/ask.py`, owner only) and on to Groq's free plan, if `GROQ_API_KEY` is set in Railway. The key never reaches the page. The AI gets a short summary and three read-only lookups (results, trades, one market). It has no way to trade or change a setting. All sums are done here, and figures in its answer that aren't in what it was given are flagged.
- **Sent to Groq:** the question, the last few messages, scores, results, strategies, MT5 equity and open trades. **Never sent:** account number, broker name, passwords or keys.
- **Three models, each with its own daily allowance.** One question uses one to four requests. When all are full, or Groq fails, the page answers from fixed rules instead (`AK` in `scanner.html`). The tappable suggestions always use the fixed rules.
- Tests use a stand-in for Groq. The real one is only reachable once the key is set.

## Gold drivers and the five traders' rules (tested 25 Dec 2026, nothing changed)
Drivers: the dollar index (built from six pairs) and US 10-year real yields (FRED DFII10), each lower or higher than 20, 60 or 120 days ago, read with a delay. Settings were fixed first, all are reported.
- **Trading gold on the drivers: failed.** From 2019, long/short made between -6.8% and +2.0% a year, long only +1.1% to +4.9%, against +10.9% for just holding gold. As a filter on every Lab idea on gold, agreeing helped 9 to 14 of 19 families, close to chance.
- **Five rules on the 350 backtest trades** (total, worst drop): same small risk +41.6R, 13.7R; only with the 200-day average +26.4R, 7.6R; trail with no target +35.2R, 36.5R; add half at +0.5R +49.0R, 20.5R; double when trend and drivers agree, else half +40.7R, 10.4R.
- **Worth watching:** index dips did better when price was above its long average and both drivers were falling: better than the rest in all 27 combinations of period, look-back and average, including 2004 to 2014 (-0.06R to +0.31R a trade against -0.13R to -0.19R). It is few trades (37 to 90 per test), index dips cluster, and the 350 trades overlap 2015 to 2026, so it is a lead, not proof. If used, never above the 1.0% cap: full size when they agree, a quarter when they don't.
- **Now tracked on paper** (`scanner/drivers.py`, Lab screen). Each new index dip is marked lined up or not (60 trading days, 200-day average, fixed) and the two records are kept apart. It never changes a trade. Yields come from FRED every six hours; if either driver is missing or old, the trade is left unmarked. In the past only about 7 a year were lined up, so 30 could take around four years.

## Telegram reach
The scanner asks Telegram every hour (every minute while failing) whether it can message the owner, without sending anything. If not, a banner with a link to the bot shows on every screen, missed alerts are kept for 12 hours, and they are sent with a confirmation as soon as he taps Start. Buttons to approve an idea are not kept: they would be out of date.

## Three more ways to earn more (tested 25 Dec 2026, none adopted)
- **Index dips only when the VIX is 20 or higher** (Nagel 2012): 2015 to 2026 +0.27R against +0.10R (difference t 1.2), 1999 to 2014 -0.09R against -0.12R. Not a fix for the years that lost, and other cut-offs disagree.
- **Currency carry**, ten currencies, monthly, top against bottom 2 or 3: +1.8% to +4.2% a year before the broker's overnight mark-up, -1.8% to +0.7% after it (mark-up assumed at 1.5% to 2% a year each way).
- **When to enter index dips**, on hourly prices, 667 trades 2015 to 2026: first hour of the new day (what the bot does) +142R; waiting for a normal spread +125R; from 07:00 UTC +94R; from 14:00 UTC +23R. Being late costs far more than the wider spread, so the entry must not be delayed. Trading costs take about a fifth of the profit (34R of 176R).

## Older pages checked (25 Dec 2026)
`/api/city/desk` (used by Command and the City) crashed once a Liquidity sweep trade had closed that month, because that strategy had no expected result: fixed. Gold now counts as shut on Christmas Day, New Year's Day and Good Friday, so agents no longer report faults on those days.

## Charts, gold panel and headlines
- **Chart** (`scanner/chart.py`, `CH` in `scanner.html`): `GET /api/scanner/chart?sym=&tf=15|60|240|1440`, owner only. It uses candles the scanner already holds, so it costs no extra calls. It draws the gold desk's supply and demand zones (1h and 4h, prices scaled first because that finder rounds to two decimals), last closed day's and last week's high and low, 50 and 200 averages, today's VWAP (15 min only), Fib, and any open paper or MT5 trade. Refreshes every 20 seconds.
- **Live trades** (`scanner/live.py`, `static/live.js`): `GET /api/scanner/live` returns the account equity and every open paper or MT5 trade with live price, R, stop, target and a short price path. The page polls it every second, colours the top-bar equity green or red from session P&L, and draws a live trade card with a stop-to-target track. Opening a card opens that market's chart with Entry, Stop and Target. Read only. Real-account locks stay in place.
- **Gold and News** (Markets screen): `GET /api/scanner/gold`, owner only, read from feeds the gold desk already collects. Information only; nothing in the auto trader reads it.
- **More from Hazway** (Bots screen) links the older pages.

## Four of the user's own strategies on unseen years (Dec 2017 to Dec 2023, gold, tested 25 Dec 2026, none added)
Costs included. R per trade, with t (needs 3.5 to pass).
- **SDP:** 5 min -0.076 (swing 5, 4,866 trades) and -0.062 (swing 7, 3,487); 15 min +0.012 (swing 5, 715) and **+0.086 (swing 7, 491 trades, +42R, t 1.2)**; 1 hour -0.195 (64) and +0.274 (27, too few). The best of six is well inside luck.
- **SDP V4 retest:** 5 min -0.024 (111 trades); 15 min and 1 hour too few to judge.
- **Dappzway Prime:** 5 min -0.125 (1,324), 15 min -0.201 (386), 1 hour -0.045 (59). Setups A, B and D alone all lost (-0.156 to -0.191); C and E gave almost no trades.
- **Hazway Gold EA,** rebuilt on 5-minute candles: about 17,000 trades, 61% won, -0.04R to -0.07R each at a 2.5 pip spread and still -0.01R to -0.04R at 1.5. Assuming a tighter trail inside each candle makes it worse. A rebuild on candles is not tick-exact, so MT5's Strategy Tester on real ticks is the final word. Stop & Reverse and Straddle depend on ticks and can only be tested there.
- The three EAs are backed up in `mt5/`.

## Six thousand faster ideas on hourly prices (tested 25 Dec 2026, none passed)
`tools/swarm/` (`sw_data.py` builds the data, `sweep.py`, `sweep2.py`, `look.py`, `sanity.py`). 102 markets, hourly, 2015 to 2026. Rules set first: choose on 2015 to 2021, score once on 2022 to 2026, costs and financing included.
- **Round one, 6,514 tests** (5,812 with enough trades): daily time windows, each market's own hour-of-day habit, markets lagging their group, ranking inside a group, big moves carrying on or snapping back, US index moves leading other markets, early moves predicting late ones, trends at nine speeds, weekend gaps. **2% made money in 2015 to 2021 and none reached t 2** (luck alone would give the best of them about 3.6 if there were no costs).
- **Before costs, 76 were strong (t over 3.6) and 59 of those stayed above 2 on the later years.** So small patterns exist, mostly hour-of-day habits in currency crosses, but each is far smaller than the spread. Some may only be the spread widening at the daily rollover.
- **Round two:** a linear and a tree model combining 18 to 20 of those signals, 50 cheapest markets, retrained yearly, trading only when the expected gain beat 1, 1.5 or 2.5 times the cost. 24 versions; best on 2018 to 2021 was t 1.1, and later +0.4 to +0.7. Fail.
- **At half the cost** (a rough stand-in for a raw-spread account): still nothing over t 2.2 in the first years, and three of the four over 2 lost later. Cheaper costs alone don't rescue these.
- The test does find an edge when one is planted in the data (`sanity.py`).
- Checked by hand: simply holding indices scores about zero here because the price rise (4% to 16% a year) is measured after a 4% yearly financing charge (`hold.py`). Dividends paid to index buyers are not counted, which makes long index trades look slightly worse than they are.

## Company shares (tested 25 Dec 2026, one lead, nothing passed)
`tools/shares/` (`get.py`, `stk.py`, `cand.py`). Daily Yahoo prices including dividends, S&P 500 members as they were on each date (list: github.com/fja05680/sp500), 760 of 1,197 past and present members have prices: about 40% of the index in 2000, 75% in 2016, 99% now. Missing ones are mostly dead or bought companies, which flatters buying dips. Entry at the next open, 0.15% round trip, 6.5% a year financing while held. Chosen on 2000 to 2015, scored once on 2016 to 2026. 338 versions; luck alone gives about t 3.0.
- **Best: buy a sharp two-day dip (RSI2 under 10) in a top-20% 12-month winner while the S&P is above its 200-day average, sell above the 5-day average or after 10 days** (Connors; Jegadeesh and Titman). t 3.1, then 1.1 on unseen years. +7.8% a year then +4.2%, worst drop 25%, about 18 trades a week, held 4 days, losing years 2008, 2011, 2014, 2016, 2018, 2022.
- **It lives or dies on cost** (unseen years): +7.7% a year at 0.05% a round trip, +4.2% at 0.15%, -1.0% at 0.30%. Vantage's closing quotes on 24 Dec were 0.12% wide on AMD and 0.07% on MSFT.
- **It didn't beat owning the same shares** (t 0.0 on unseen years), nor the S&P 500 without borrowing (+14.9% a year, 38% drop, since 2016). It's a lead for paper, not a pass.
- News gaps, falling knives, new highs, monthly winners and shorting all faded or lost on unseen years.

## Why "profitable every day" bots are not copied (26 Dec 2026)
`tools/swarm/grid.py`, `grid2.py`: a two-way averaging grid with no stop on real 5-minute gold, 60 monthly starts from 2018 to 2022, seven settings. Every day with a closed trade was a winner (true by design, since baskets only close in profit) and all 60 starts were wiped out at every setting, after a median 9 to 222 days. No financing charged. Hazway must always judge results with open losses included.

## Stops and targets on the shares lead (26 Dec 2026)
`tools/shares/sltp.py`: 145 combinations (stop 1 to 6 ATR or none, target 0.5 to 5 ATR or none, bounce exit or not). None passed; best later t 1.2. Tight stops ruin it: unseen years with the bounce exit and no target went -0.8% a year at 1 ATR, +2.1% at 2, +3.5% at 3, +4.6% at 6, +4.9% with none. Stop 1 with target 0.5 won 68% of trades and lost 7% to 8% a year. A target adds nothing the bounce exit doesn't already do. Plan: a wide 6 ATR emergency stop, no fixed target. Stops don't protect against gaps: the worst single share fell 40% overnight either way, so each position stays at 1/20 of the account or less. Single-position drops are about 23% to 28% at account level.

## Stops and targets from key levels (26 Dec 2026)
The scanner's own setups already do this (`engine.py`: stop beyond the swing or broken level by a quarter ATR, target the next swing level). Tested whether the Lab strategies and the shares lead should too. They should not.
- **Lab** (`tools/swarm/keylv.py`): 24 families, 102 markets, H1/H4/D1, seven key-level exits (recent 5-bar or 20-bar low, last day and last week levels, next level as target, 1.5R of clear room, trailing under the 10-bar low) beside two ATR ones; 10,369 versions with enough trades, luck bar 3.7, best 3.1. Chosen on 2015 to 2021, scored on 2022 to 2026. Average per trade on later years: key levels -0.28R to -0.39R, ATR -0.32R to -0.33R. No type stands out, and the top 20 of every type averaged about zero later. Best overall is still index Stretch fade with its present ATR exit: t 3.1 then 2.0, +0.19R on 303 later trades.
- **Shares** (`tools/shares/keylv_s.py`): 60 combinations. Stops at the 5, 10 or 20-day low or 50-day average all lost on later years (-1.5% to -5.2% a year, against +4.9% with none); the 60-day low made about +1.7% with the bounce exit. Recent highs as targets changed almost nothing.

## US shares on paper (`scanner/shares.py`, Markets > Shares, 26 Dec 2026)
The shares lead improved by trading only the **100 busiest S&P shares**, up to 20 at once at a twentieth of the account each, 6 ATR emergency stop. At 0.15% a round trip: 2000 to 2015 +6.3% a year, t 3.7, worst drop 14%; 2016 to 2026 +6.7%, t 2.3, drop 30%; about 5 trades a week, 65% winners, +0.56% a trade. Average exposure is only 16% to 21%, so return per pound at work is high, but the yearly figure is still below owning the S&P 500 since 2016.
- **Tried to break it** (`breakit.py`, `abroad.py`): 27 of 27 nearby settings made money in both periods. After removing what its market exposure explains, +6.3% (t 3.9) then +4.7% (t 1.7). The same shares on the same days without a dip made +0.9% and +3.1%. The unchanged rules made money in both periods in the UK, Germany, the rest of Europe and Japan (8 of 8), but only by 0.6% to 4.7% a year, and since 2016 didn't beat holding the same winners there.
- **Doubts:** picked after seeing about 355 share versions; the 100-share filter was chosen with the later years already in view; dead companies are missing; 2018 and 2022 lost.
- **Exact:** the live code makes the same picks as the study (129 of 129) and the same trades (773 of 773 over two years, `parity.py`).
- Runs once a night after the US close from free Yahoo prices (S&P list in `scanner/sp500.json`, refresh it now and then). Picks are saved before the open; a missed night is skipped. The bridge already installed reads the real spreads for up to 40 shares, no update needed. **Paper only: no path to MT5.** Judged at 100 finished trades. `SCANNER_SHARES=0` turns it off.
- Trade cards now say why the stop and target are where they are.

## Shares in Germany, the rest of Europe and Japan (26 Dec 2026)
Same rules, unchanged, on `scanner/shares_world.json` (42, 56 and 67 big companies). Ten places at a tenth each, no busiest-100 step. Each country has its own book, its own 100-trade proof and its own state, and they load one at a time. History run through the live code itself (`tools/shares/world.py`), 0.15% a round trip, today's members only so it flatters:
- Germany +3.5% a year to 2015, +1.6% since (t 1.1); rest of Europe +4.2% then +2.2% (t 1.1); Japan +3.9% then +4.4% (t 1.8). None passes. About 5.6 trades a week together.
- **UK left out:** +1.8% then -0.4% a year with the emergency stop. This corrects the "8 of 8" line above, which came from a rougher script without the stop.
- Vantage may not offer some of these shares, and the bridge reads US spreads only.

## TradingAgents and RD-Agent (looked at 26 Dec 2026, not installed)
- **TradingAgents** (Apache-2.0): AI agents debate one share at a time on a simulated exchange, no MT5, "designed for research purposes". Its paper tested January to March 2024. An outside rerun (arXiv 2605.16895, January 2025 to January 2026, five shares) turned $100,000 into $102,300 after costs against $104,800 for holding them. Its own issue 805 accepts that a model may already know what happened next, which code can't fully fix, so it can't be backtested honestly.
- **RD-Agent** (Microsoft, MIT): an AI that writes and tests stock factors with Qlib. Needs Linux, Docker and paid or local AI keys. The Lab and its nightly writer already do this job, with a stricter luck check.
- Worth borrowing: an AI reading the news on each share pick, recorded beside the paper trade and never changing it, to find out whether it helps.

## Company results and other GitHub tools (26 Dec 2026)
- **New US rule, set before the first paper trade:** skip a dip if the company filed results (8-K item 2.02, free from SEC EDGAR) in the last three sessions. Such dips averaged -0.37% a trade in 2005 to 2015 and +0.40% since, against +0.62% and +0.59% for the rest. Yearly return 6.3% to 6.7%, then 6.7% to 7.0%; worst drop 14% to 12%, then 30% to 26%. Every window from 1 to 7 sessions cut the drop or left it the same. Skipping shares with results *coming up* made it worse, so that isn't used. If a filing can't be read the pick stays and says so. Study: `tools/shares/sec.py`, `earn.py`, `earn2.py`.
- **Deflated Sharpe ratio** (Bailey and Lopez de Prado; the check in `purgedcv`, done by hand in `dsr.py`): over 2000 to 2026 the chance the shares edge is real is 81% if about 355 versions were tried and 47% if all 12,000 or so tests of the week count. On 2016 to 2026 alone, 21% and 4%. So it needs the paper record.
- **Kronos** (MIT, AI trained on candles): downloads fine, not tested yet. It needs its own code run here, which needs the owner's permission. Published tests are on Chinese shares.
- Not worth adding: quantstats and pyfolio (the Results page does it), aiomql and PyTrader (the bridge does it), vectorbt, NautilusTrader and Lean (engines, not edges).

## Account limit audit, 27 December 2026
Previous configuration accepted 3% daily loss and six scanner trades. The bridge defaulted to 3%. Both ignored other positions in the count. Server and bridge then limited new scanner entries to four scanner trades, 2% daily loss and 0.5% planned risk. Planned risk is now 1.0% a trade; the 2% daily stop and four-trade cap stay. A split scanner order uses one. (Bridge 1.21 also counted other bots' trades; undone the same day, see below.) Installing a server release cannot update a running terminal. No strategy return was tested by this change.

## Execution audit, 27 December 2026
- Paper proof previously ignored floating losses. Open losses now veto clearance when they exhaust the last exam's lower-bound margin. Gains cannot qualify an idea. The account curve includes the latest open mark only. Earlier intratrade drawdowns cannot be reconstructed from these rows. Marks may be stale. Slippage, commission and swaps are still missing from this paper proof. Do not use it as evidence for real trading.
- MT5 results and position reconciliation now require the approving account. A second account previously could close another account's idea by reporting no positions.
- Final dispatch now rejects stale, invalid, crossed, delayed, wide or drifted provider quotes. The EA still checks its own broker quote.
- A missed timed exit now takes the first available M15 open at or after the deadline before looking at that bar's extremes. Gap stops still apply. A candle straddling the deadline remains ambiguous. This is an approximation, not tick data.
- These are regression checks. No unseen return or broker-cost claim. Existing key-level studies failed and were not rerun.

## Calendar, trade limit, account switch and Telegram (27 December 2026)
- **News calendar:** the check wanted three US events within three days back or seven ahead. Christmas week had one, so a healthy feed was rejected from 26 December 13:30 UTC and every new entry was blocked. A complete Forex Factory week is now good until Sunday 15:00 New York, two hours before forex opens; after that only the new week counts. A cut-off or old file is still rejected (`calendar_reliability.week_covers`).
- **Trade limit:** the four-trade cap counts the scanner's own trades again. Other bots' trades still stop it doubling up on the same market or the same bet, and still count towards the daily loss stop. Bridge 1.24 matches the 1.0% risk cap and reports which of our markets the broker actually offers. It has not been compiled or run on demo here. Recompile the EA after this change. When MT5 is connected, Auto only sends a market the broker matched; anything else is labelled `not on MT5 broker` and stays on paper.
- **Account switch:** a trade left on another MT5 account no longer blocks this one. It is kept as it was and settled when that account reconnects.
- **Telegram:** the page's "Open the bot" button carries a one-time code. Tapping Start links that private chat as the owner's, so a wrong chat ID on the server no longer matters. The code is shown only to the signed-in owner, lasts an hour, works once, and only while he can't be reached.

## XAU Map on the gold chart (27 December 2026)
- `scanner/xaumap.py` works out the owner's TradingView indicator (source kept in `indicators/XAU_Map_V4.pine`) on closed candles; `GET /api/scanner/xaumap?tf=5|15|60|240`, owner only. Gold only, on when the gold chart opens. **Nothing in the auto trader reads it.**
- Checked against his own chart for 23 and 24 December: both signals, entries within 2 cents, same grades. VWAP differs by about a dollar because each feed counts activity differently.
- Prices are OANDA's with New York days, loaded only while the map is open (about two months of 5-minute candles, then top-ups).
- Left out: scalp mode (needs 3-minute candles or faster), the tables his chart hides by default, and the 1-hour sweep watch his clean view doesn't draw.
- Its own results are shown with it. On his TradingView chart: 34 trades, +0.03R each. That is not an edge.

## Sign-in and Telegram on phones (27 December 2026)
- Signed out, every screen shows a Sign in card. Signed in, Bots says so, which is why the button goes.
- Bots also shows whether Telegram is connected. Link codes survive a server update. A plain Start in a private chat with the bot also connects it, but only if alerts can't reach the owner now and Telegram says that person created the signals group. Group admins can't link themselves.

## Hazway Auto is the main record (27 December 2026)
- `/` opens Hazway Auto. The gold signal bot's own desk moved to `/gold`.
- The City, Command, League, OS live panels, weekly review and Took vs Skipped read Auto's trades through `mainframe.py`, from 25 December 2026 on. It only reshapes `scanner_paper`, `scanner_ideas` and `scanner_deals`; nothing is copied or deleted. `?book=gold` on `/api/state`, `/api/skipped`, `/api/review` and `/api/competition` still gives the gold bot's ledger, which `/gold` and `/classic` use.
- Took = the order reached MT5, with the account's real result once closed. Skipped = followed on paper but not sent. Ideas that failed a price check are counted, never given a result.
- Open trades' levels are hidden from anyone not signed in, as on the main page. City levels and badges started again.
- The gold signal bot, its Telegram group and its own loss limits are unchanged, and its calls still pass Auto's gates.
- **Ask by voice:** the phone's own speech recognition first; if that isn't available, a recording of up to 20 seconds goes to Groq's free Whisper (`POST /api/scanner/ask/voice`, owner only, not stored). Answers are read out by the device. It can still only read, never trade.

## Tested gold rules (27 Dec 2026)

`scanner/goldrules.py` and `scanner/gold_rules.json`. History: HistData 1-minute XAUUSD, 2009 to Jan 2026, 7,500 variants,
rules picked on 2009-2021 and scored on 2022-2026, costs 0.35 a trade plus overnight financing.

- **Core (3 rules):** H4 breakout, H4 pullback, Asia-hours H1 pullback. One gold trade at a time: about 85 a year, +130R over 17 years,
  40% winners, worst drop 33R, losing years 2012, 2017, 2021, 2023 and others. Can trade real money at half size, only with every switch on.
- **Daily set (31 rules):** adds activity (with the core, about one signal a day on roughly 6 days in 10). Thinner edge. Paper and demo only.
- Nothing that traded every day, and no short scalp, held up after costs.
- MT5 needs Hazway_Bridge_EA 1.27 (trailing stop, no break-even move on these trades). Re-test the core: `python tools/gold_rules_test.py xauusd_M1.parquet`.

The data is not the broker's feed and past results are not a promise.

### Chart-pattern setups, tested 27 Dec 2026

4-hour direction with 5 and 15 minute entries: support/resistance bounce and retest, floor pivots, structure shift, sweeps,
fair value gaps (plain and strong). 2,112 versions, same data and costs. Only one family stood up on both the picking years and
the unseen years: **sweep of a 1-hour swing, break back the other way leaving a gap, retest of the gap**, 5-minute, with the
4-hour 50 average, 07:00-17:00 UK, trailing stop at twice the risk. About 14 trades a year, +0.20R / +0.25R / +0.41R
(2009-17 / 2018-21 / 2022-26), worst drop 15R. Picked out of many, so treat it as unproven: paper and demo only.

## Published trader rules (paper and demo only)

20 published gold strategies were tested unchanged on OANDA 1-minute gold, January 2023 to 11 December 2026, 0.35 a trade. R = one trade's risk.

- Rene Balke range breakout (`gold-range`): +59R over 1475 trades, worst run 15R; 2023 -7, 2024 +10, 2025 +18, 2026 +37. On HistData 2009 to 2026 it is +77R at 0.35 cost and -35R at 0.6. Source: traderssecondbrain.com.
- Rayner Teo 4-hour third pullback (`gold-third`): +36R over 118 trades, worst run 6R. Also positive 2009 to 2026. Source: financialwisdomtv. Paper only: the MT5 connector cannot follow its 4-hour close exit.

No audited live record was seen for either. Their rules run without this site's news and Friday filters, and outside the daily-set limits.
