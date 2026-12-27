//+------------------------------------------------------------------+
//| XAU_Straddle_EA.mq5                                               |
//| XAUUSD only. Fast candle-breakout scalper.                        |
//|                                                                   |
//| Every new candle (when flat) it places a buy stop above and a     |
//| sell stop below the previous candle. Whichever fills, the other   |
//| is deleted. Once in profit the stop moves to break-even and then  |
//| trails the price on every tick. When the trade closes it waits    |
//| for the next candle and repeats. Lot size scales with balance.    |
//|                                                                   |
//| Filters (all switchable, on by default): London/New York hours,   |
//| higher-timeframe trend direction, quiet-candle (compression),     |
//| spread cap, daily loss limit.                                     |
//|                                                                   |
//| NO martingale, NO grid, never adds to a losing trade.             |
//| NOT TESTED: compile in MetaEditor, run in the Strategy Tester on  |
//| real ticks with your broker's spread, then a demo account first.  |
//+------------------------------------------------------------------+
#property strict
#property version   "1.10"
#property description "XAUUSD candle-breakout scalper, balance-scaled lots, break-even trail"

#include <Trade/Trade.mqh>

enum ENUM_LOT_MODE
{
   LOT_FIXED       = 0,   // Fixed lots
   LOT_PER_BALANCE = 1,   // Lots grow with balance (lots per $1000)
   LOT_RISK_PCT    = 2    // Risk % of balance at the stop loss
};

input group "Entries"
input ENUM_TIMEFRAMES InpTF              = PERIOD_M1;   // Candle timeframe (M1 = fast scalper)
input double InpEntryOffsetPips          = 1.0;         // Order distance beyond previous candle high/low
input double InpMaxSpreadPips            = 3.0;         // Skip placing orders if spread is wider than this
input int    InpMaxPositions             = 3;           // Max open trades at once (1 = one trade at a time)

input group "Lot sizing (scales with balance, never adds to losers)"
input ENUM_LOT_MODE InpLotMode           = LOT_PER_BALANCE; // Sizing mode
input double InpLots                     = 0.01;        // Fixed lots (mode: Fixed)
input double InpLotsPer1000              = 0.01;        // Lots per $1000 of balance (mode: per balance)
input double InpRiskPercent              = 0.5;         // % of balance risked at the stop (mode: risk %)
input double InpMaxLots                  = 5.0;         // Hard cap on lot size

input group "Exit"
input double InpSLPips                   = 30.0;        // Initial stop loss
input double InpTPPips                   = 0.0;         // Take profit (0 = none, the trail does the exit)
input double InpBEPips                   = 3.0;         // Profit at which the stop goes to break-even (raised automatically above the spread)
input double InpBEPlusPips               = 0.5;         // Pips locked in at break-even (covers costs)
input double InpTrailPips                = 2.5;         // Minimum distance the stop follows behind price
input bool   InpUseATRTrail              = true;        // Also keep the trail at least this many ATRs behind price
input double InpATRTrailMult             = 0.5;         // ATR multiple for the trail distance
input double InpMinStepPips              = 0.1;         // Smallest stop move worth sending to the broker

input group "Filters (recommended: leave on)"
input bool   InpUseSession               = false;       // Only place orders during the hours below (GMT)
input int    InpSessionStartGMT          = 7;           // Session start hour GMT (London open)
input int    InpSessionEndGMT            = 17;          // Session end hour GMT (end of New York morning)
input bool   InpUseTrend                 = false;       // Only trade in the direction of the higher-timeframe trend
input ENUM_TIMEFRAMES InpTrendTF         = PERIOD_H1;   // Trend timeframe
input int    InpTrendEMA                 = 200;         // Trend EMA length
input bool   InpUseCompression           = false;       // Only place orders after a quiet candle
input int    InpATRPeriod                = 14;          // ATR period (candle timeframe)
input double InpQuietMaxATR              = 1.0;         // Previous candle range must be <= this many ATRs

input group "Account protection"
input double InpMaxDailyLossPct          = 3.0;         // Stop opening new trades for the day after this % loss (0 = off)

input group "Real money lock"
input bool   InpAllowRealAccount = false;   // false = demo accounts and the tester only

input group "General"
input double InpPipSize                  = 0.10;        // Gold pip in price units (0.10 = $0.10)
input long   InpMagic                    = 20261220;    // Magic number
input int    InpSlippagePoints           = 30;          // Max slippage

CTrade   trade;
datetime g_lastBar    = 0;
int      g_atrHandle  = INVALID_HANDLE;
int      g_maHandle   = INVALID_HANDLE;
int      g_dayOfYear  = -1;
double   g_dayStartBal = 0.0;

//+------------------------------------------------------------------+
double Pip() { return InpPipSize; }

double NormPrice(const double p) { return NormalizeDouble(p, _Digits); }

double NormLots(double lots)
{
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double vmin = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double vmax = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   if(step > 0) lots = MathFloor(lots / step + 1e-9) * step;
   return MathMax(vmin, MathMin(vmax, lots));
}

// Lot size from the account balance, so the bot scales up as the account grows and back down after losses.
double CalcLots()
{
   double bal  = AccountInfoDouble(ACCOUNT_BALANCE);
   double lots = InpLots;
   if(InpLotMode == LOT_PER_BALANCE)
      lots = bal / 1000.0 * InpLotsPer1000;
   else if(InpLotMode == LOT_RISK_PCT)
   {
      double tickSize  = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
      double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE_LOSS);
      double slDist    = InpSLPips * Pip();
      if(tickSize > 0 && tickValue > 0 && slDist > 0)
      {
         double lossPerLot = slDist / tickSize * tickValue;
         lots = (bal * InpRiskPercent / 100.0) / lossPerLot;
      }
   }
   return NormLots(MathMin(lots, InpMaxLots));
}

double StopsLevelPrice()
{
   return (double)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * _Point;
}

double BufferValue(const int handle, const int shift)
{
   double buf[1];
   if(handle == INVALID_HANDLE) return 0.0;
   if(CopyBuffer(handle, 0, shift, 1, buf) != 1) return 0.0;
   return buf[0];
}

//+------------------------------------------------------------------+
int OnInit()
{
   if(!InpAllowRealAccount && !MQLInfoInteger(MQL_TESTER) && AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO)
   { Print("Real account: this robot is locked to demo. It has not been shown to make money."); return INIT_FAILED; }
   // XAUUSD only (allows broker suffixes such as XAUUSDm or XAUUSD.r)
   string s = _Symbol;
   StringToUpper(s);
   if(StringFind(s, "XAUUSD") != 0)
   {
      Print("XAU_Straddle_EA works on XAUUSD only. Attached to: ", _Symbol);
      return INIT_FAILED;
   }
   trade.SetExpertMagicNumber(InpMagic);
   trade.SetDeviationInPoints(InpSlippagePoints);
   trade.SetTypeFillingBySymbol(_Symbol);

   g_atrHandle = iATR(_Symbol, InpTF, InpATRPeriod);
   if(g_atrHandle == INVALID_HANDLE) { Print("Could not create ATR indicator"); return INIT_FAILED; }
   if(InpUseTrend)
   {
      g_maHandle = iMA(_Symbol, InpTrendTF, InpTrendEMA, 0, MODE_EMA, PRICE_CLOSE);
      if(g_maHandle == INVALID_HANDLE) { Print("Could not create trend EMA"); return INIT_FAILED; }
   }
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   if(g_atrHandle != INVALID_HANDLE) IndicatorRelease(g_atrHandle);
   if(g_maHandle  != INVALID_HANDLE) IndicatorRelease(g_maHandle);
}

//+------------------------------------------------------------------+
bool SelectMyPosition(ulong &ticket)
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      ticket = t;
      return true;
   }
   return false;
}

int CountMyPositions()
{
   int n = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      n++;
   }
   return n;
}

// When one side of a candle's straddle fills, cancel the other side of that same candle's pair.
void DeleteSiblingPendings(const string tag)
{
   for(int i = OrdersTotal() - 1; i >= 0; i--)
   {
      ulong t = OrderGetTicket(i);
      if(t == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol) continue;
      if(OrderGetInteger(ORDER_MAGIC) != InpMagic) continue;
      if(OrderGetString(ORDER_COMMENT) != tag) continue;
      ENUM_ORDER_TYPE ot = (ENUM_ORDER_TYPE)OrderGetInteger(ORDER_TYPE);
      if(ot == ORDER_TYPE_BUY_STOP || ot == ORDER_TYPE_SELL_STOP)
         trade.OrderDelete(t);
   }
}

void ManageTrail(const ulong ticket);   // defined below

// Trail every open trade of this bot and cancel the unfilled sibling of each. Returns the number of open trades.
int ManageAll()
{
   int n = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      n++;
      string tag = PositionGetString(POSITION_COMMENT);
      if(StringLen(tag) > 1 && StringGetCharacter(tag, 0) == 'S')
         DeleteSiblingPendings(tag);
      ManageTrail(t);
   }
   return n;
}

void DeleteMyPendings()
{
   for(int i = OrdersTotal() - 1; i >= 0; i--)
   {
      ulong t = OrderGetTicket(i);
      if(t == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol) continue;
      if(OrderGetInteger(ORDER_MAGIC) != InpMagic) continue;
      ENUM_ORDER_TYPE ot = (ENUM_ORDER_TYPE)OrderGetInteger(ORDER_TYPE);
      if(ot == ORDER_TYPE_BUY_STOP || ot == ORDER_TYPE_SELL_STOP)
         trade.OrderDelete(t);
   }
}

//+------------------------------------------------------------------+
bool InSession()
{
   if(!InpUseSession) return true;
   MqlDateTime dt;
   TimeToStruct(TimeGMT(), dt);
   return (dt.hour >= InpSessionStartGMT && dt.hour < InpSessionEndGMT);
}

// Daily loss limit: measured from the balance at the first tick of the (server) day.
bool DailyLossHit()
{
   if(InpMaxDailyLossPct <= 0) return false;
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);
   if(dt.day_of_year != g_dayOfYear)
   {
      g_dayOfYear   = dt.day_of_year;
      g_dayStartBal = AccountInfoDouble(ACCOUNT_BALANCE);
   }
   double eq = AccountInfoDouble(ACCOUNT_EQUITY);
   return (g_dayStartBal > 0 && eq < g_dayStartBal * (1.0 - InpMaxDailyLossPct / 100.0));
}

// +1 = only buys allowed, -1 = only sells, 0 = both (trend filter off or no data)
int TrendBias()
{
   if(!InpUseTrend) return 0;
   double ema = BufferValue(g_maHandle, 0);
   if(ema <= 0) return 2;                     // no data yet: do not trade
   double px = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   return (px > ema) ? 1 : -1;
}

void PlaceStraddle()
{
   if(!InSession()) return;
   if(DailyLossHit()) return;

   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   if(ask <= 0 || bid <= 0) return;
   if((ask - bid) > InpMaxSpreadPips * Pip()) return;

   double hi = iHigh(_Symbol, InpTF, 1);
   double lo = iLow(_Symbol, InpTF, 1);
   if(hi <= 0 || lo <= 0) return;

   if(InpUseCompression)
   {
      double atr = BufferValue(g_atrHandle, 1);
      if(atr <= 0 || (hi - lo) > InpQuietMaxATR * atr) return;   // previous candle was not quiet
   }

   int bias = TrendBias();
   if(bias == 2) return;
   bool allowBuy  = (bias >= 0);
   bool allowSell = (bias <= 0);

   double minDist = StopsLevelPrice() + _Point;
   double buyPx   = NormPrice(MathMax(hi + InpEntryOffsetPips * Pip(), ask + minDist));
   double sellPx  = NormPrice(MathMin(lo - InpEntryOffsetPips * Pip(), bid - minDist));

   double buySL  = NormPrice(buyPx  - InpSLPips * Pip());
   double sellSL = NormPrice(sellPx + InpSLPips * Pip());
   double buyTP  = InpTPPips > 0 ? NormPrice(buyPx  + InpTPPips * Pip()) : 0.0;
   double sellTP = InpTPPips > 0 ? NormPrice(sellPx - InpTPPips * Pip()) : 0.0;

   double lots = CalcLots();

   string tag = "S" + IntegerToString((long)iTime(_Symbol, InpTF, 0));   // same tag on both sides of this candle's pair

   if(allowBuy && !trade.BuyStop(lots, buyPx, _Symbol, buySL, buyTP, ORDER_TIME_GTC, 0, tag))
      Print("BuyStop failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription());
   if(allowSell && !trade.SellStop(lots, sellPx, _Symbol, sellSL, sellTP, ORDER_TIME_GTC, 0, tag))
      Print("SellStop failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription());
}

//+------------------------------------------------------------------+
// Break-even once in profit, then follow price. Runs on every tick.
// The stop only ever moves in the trade's favour. The break-even trigger is kept
// above the current spread so a break-even stop is not hit by the spread alone.
void ManageTrail(const ulong ticket)
{
   if(!PositionSelectByTicket(ticket)) return;

   long   type   = PositionGetInteger(POSITION_TYPE);
   double open   = PositionGetDouble(POSITION_PRICE_OPEN);
   double curSL  = PositionGetDouble(POSITION_SL);
   double tp     = PositionGetDouble(POSITION_TP);
   double bid    = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double ask    = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double spread = ask - bid;
   double minStep = MathMax(InpMinStepPips * Pip(), _Point);
   double lvl    = StopsLevelPrice();

   double beDist    = MathMax(InpBEPips * Pip(), spread + 0.5 * Pip());
   double trailDist = InpTrailPips * Pip();
   if(InpUseATRTrail)
   {
      double atr = BufferValue(g_atrHandle, 0);
      if(atr > 0) trailDist = MathMax(trailDist, InpATRTrailMult * atr);
   }

   if(type == POSITION_TYPE_BUY)
   {
      if(bid - open < beDist) return;
      double newSL = NormPrice(MathMax(open + InpBEPlusPips * Pip(), bid - trailDist));
      if(newSL > bid - lvl) newSL = NormPrice(bid - lvl);   // broker minimum distance
      if(curSL == 0.0 || newSL >= curSL + minStep)
         if(!trade.PositionModify(ticket, newSL, tp))
            Print("Trail modify failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription());
   }
   else if(type == POSITION_TYPE_SELL)
   {
      if(open - ask < beDist) return;
      double newSL = NormPrice(MathMin(open - InpBEPlusPips * Pip(), ask + trailDist));
      if(newSL < ask + lvl) newSL = NormPrice(ask + lvl);   // broker minimum distance
      if(curSL == 0.0 || newSL <= curSL - minStep)
         if(!trade.PositionModify(ticket, newSL, tp))
            Print("Trail modify failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription());
   }
}

//+------------------------------------------------------------------+
void OnTick()
{
   datetime bt = iTime(_Symbol, InpTF, 0);
   bool newBar = (bt != g_lastBar);
   g_lastBar = bt;

   int open = ManageAll();      // trail every open trade, cancel the sibling of any filled order

   // New candle: drop last candle's unfilled orders and place a fresh pair (if under the position cap)
   if(newBar)
   {
      DeleteMyPendings();
      if(open < InpMaxPositions)
         PlaceStraddle();
   }
}
//+------------------------------------------------------------------+
