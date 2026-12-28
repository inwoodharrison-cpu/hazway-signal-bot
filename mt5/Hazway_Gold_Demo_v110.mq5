//+------------------------------------------------------------------+
//| Hazway_Gold_EA.mq5  -  XAUUSD trend-pullback bot                  |
//|                                                                   |
//| ENTRY  : M15 trend (two EMAs) decides the direction. On M5 the    |
//|          bot waits for a dip back to the EMA and a confirming     |
//|          candle, then enters at market. Skips spikes, wide        |
//|          spreads and dead hours.                                  |
//| STOP   : beyond recent closed M5 structure, 60-100 Hazway pips. |
//| EXIT   : 40% at 1R, 40% at 2R, 20% at 3R when representable.     |
//|          Unsplittable lots use full 3R, BE at 1R and trailing.   |
//|          Never increase size for partials. Demo/tester ONLY.    |
//| SAFETY : risk-based lots, margin guard, daily loss limit, pause   |
//|          after a losing streak, kill switch from the dashboard.   |
//| No martingale, no grid. NOT YET BACKTESTED: test before live.     |
//+------------------------------------------------------------------+
#property strict
#property version   "1.10"
#property description "Hazway Gold demo validation: sweep guard, structural stop and R exits"

#include <Trade/Trade.mqh>

enum ENUM_LOT_MODE
{
   LOT_FIXED    = 0,   // Fixed lots
   LOT_RISK_PCT = 1    // Risk % of balance at the stop
};

input group "Entry (trend + pullback)"
input ENUM_TIMEFRAMES InpTrendTF         = PERIOD_M15;  // Trend timeframe
input int    InpTrendFast                = 21;          // Trend fast EMA
input int    InpTrendSlow                = 55;          // Trend slow EMA
input ENUM_TIMEFRAMES InpEntryTF         = PERIOD_M5;   // Entry timeframe
input int    InpPullbackEMA              = 20;          // Pullback EMA (entry timeframe)
input int    InpStructEMA                = 50;          // Price must stay on the right side of this EMA
input int    InpATRPeriod                = 14;          // ATR period (entry timeframe)
input double InpMaxChaseATR              = 1.0;         // Skip if the signal candle closes more than this many ATR from the pullback EMA
input double InpMaxCandleATR             = 2.5;         // Skip spike candles bigger than this many ATR
input double InpMinATRPips               = 10.0;        // Skip dead markets: ATR must be at least this many pips

input group "Filters"
input double InpMaxSpreadPips            = 4.0;         // No entries if spread is wider than this
input double InpMaxSpreadATR             = 0.30;        // ...or wider than this fraction of ATR
input bool   InpUseSession               = false;       // true = only trade inside the session below; false = trade whenever the market is open
input int    InpSessionStartHour         = 9;           // Session start (SERVER time)
input int    InpSessionEndHour           = 22;          // Session end (SERVER time)
input int    InpMaxPositions             = 2;           // Max open trades (a 2nd is only added once the 1st is protected)

input group "Stop loss"
input double InpSLATRMult                = 1.2;         // Stop distance in ATRs
input double InpMinSLPips                = 60.0;        // Stop never tighter than this (10 pips = a $1 move in gold)
input double InpMaxSLPips                = 100.0;        // Stop never wider than this

input group "Exits"
input double InpBERMult                  = 1.0;         // Move stop to break-even after this many times the trade's risk in profit (1.0 = at one times the stop distance)
input double InpBEPlusPips               = 0.5;         // Pips locked above/below break-even
input double InpTrailATRMult             = 1.0;         // Runner trails this many ATRs behind price
input double InpMinStepPips              = 0.3;         // Smallest stop move worth sending

input group "Lot sizing"
input ENUM_LOT_MODE InpLotMode           = LOT_RISK_PCT; // Sizing mode
input double InpFixedLots                = 0.01;        // Fixed lots
input double InpRiskPercent              = 1.0;         // % of current equity risked at the stop
input double InpMaxRiskPct               = 1.0;        // Skip a trade if even the minimum lot risks more than this % of balance
input double InpMaxLots                  = 5.0;         // Hard cap on lot size
input double InpMaxMarginUsePct          = 50.0;        // Skip if margin would use more than this % of free margin (0 = off)

input group "Account protection"
input double InpMaxDailyLossPct          = 2.0;         // No new trades for the day after this % loss (0 = off)
input int    InpMaxConsecLosses          = 3;           // Pause after this many real losses in a row (0 = off)
input int    InpCooldownMinutes          = 30;          // ...for this long
input double InpDailyTarget              = 100.0;       // Daily profit goal, shown on the dashboard (0 = off)
input bool   InpStopAtTarget             = false;       // Stop new trades for the day once the goal is reached

// This trial build has a hard demo/tester lock.

input group "General"
input double InpPipSize                  = 0.10;        // Gold pip in price units
input long   InpMagic                    = 20270111;    // Magic number
input int    InpSlippagePoints           = 40;          // Max slippage

#define STATUS_FILE "HZ_demo_status.json"
#define CMD_FILE    "HZ_demo_cmd.txt"
#define PAUSE_GV    "HZ_DEMO_PAUSED"

CTrade   trade;
int      hTrendFast = INVALID_HANDLE, hTrendSlow = INVALID_HANDLE, hPull = INVALID_HANDLE, hStruct = INVALID_HANDLE, hATR = INVALID_HANDLE;
bool     g_paused = false;
string   g_lastCmd = "";
double   g_extraDist = 0.0;      // learned: extra distance the broker needs beyond its reported stops level
ulong    g_failUntilMs = 0;
double   g_todayPnl = 0.0;
int      g_consecLoss = 0;
datetime g_lastLossTime = 0;
datetime g_lastMsg = 0;
int      g_dayOfYear = -1;
double   g_dayStartBal = 0.0;
int      g_sigDir = 0;           // pending signal for the current bar: +1 buy, -1 sell
string   g_lastSignal = "none";
string   g_why = "";             // why the bot is not entering right now

void RefreshStats();

//+------------------------------------------------------------------+
double Pip() { return InpPipSize; }
double NormPrice(const double p) { return NormalizeDouble(p, _Digits); }
bool   Tester() { return (bool)MQLInfoInteger(MQL_TESTER); }

double NormLots(double lots)
{
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double vmin = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double vmax = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   if(step > 0) lots = MathFloor(lots / step + 1e-9) * step;
   return MathMax(vmin, MathMin(vmax, lots));
}

double Buf(const int handle, const int shift)
{
   double b[1];
   if(handle == INVALID_HANDLE) return 0.0;
   if(CopyBuffer(handle, 0, shift, 1, b) != 1) return 0.0;
   return b[0];
}

double Atr() { return Buf(hATR, 1); }
double StopsLevelPrice() { return (double)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * _Point + g_extraDist; }
double OneLotMoney(const double dist)    // money lost per 1.0 lot if price moves `dist`
{
   double ts = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double tv = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE_LOSS);
   if(ts <= 0 || tv <= 0) return 0.0;
   return dist / ts * tv;
}

void OnOrderFail(const uint rc)
{
   bool priceErr = (rc == TRADE_RETCODE_INVALID_PRICE || rc == TRADE_RETCODE_INVALID_STOPS);
   g_failUntilMs = GetTickCount64() + (priceErr ? 400 : 1500);
   if(priceErr && g_extraDist < 3.0)
   {
      g_extraDist += 0.05;
      Print("Broker rejected the price/stop. Widening the safety distance to +", DoubleToString(g_extraDist, 2));
   }
}

double ClampedSL()      // stop distance for a new trade, in price units
{
   double atr = Atr();
   double d = InpSLATRMult * atr;
   d = MathMax(d, InpMinSLPips * Pip());
   d = MathMin(d, InpMaxSLPips * Pip());
   d = MathMax(d, StopsLevelPrice() + 5 * _Point);
   return d;
}

double FloorLots(const double lots)
{
   double step=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP);
   if(step<=0) return 0;
   return NormalizeDouble(MathFloor(lots/step+1e-9)*step,8);
}

double LotsFor(const double slDist)
{
   double eq=AccountInfoDouble(ACCOUNT_EQUITY);
   double per1=OneLotMoney(slDist);
   if(eq<=0 || per1<=0) return 0;
   double allowed=eq*MathMin(InpRiskPercent,InpMaxRiskPct)/100.0/per1;
   double proposed=InpLotMode==LOT_FIXED ? MathMin(InpFixedLots,allowed) : allowed;
   double lots=FloorLots(MathMin(proposed,MathMin(InpMaxLots,SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MAX))));
   // Do not round UP to broker minimum. A small account needs smaller actual exposure.
   if(lots+1e-9<SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN)) return 0;
   return lots;
}

//+------------------------------------------------------------------+
int OnInit()
{
   if(!MQLInfoInteger(MQL_TESTER) && AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO)
   { Print("Real account: this robot is locked to demo. It has not been shown to make money."); return INIT_FAILED; }
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
   { Print("Demo validation requires a hedging account for ticket-specific partials."); return INIT_FAILED; }
   if(InpMagic != 20270111 || InpEntryTF != PERIOD_M5 || InpPipSize != 0.10 || InpMinSLPips < 60 || InpMaxSLPips > 100 || InpMinSLPips > InpMaxSLPips || InpBERMult != 1.0 || InpRiskPercent <= 0 || InpMaxRiskPct <= 0 || InpRiskPercent > 1 || InpMaxRiskPct > 1 || InpMaxMarginUsePct <= 0 || InpMaxMarginUsePct > 50)
   { Print("Invalid validation settings: use default M5, magic, pip definition, risk and stop range."); return INIT_PARAMETERS_INCORRECT; }
   string s = _Symbol; StringToUpper(s);
   if(StringFind(s, "XAUUSD") != 0) { Print("Hazway_Gold_EA works on XAUUSD only. Attached to: ", _Symbol); return INIT_FAILED; }
   trade.SetExpertMagicNumber(InpMagic);
   trade.SetDeviationInPoints(InpSlippagePoints);
   trade.SetTypeFillingBySymbol(_Symbol);
   hTrendFast = iMA(_Symbol, InpTrendTF, InpTrendFast, 0, MODE_EMA, PRICE_CLOSE);
   hTrendSlow = iMA(_Symbol, InpTrendTF, InpTrendSlow, 0, MODE_EMA, PRICE_CLOSE);
   hPull      = iMA(_Symbol, InpEntryTF, InpPullbackEMA, 0, MODE_EMA, PRICE_CLOSE);
   hStruct    = iMA(_Symbol, InpEntryTF, InpStructEMA, 0, MODE_EMA, PRICE_CLOSE);
   hATR       = iATR(_Symbol, InpEntryTF, InpATRPeriod);
   if(hTrendFast == INVALID_HANDLE || hTrendSlow == INVALID_HANDLE || hPull == INVALID_HANDLE || hStruct == INVALID_HANDLE || hATR == INVALID_HANDLE)
   { Print("Could not create indicators"); return INIT_FAILED; }
   if(!Tester() && GlobalVariableCheck(PAUSE_GV)) g_paused = (GlobalVariableGet(PAUSE_GV) > 0.5);
   if(!Tester()) EventSetTimer(1);
   Print("Hazway_Gold_EA started on ", _Symbol, ". Stops level ", SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL),
         " points. Min lot ", DoubleToString(SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN), 2), ". Paused: ", g_paused);
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   int h[5] = {hTrendFast, hTrendSlow, hPull, hStruct, hATR};
   for(int i = 0; i < 5; i++) if(h[i] != INVALID_HANDLE) IndicatorRelease(h[i]);
}

//+------------------------------------------------------------------+
// Per-trade memory (survives restarts): original risk, original volume, exit stage.
string GVn(const string k, const ulong t) { return "HZ_DEMO_" + k + "_" + (string)t; }
double GVget(const string k, const ulong t, const double def) { string n = GVn(k, t); return GlobalVariableCheck(n) ? GlobalVariableGet(n) : def; }
void   GVset(const string k, const ulong t, const double v) { GlobalVariableSet(GVn(k, t), v); }

int CountPositions()
{
   int n = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol || PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      n++;
   }
   return n;
}

// -1/0/+1: direction of open trades, 2 = mixed
int OpenDirection(bool &allProtected)
{
   int dir = 0; allProtected = true;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol || PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      int d = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY) ? 1 : -1;
      if(dir == 0) dir = d; else if(dir != d) dir = 2;
      double open = PositionGetDouble(POSITION_PRICE_OPEN), sl = PositionGetDouble(POSITION_SL);
      bool prot = (d == 1) ? (sl >= open) : (sl > 0 && sl <= open);
      if(!prot) allProtected = false;
   }
   return dir;
}

//+------------------------------------------------------------------+
void SetPaused(const bool p) { g_paused = p; if(!Tester()) GlobalVariableSet(PAUSE_GV, p ? 1.0 : 0.0); }

void CloseAllPositions()
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol || PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      if(!trade.PositionClose(t)) Print("Kill: could not close ", t, ": ", trade.ResultRetcodeDescription());
   }
}

void KillAll()
{
   SetPaused(true);
   CloseAllPositions();
   Print("KILL SWITCH: all trades closed, bot paused.");
}

void ProcessCommand()
{
   if(!FileIsExist(CMD_FILE, FILE_COMMON)) return;
   int h = FileOpen(CMD_FILE, FILE_READ | FILE_TXT | FILE_ANSI | FILE_COMMON | FILE_SHARE_READ | FILE_SHARE_WRITE);
   if(h == INVALID_HANDLE) return;
   string cmd = FileReadString(h);
   FileClose(h);
   FileDelete(CMD_FILE, FILE_COMMON);
   StringTrimLeft(cmd); StringTrimRight(cmd); StringToLower(cmd);
   if(cmd == "") return;
   g_lastCmd = cmd;
   if(cmd == "kill")        KillAll();
   else if(cmd == "pause")  { SetPaused(true);  Print("Dashboard: paused (no new entries)."); }
   else if(cmd == "resume") { SetPaused(false); Print("Dashboard: resumed."); }
}

//+------------------------------------------------------------------+
bool DailyLossHit()
{
   if(InpMaxDailyLossPct <= 0) return false;
   MqlDateTime dt; TimeToStruct(TimeCurrent(), dt);
   if(dt.day_of_year != g_dayOfYear) { g_dayOfYear = dt.day_of_year; g_dayStartBal = AccountInfoDouble(ACCOUNT_BALANCE); }
   double eq = AccountInfoDouble(ACCOUNT_EQUITY);
   return (g_dayStartBal > 0 && eq < g_dayStartBal * (1.0 - InpMaxDailyLossPct / 100.0));
}

bool InCooldown()
{
   if(InpMaxConsecLosses <= 0 || g_consecLoss < InpMaxConsecLosses) return false;
   return (TimeCurrent() - g_lastLossTime < InpCooldownMinutes * 60);
}

bool InSession()
{
   if(!InpUseSession) return true;
   MqlDateTime dt; TimeToStruct(TimeCurrent(), dt);
   if(InpSessionStartHour <= InpSessionEndHour) return (dt.hour >= InpSessionStartHour && dt.hour < InpSessionEndHour);
   return (dt.hour >= InpSessionStartHour || dt.hour < InpSessionEndHour);
}

bool MarginOk(const ENUM_ORDER_TYPE type, const double lots, const double price)
{
   if(InpMaxMarginUsePct <= 0) return true;
   double need = 0;
   if(!OrderCalcMargin(type, _Symbol, lots, price, need)) { g_why="broker margin calculation unavailable"; return false; }
   double freeM = AccountInfoDouble(ACCOUNT_MARGIN_FREE);
   if(need <= freeM * InpMaxMarginUsePct / 100.0) return true;
   if(TimeCurrent() - g_lastMsg > 300) { g_lastMsg = TimeCurrent(); Print("Not enough free margin for ", DoubleToString(lots, 2), " lots (needs ", DoubleToString(need, 2), ", free ", DoubleToString(freeM, 2), ")."); }
   return false;
}

//+------------------------------------------------------------------+
// +1 up, -1 down, 0 no clear trend (M15 EMAs)
int TrendDir()
{
   double f1 = Buf(hTrendFast, 1), s1 = Buf(hTrendSlow, 1), f4 = Buf(hTrendFast, 4);
   double c1 = iClose(_Symbol, InpTrendTF, 1);
   if(f1 <= 0 || s1 <= 0 || f4 <= 0) return 0;
   if(f1 > s1 && c1 > s1 && f1 > f4) return 1;
   if(f1 < s1 && c1 < s1 && f1 < f4) return -1;
   return 0;
}

// Evaluate the entry rules on the bar that just closed.
int EvaluateSignal()
{
   int trend = TrendDir();
   if(trend == 0) { g_why = "no clear trend"; return 0; }
   double atr = Atr();
   if(atr <= 0) { g_why = "waiting for data"; return 0; }
   if(atr < InpMinATRPips * Pip()) { g_why = "market too quiet"; return 0; }

   double o1 = iOpen(_Symbol, InpEntryTF, 1), c1 = iClose(_Symbol, InpEntryTF, 1), h1 = iHigh(_Symbol, InpEntryTF, 1), l1 = iLow(_Symbol, InpEntryTF, 1);
   double l2 = iLow(_Symbol, InpEntryTF, 2), h2 = iHigh(_Symbol, InpEntryTF, 2), c2 = iClose(_Symbol, InpEntryTF, 2);
   double e1 = Buf(hPull, 1), e2 = Buf(hPull, 2), st1 = Buf(hStruct, 1);
   if(e1 <= 0 || e2 <= 0 || st1 <= 0) return 0;
   if((h1 - l1) > InpMaxCandleATR * atr) { g_why = "spike candle, skipped"; return 0; }

   if(trend == 1)
   {
      bool dipped = (l1 <= e1) || (l2 <= e2);
      bool confirm = (c1 > o1) && (c1 > e1) && (c1 > c2);
      bool notChase = ((c1 - e1) <= InpMaxChaseATR * atr);
      if(dipped && confirm && notChase && c1 > st1) { g_why = ""; return 1; }
      g_why = "uptrend, waiting for a dip to the EMA";
   }
   else
   {
      bool dipped = (h1 >= e1) || (h2 >= e2);
      bool confirm = (c1 < o1) && (c1 < e1) && (c1 < c2);
      bool notChase = ((e1 - c1) <= InpMaxChaseATR * atr);
      if(dipped && confirm && notChase && c1 < st1) { g_why = ""; return -1; }
      g_why = "downtrend, waiting for a bounce to the EMA";
   }
   return 0;
}

// Use only completed M5 candles. Same signal-direction rule as paper scanner.
bool SweepHold(const int dir,const double mid)
{
   if(Bars(_Symbol,PERIOD_M5)<16) { g_why="waiting for closed liquidity history"; return true; }
   for(int i=1;i<=2;i++)
   {
      double hh=-DBL_MAX,ll=DBL_MAX,avgRange=0;
      for(int k=i+1;k<=i+12;k++)
      {
         double h=iHigh(_Symbol,PERIOD_M5,k),l=iLow(_Symbol,PERIOD_M5,k);
         if(h<=0 || l<=0) return true;
         hh=MathMax(hh,h); ll=MathMin(ll,l); avgRange+=h-l;
      }
      double margin=MathMax(Pip(),.05*avgRange/12.0);
      double c=iClose(_Symbol,PERIOD_M5,i);
      bool up=iHigh(_Symbol,PERIOD_M5,i)>=hh+margin && c<hh;
      bool down=iLow(_Symbol,PERIOD_M5,i)<=ll-margin && c>ll;
      if(!up && !down) continue;
      if(up && down) { g_why="two-sided liquidity sweep"; return true; }
      double latest=iClose(_Symbol,PERIOD_M5,1);
      if(i>1 && ((up && latest>hh)||(down && latest<ll))) break;
      if((up && dir>0)||(down && dir<0)) { g_why="failed breakout: avoid chasing liquidity sweep"; return true; }
      break; // opposite reclaim can qualify only through normal strategy confirms
   }
   double high=-DBL_MAX,low=DBL_MAX,prevHigh=-DBL_MAX,prevLow=DBL_MAX;
   for(int i=1;i<=13;i++)
   {
      double h=iHigh(_Symbol,PERIOD_M5,i),l=iLow(_Symbol,PERIOD_M5,i);
      if(i<=12) { high=MathMax(high,h); low=MathMin(low,l); }
      if(i>=2) { prevHigh=MathMax(prevHigh,h); prevLow=MathMin(prevLow,l); }
   }
   double last=iClose(_Symbol,PERIOD_M5,1);
   if((dir>0 && mid>high+Pip() && last<=prevHigh)||(dir<0 && mid<low-Pip() && last>=prevLow))
   { g_why="unconfirmed liquidity break"; return true; }
   return false;
}

double StructuralSL(const int dir,const double entry,const double spread)
{
   if(Bars(_Symbol,PERIOD_M5)<16 || Atr()<=0) return 0;
   double anchor=(dir>0)?DBL_MAX:-DBL_MAX;
   for(int i=1;i<=3;i++)
      anchor=(dir>0)?MathMin(anchor,iLow(_Symbol,PERIOD_M5,i)):MathMax(anchor,iHigh(_Symbol,PERIOD_M5,i));
   if(anchor<=0) return 0;
   double buffer=MathMax(5*Pip(),MathMax(.15*Atr(),1.5*spread));
   double required=dir*(entry-anchor)+buffer;
   double risk=MathMax(InpMinSLPips*Pip(),MathMax(required,MathMax(InpSLATRMult*Atr(),StopsLevelPrice()+5*_Point+spread)));
   if(required<=0 || risk>InpMaxSLPips*Pip()) return 0;
   return risk;
}

bool EntryAllowed(const int dir)
{
   if(g_paused) { g_why = "paused"; return false; }
   if(DailyLossHit()) { g_why = "daily loss limit"; return false; }
   if(InpStopAtTarget && InpDailyTarget > 0 && g_todayPnl >= InpDailyTarget) { g_why = "daily goal reached"; return false; }
   if(InCooldown()) { g_why = "cooling down after losses"; return false; }
   if(!InSession()) { g_why = "outside trading hours"; return false; }
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK), bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double spread = ask - bid, atr = Atr();
   if(SweepHold(dir,(ask+bid)/2)) return false;
   if(spread > InpMaxSpreadPips * Pip()) { g_why = "spread too wide"; return false; }
   if(atr > 0 && spread > InpMaxSpreadATR * atr) { g_why = "spread too big vs volatility"; return false; }
   bool prot; int od = OpenDirection(prot);
   int n = CountPositions();
   if(n >= InpMaxPositions) { g_why = "max trades open"; return false; }
   if(n > 0 && (od != dir || !prot)) { g_why = "waiting for open trade to be protected"; return false; }
   return true;
}

void TryEnter()
{
   if(g_sigDir == 0) return;
   if(GetTickCount64() < g_failUntilMs) return;
   int dir = g_sigDir;
   if(!EntryAllowed(dir)) return;

   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK), bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double entry=dir>0?ask:bid;
   double slDist = StructuralSL(dir,entry,ask-bid);
   if(slDist<=0) { g_why="structural stop outside permitted range"; return; }
   double lots = LotsFor(slDist);
   if(lots<=0) { g_why="broker minimum lot exceeds risk cap"; return; }
   double bal = AccountInfoDouble(ACCOUNT_EQUITY);
   double riskMoney = lots * OneLotMoney(slDist);
   if(bal > 0 && riskMoney > bal * InpMaxRiskPct / 100.0)
   {
      g_why = "trade risk above limit for this balance";
      if(TimeCurrent() - g_lastMsg > 300) { g_lastMsg = TimeCurrent(); Print("Skipped: minimum lot risks ", DoubleToString(riskMoney, 2), " (", DoubleToString(riskMoney / bal * 100, 1), "% of balance)."); }
      g_sigDir = 0;
      return;
   }
   ENUM_ORDER_TYPE ot = (dir > 0) ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   if(!MarginOk(ot, lots, dir > 0 ? ask : bid)) return;

   double sl = (dir > 0) ? NormPrice(ask - slDist) : NormPrice(bid + slDist);
   double tp=NormPrice(entry+dir*3*slDist);
   bool ok = (dir > 0) ? trade.Buy(lots, _Symbol, 0, sl, tp, "HZ_DEMO") : trade.Sell(lots, _Symbol, 0, sl, tp, "HZ_DEMO");
   if(ok && (trade.ResultRetcode()==TRADE_RETCODE_DONE || trade.ResultRetcode()==TRADE_RETCODE_DONE_PARTIAL || trade.ResultRetcode()==TRADE_RETCODE_PLACED))
   {
      g_lastSignal = (dir > 0 ? "BUY " : "SELL ") + TimeToString(TimeCurrent(), TIME_DATE | TIME_MINUTES);
      g_sigDir = 0;
   }
   else
   {
      Print("Entry failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription());
      OnOrderFail(trade.ResultRetcode());
   }
}

//+------------------------------------------------------------------+
// Break-even, partials and trailing for every open trade.
void ManagePositions()
{
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID), ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double spread = ask - bid;
   double vmin = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double atr = Atr();
   double minStep = MathMax(InpMinStepPips * Pip(), _Point);
   double lvl = StopsLevelPrice();

   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol || PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;

      bool   buy  = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      double open = PositionGetDouble(POSITION_PRICE_OPEN);
      double sl   = PositionGetDouble(POSITION_SL);
      double vol  = PositionGetDouble(POSITION_VOLUME);

      // Every trade must have a stop. If one is ever missing, put one on straight away.
      if(sl <= 0.0)
      {
         double eSL = buy ? NormPrice(open - ClampedSL()) : NormPrice(open + ClampedSL());
         if(trade.PositionModify(t, eSL, PositionGetDouble(POSITION_TP))) { sl = eSL; Print("Safety: added a missing stop on ", t); }
         else { Print("Safety: could not add a stop on ", t, ": ", trade.ResultRetcodeDescription()); OnOrderFail(trade.ResultRetcode()); }
      }

      double risk = GVget("r", t, 0.0);
      if(risk <= 0) { risk = (sl > 0) ? MathAbs(open - sl) : ClampedSL(); GVset("r", t, risk); }
      double origVol = GVget("v", t, 0.0);
      if(origVol <= 0) { origVol = vol; GVset("v", t, origVol); }
      int stage = (int)GVget("s", t, 0.0);

      double pd = buy ? (bid - open) : (open - ask);      // profit distance (price units)
      double part=FloorLots(origVol*.4);
      double step=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP);
      // Exact 40/40/20 only where broker volume step can represent it.
      bool canSplit=(part>=vmin-1e-9 && origVol-2*part>=vmin-1e-9 && MathAbs(part-origVol*.4)<1e-8);
      if(canSplit && step>0)
      {
         // Reconcile remaining size after terminal restart / broker partial fills.
         if(vol<=origVol-2*part+step*.25) stage=2;
         else if(vol<=origVol-part+step*.25) stage=(int)MathMax(stage,1);
         GVset("s",t,stage);
         while(stage<2 && pd>=(stage+1)*risk && GetTickCount64()>=g_failUntilMs)
         {
            double desiredRemaining=origVol-(stage+1)*part;
            double closeQty=FloorLots(vol-desiredRemaining);
            if(closeQty<vmin-1e-9 || vol-closeQty<vmin-1e-9) break;
            bool sent=trade.PositionClosePartial(t,closeQty);
            uint rc=trade.ResultRetcode();
            if(!sent || (rc!=TRADE_RETCODE_DONE && rc!=TRADE_RETCODE_DONE_PARTIAL)) { OnOrderFail(rc); break; }
            if(!PositionSelectByTicket(t)) break;
            double nextVol=PositionGetDouble(POSITION_VOLUME);
            if(nextVol>desiredRemaining+step*.25 || nextVol>=vol) { vol=nextVol; break; }
            vol=nextVol; stage++; GVset("s",t,stage);
            Print("Hazway demo 40% partial confirmed, stage ",stage," ticket ",t);
         }
      }
      if(!PositionSelectByTicket(t)) continue;
      // Align final broker TP with actual entry and original stop after slippage.
      double finalTP=NormPrice(open+(buy?1:-1)*3*risk);
      double oldTP=PositionGetDouble(POSITION_TP);
      if(MathAbs(oldTP-finalTP)>_Point && (buy?finalTP>bid+lvl:finalTP<ask-lvl) && GetTickCount64()>=g_failUntilMs)
      {
         if(!trade.PositionModify(t,sl,finalTP) || trade.ResultRetcode()!=TRADE_RETCODE_DONE) OnOrderFail(trade.ResultRetcode());
      }

      // --- break-even ---
      bool beReached = (canSplit ? stage >= 1 : pd >= risk);
      double newSL = sl;
      if(beReached)
      {
         double be = buy ? NormPrice(open + spread + InpBEPlusPips * Pip()) : NormPrice(open - InpBEPlusPips * Pip());
         if(stage == 0) stage = 0;     // keep stage; break-even does not change the exit stage
         if(buy) newSL = MathMax(newSL, be); else newSL = (newSL == 0.0) ? be : MathMin(newSL, be);
      }

      // --- trail the runner: after partial 1, or (small account) once break-even is reached ---
      bool trailOn = (stage >= 1) || (!canSplit && beReached);
      if(trailOn && atr > 0)
      {
         double td = InpTrailATRMult * atr;
         if(buy)  newSL = MathMax(newSL, NormPrice(bid - td));
         else     newSL = (newSL == 0.0) ? NormPrice(ask + td) : MathMin(newSL, NormPrice(ask + td));
      }

      // --- send the stop if it improved and is valid ---
      if(buy)
      {
         if(newSL > bid - lvl) newSL = NormPrice(bid - lvl);
         if(newSL >= sl + minStep || (sl == 0.0 && newSL > 0))
            if(GetTickCount64() >= g_failUntilMs && !trade.PositionModify(t, newSL, PositionGetDouble(POSITION_TP)))
               { Print("Stop move failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription()); OnOrderFail(trade.ResultRetcode()); }
      }
      else
      {
         if(newSL > 0 && newSL < ask + lvl) newSL = NormPrice(ask + lvl);
         if((sl == 0.0 && newSL > 0) || (newSL > 0 && newSL <= sl - minStep))
            if(GetTickCount64() >= g_failUntilMs && !trade.PositionModify(t, newSL, PositionGetDouble(POSITION_TP)))
               { Print("Stop move failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription()); OnOrderFail(trade.ResultRetcode()); }
      }
   }
}

//+------------------------------------------------------------------+
void OnTick()
{
   if(!Tester() && AccountInfoInteger(ACCOUNT_TRADE_MODE)!=ACCOUNT_TRADE_MODE_DEMO) return;
   if(Tester()) { /* in the tester the timer does not run, so refresh the stats we need */
      static datetime lastT = 0;
      if(TimeCurrent() - lastT >= 60) { lastT = TimeCurrent(); RefreshStats(); }
   }
   // new bar on the entry timeframe: look for a fresh signal
   static datetime lastBar = 0;
   datetime tb = iTime(_Symbol, InpEntryTF, 0);
   if(tb != lastBar)
   {
      lastBar = tb;
      g_sigDir = EvaluateSignal();
   }
   if(CountPositions() > 0) ManagePositions();
   if(g_sigDir != 0) TryEnter();
}

//+------------------------------------------------------------------+
// Closed-trade statistics (this bot only). Fills the globals the entry rules use and, when asked, the JSON pieces.
struct Stats
{
   double today, week, all, grossWin, grossLoss;
   int    todayN, todayWins, allN, allWins;
   string rows;
};

void CollectStats(Stats &s, const bool withRows)
{
   s.today = s.week = s.all = s.grossWin = s.grossLoss = 0; s.todayN = s.todayWins = s.allN = s.allWins = 0; s.rows = "";
   MqlDateTime dt; TimeToStruct(TimeCurrent(), dt);
   datetime dayStart = TimeCurrent() - (dt.hour * 3600 + dt.min * 60 + dt.sec);
   int consec = 0; datetime lastLoss = 0; double cum = 0;
   string items[]; int cnt = 0;
   if(!HistorySelect(TimeCurrent() - 30 * 86400, TimeCurrent() + 86400)) return;
   int total = HistoryDealsTotal();
   double tsz = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE), tvl = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   for(int i = 0; i < total; i++)
   {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0) continue;
      if(HistoryDealGetString(d, DEAL_SYMBOL) != _Symbol || HistoryDealGetInteger(d, DEAL_MAGIC) != InpMagic) continue;
      long entry = HistoryDealGetInteger(d, DEAL_ENTRY);
      double net = HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP) + HistoryDealGetDouble(d, DEAL_COMMISSION) + HistoryDealGetDouble(d, DEAL_FEE);
      datetime tm = (datetime)HistoryDealGetInteger(d, DEAL_TIME);
      if(tm >= dayStart) s.today += net;
      if(tm >= dayStart - 6 * 86400) s.week += net;
      s.all += net;
      if(entry != DEAL_ENTRY_OUT && entry != DEAL_ENTRY_INOUT) continue;
      s.allN++;
      if(net > 0) { s.allWins++; s.grossWin += net; } else s.grossLoss += -net;
      if(tm >= dayStart) { s.todayN++; if(net > 0) s.todayWins++; }
      cum += net;
      double onePip = (tsz > 0) ? HistoryDealGetDouble(d, DEAL_VOLUME) * tvl / tsz * Pip() : 0;
      if(net < -onePip) { consec++; lastLoss = tm; } else if(net > 0) consec = 0;
      if(withRows)
      {
         string row = "{\"t\":\"" + TimeToString(tm, TIME_DATE | TIME_SECONDS) + "\",\"side\":\"" + (HistoryDealGetInteger(d, DEAL_TYPE) == DEAL_TYPE_SELL ? "BUY" : "SELL") + "\"," +
                      "\"lots\":" + DoubleToString(HistoryDealGetDouble(d, DEAL_VOLUME), 2) + ",\"price\":" + DoubleToString(HistoryDealGetDouble(d, DEAL_PRICE), 2) + "," +
                      "\"net\":" + DoubleToString(net, 2) + ",\"cum\":" + DoubleToString(cum, 2) + "}";
         ArrayResize(items, cnt + 1); items[cnt++] = row;
      }
   }
   g_todayPnl = s.today; g_consecLoss = consec; g_lastLossTime = lastLoss;
   if(withRows)
      for(int k = MathMax(0, cnt - 40); k < cnt; k++) { if(s.rows != "") s.rows += ","; s.rows += items[k]; }
}

void RefreshStats() { Stats s; CollectStats(s, false); }

string J(const string k, const double v, const int d = 2) { return "\"" + k + "\":" + DoubleToString(v, d); }
string JS(const string k, const string v) { return "\"" + k + "\":\"" + v + "\""; }
string JB(const string k, const bool v) { return "\"" + k + "\":" + (v ? "true" : "false"); }

void WriteStatus()
{
   Stats st; CollectStats(st, true);
   double bal = AccountInfoDouble(ACCOUNT_BALANCE), eq = AccountInfoDouble(ACCOUNT_EQUITY);

   string pos = ""; double floating = 0; int openN = 0;
   for(int i = 0; i < PositionsTotal(); i++)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol || PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      double pr = PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP);
      floating += pr; openN++;
      if(pos != "") pos += ",";
      pos += "{" + JS("side", PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? "BUY" : "SELL") + "," +
             J("lots", PositionGetDouble(POSITION_VOLUME), 2) + "," + J("open", PositionGetDouble(POSITION_PRICE_OPEN), 2) + "," +
             J("sl", PositionGetDouble(POSITION_SL), 2) + "," + J("profit", pr, 2) + "," + J("stage", GVget("s", t, 0), 0) + "}";
   }

   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID), ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double ddPct = (bal > 0) ? (bal - eq) / bal * 100.0 : 0;
   int trend = TrendDir();
   double atr = Atr();
   bool goalStop = (InpStopAtTarget && InpDailyTarget > 0 && st.today >= InpDailyTarget);

   string state;
   if(g_paused) state = "PAUSED";
   else if(DailyLossHit()) state = "DAILY LOSS LIMIT";
   else if(goalStop && openN == 0) state = "GOAL REACHED";
   else if(InCooldown() && openN == 0) state = "COOLING DOWN";
   else if(openN > 0) state = "IN TRADE";
   else if(!InSession()) state = "OUT OF HOURS";
   else if((ask - bid) > InpMaxSpreadPips * Pip()) state = "SPREAD TOO WIDE";
   else state = "SCANNING";

   double slDist = ClampedSL();
   string js = "{" +
      JS("updated", TimeToString(TimeLocal(), TIME_DATE | TIME_SECONDS)) + "," +
      J("heartbeat", (double)(long)TimeGMT(), 0) + "," +
      JS("bot", "Hazway Gold Demo v1.10") + "," +
      JS("state", state) + "," + JB("paused", g_paused) + "," +
      JS("symbol", _Symbol) + "," + JS("account", (string)AccountInfoInteger(ACCOUNT_LOGIN)) + "," +
      JS("server", AccountInfoString(ACCOUNT_SERVER)) + "," + JS("currency", AccountInfoString(ACCOUNT_CURRENCY)) + "," +
      JB("demo", AccountInfoInteger(ACCOUNT_TRADE_MODE) == ACCOUNT_TRADE_MODE_DEMO) + "," +
      JB("algo", (bool)TerminalInfoInteger(TERMINAL_TRADE_ALLOWED)) + "," +
      JB("connected", (bool)TerminalInfoInteger(TERMINAL_CONNECTED)) + "," +
      J("balance", bal) + "," + J("equity", eq) + "," + J("floating", floating) + "," + J("margin_free", AccountInfoDouble(ACCOUNT_MARGIN_FREE)) + "," +
      J("drawdown_pct", ddPct) + "," + J("bid", bid) + "," + J("ask", ask) + "," + J("spread_pips", (ask - bid) / Pip(), 1) + "," +
      J("lots_next", LotsFor(slDist), 2) + "," + J("day_start_balance", g_dayStartBal) + "," + J("max_daily_loss_pct", InpMaxDailyLossPct, 1) + "," +
      J("daily_target", InpDailyTarget) + "," +
      J("pnl_today", st.today) + "," + J("pnl_week", st.week) + "," + J("pnl_30d", st.all) + "," +
      J("trades_today", st.todayN, 0) + "," + J("wins_today", st.todayWins, 0) + "," + J("trades_30d", st.allN, 0) + "," + J("wins_30d", st.allWins, 0) + "," +
      J("profit_factor", st.grossLoss > 0 ? st.grossWin / st.grossLoss : 0, 2) + "," +
      J("open_positions", openN, 0) + "," + J("pending_orders", 0, 0) + "," +
      JS("trend", trend > 0 ? "UP" : (trend < 0 ? "DOWN" : "FLAT")) + "," + J("atr_pips", atr / Pip(), 1) + "," +
      J("sl_pips", slDist / Pip(), 1) + "," + JB("in_session", InSession()) + "," +
      JS("why", g_why) + "," + JS("last_signal", g_lastSignal) + "," + JS("last_cmd", g_lastCmd) + "," +
      "\"positions\":[" + pos + "],\"trades\":[" + st.rows + "]}";

   int h = FileOpen(STATUS_FILE, FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON | FILE_SHARE_READ | FILE_SHARE_WRITE);
   if(h == INVALID_HANDLE) return;
   FileWriteString(h, js);
   FileClose(h);
}

void OnTimer()
{
   if(!Tester() && AccountInfoInteger(ACCOUNT_TRADE_MODE)!=ACCOUNT_TRADE_MODE_DEMO) return;
   ProcessCommand();
   WriteStatus();
}
//+------------------------------------------------------------------+
