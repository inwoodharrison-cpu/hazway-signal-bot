//+------------------------------------------------------------------+
//| XAU_SAR_EA.mq5  -  XAUUSD stop-and-reverse scalper                |
//|                                                                   |
//| FLAT: a buy stop and a sell stop follow the live price.           |
//| One fills -> the opposite order is removed until the trade is     |
//|   in profit (stop at break-even or better).                       |
//| IN PROFIT: the stop trails the price on every tick, and an        |
//|   opposite stop order is kept just beyond that trailing stop.     |
//|   When price reverses, the trade is closed in profit by its stop  |
//|   and the opposite order opens the reverse trade straight away.   |
//|                                                                   |
//| Orders are only moved or removed when they are outside the        |
//| broker's freeze level, so you do not get [frozen] errors.         |
//| No martingale, no grid. One trade at a time.                      |
//| NOT BACKTESTED: demo account first.                               |
//+------------------------------------------------------------------+
#property strict
#property version   "1.20"
#property description "XAUUSD stop-and-reverse scalper with break-even trail"

#include <Trade/Trade.mqh>

enum ENUM_LOT_MODE
{
   LOT_FIXED       = 0,   // Fixed lots
   LOT_PER_BALANCE = 1,   // Lots grow with balance (lots per $1000)
   LOT_RISK_PCT    = 2    // Risk % of balance at the stop loss
};

input group "Entry orders (follow the live price)"
input double InpEntryDistPips            = 2.0;         // Distance of the buy/sell stops from price (raised to the broker minimum if needed)
input double InpRepegPips                = 1.0;         // Move an entry order when it is this far from where it should be
input double InpMaxSpreadPips            = 4.0;        // Do not place new entry orders if spread is wider than this

input group "Lot sizing (scales with balance, never adds to losers)"
input ENUM_LOT_MODE InpLotMode           = LOT_PER_BALANCE; // Sizing mode
input double InpLots                     = 0.01;        // Fixed lots (mode: Fixed)
input double InpLotsPer1000              = 0.01;        // Lots per $1000 of balance (mode: per balance)
input double InpRiskPercent              = 0.5;         // % of balance risked at the stop (mode: risk %)
input double InpMaxLots                  = 5.0;         // Hard cap on lot size

input group "Exit and reversal"
input double InpSLPips                   = 15.0;        // Initial stop loss (smaller = each losing trade costs less)
input double InpBEPips                   = 3.0;         // Profit at which the stop goes to break-even (kept above the spread)
input double InpBEPlusPips               = 0.5;         // Pips locked in at break-even
input double InpTrailPips                = 2.0;         // Distance the stop follows behind price (tight, follows every tick)
input bool   InpUseATRTrail              = false;       // Also keep the trail at least this many ATRs behind price (wider, slower to follow)
input int    InpATRPeriod                = 14;          // ATR period (M1)
input double InpATRTrailMult             = 0.5;         // ATR multiple for the trail distance
input bool   InpReverse                  = true;        // Open the opposite trade when a profitable trade is stopped out
input double InpReverseOffsetPips        = 0.5;         // Reversal order sits this far beyond the trailing stop
input double InpMinStepPips              = 0.1;         // Smallest stop/order move worth sending to the broker

input group "Account protection"
input double InpMaxDailyLossPct          = 3.0;         // Stop placing new entries for the day after this % loss (0 = off)

input int    InpMaxConsecLosses          = 3;           // Pause new entries after this many losing trades in a row (0 = off)
input int    InpCooldownMinutes          = 20;          // ...for this many minutes
input double InpMaxMarginUsePct          = 50.0;        // Skip a new order if its margin would use more than this % of free margin (0 = off)

input group "Daily goal (the bot never takes extra risk to reach it)"
input double InpDailyTarget              = 100.0;       // Daily profit goal in account currency (shown on the dashboard, 0 = off)
input bool   InpStopAtTarget             = false;       // true = stop opening new trades for the day once the goal is reached; false = keep going

input group "Real money lock"
input bool   InpAllowRealAccount = false;   // false = demo accounts and the tester only

input group "General"
input double InpPipSize                  = 0.10;        // Gold pip in price units (0.10 = $0.10)
input long   InpMagic                    = 20261221;    // Magic number
input int    InpSlippagePoints           = 30;          // Max slippage

#define STATUS_FILE "XAU_SAR_status.json"
#define CMD_FILE    "XAU_SAR_cmd.txt"
#define PAUSE_GV    "XAU_SAR_PAUSED"

CTrade   trade;
bool     g_paused      = false;
double   g_todayPnl    = 0.0;
double   g_extraDist   = 0.0;   // learned: extra distance (price units) this broker needs beyond its reported stops level
ulong    g_failUntilMs = 0;     // back off after a rejected order instead of retrying every tick
int      g_consecLoss  = 0;
datetime g_lastLossTime = 0;
datetime g_lastMarginMsg = 0;
string   g_lastCmd     = "";
datetime g_lastCmdTime = 0;
int      g_atrHandle   = INVALID_HANDLE;
int      g_dayOfYear   = -1;
double   g_dayStartBal = 0.0;
ulong    g_lastModMs   = 0;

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
         lots = (bal * InpRiskPercent / 100.0) / (slDist / tickSize * tickValue);
   }
   return NormLots(MathMin(lots, InpMaxLots));
}

double StopsLevelPrice() { return (double)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * _Point + g_extraDist; }

// A rejected order: wait a moment, and if the broker says the price/stops are invalid, widen the distance a little.
void OnOrderFail(const uint rc)
{
   bool priceErr = (rc == TRADE_RETCODE_INVALID_PRICE || rc == TRADE_RETCODE_INVALID_STOPS);
   g_failUntilMs = GetTickCount64() + (priceErr ? 400 : 1500);
   if(priceErr && g_extraDist < 3.0)
   {
      g_extraDist += 0.05;
      Print("Broker rejected the price. Widening the safety distance to +", DoubleToString(g_extraDist, 2), " (", DoubleToString(g_extraDist / Pip(), 1), " pips).");
   }
}
double FreezeLevelPrice() { return (double)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_FREEZE_LEVEL) * _Point; }

double AtrValue()
{
   double buf[1];
   if(g_atrHandle == INVALID_HANDLE) return 0.0;
   if(CopyBuffer(g_atrHandle, 0, 0, 1, buf) != 1) return 0.0;
   return buf[0];
}

//+------------------------------------------------------------------+
int OnInit()
{
   if(!InpAllowRealAccount && !MQLInfoInteger(MQL_TESTER) && AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO)
   { Print("Real account: this robot is locked to demo. It has not been shown to make money."); return INIT_FAILED; }
   string s = _Symbol;
   StringToUpper(s);
   if(StringFind(s, "XAUUSD") != 0)
   {
      Print("XAU_SAR_EA works on XAUUSD only. Attached to: ", _Symbol);
      return INIT_FAILED;
   }
   trade.SetExpertMagicNumber(InpMagic);
   trade.SetDeviationInPoints(InpSlippagePoints);
   trade.SetTypeFillingBySymbol(_Symbol);
   g_atrHandle = iATR(_Symbol, PERIOD_M1, InpATRPeriod);
   if(g_atrHandle == INVALID_HANDLE) { Print("Could not create ATR indicator"); return INIT_FAILED; }
   if(GlobalVariableCheck(PAUSE_GV)) g_paused = (GlobalVariableGet(PAUSE_GV) > 0.5);
   EventSetTimer(1);
   Print("XAU_SAR_EA started on ", _Symbol, ". Stops level ", SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL),
         " points, freeze level ", SymbolInfoInteger(_Symbol, SYMBOL_TRADE_FREEZE_LEVEL), " points. Paused: ", g_paused);
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   if(g_atrHandle != INVALID_HANDLE) IndicatorRelease(g_atrHandle);
}

//+------------------------------------------------------------------+
// Dashboard link: status goes out to a file, commands (pause/resume/kill) come in from a file.
void SetPaused(const bool p)
{
   g_paused = p;
   GlobalVariableSet(PAUSE_GV, p ? 1.0 : 0.0);
}

void DeleteAllPendings()
{
   for(int i = OrdersTotal() - 1; i >= 0; i--)
   {
      ulong t = OrderGetTicket(i);
      if(t == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol) continue;
      if(OrderGetInteger(ORDER_MAGIC) != InpMagic) continue;
      if(!trade.OrderDelete(t)) Print("Kill: could not delete order ", t, ": ", trade.ResultRetcodeDescription());
   }
}

void CloseAllPositions()
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      if(!trade.PositionClose(t)) Print("Kill: could not close ", t, ": ", trade.ResultRetcodeDescription());
   }
}

void KillAll()
{
   SetPaused(true);                 // pause first so nothing re-opens
   DeleteAllPendings();
   CloseAllPositions();
   DeleteAllPendings();
   Print("KILL SWITCH: all trades closed, all orders removed, bot paused.");
}

void ProcessCommand()
{
   if(!FileIsExist(CMD_FILE, FILE_COMMON)) return;
   int h = FileOpen(CMD_FILE, FILE_READ | FILE_TXT | FILE_ANSI | FILE_COMMON | FILE_SHARE_READ | FILE_SHARE_WRITE);
   if(h == INVALID_HANDLE) return;
   string cmd = FileReadString(h);
   FileClose(h);
   FileDelete(CMD_FILE, FILE_COMMON);
   StringTrimLeft(cmd); StringTrimRight(cmd);
   StringToLower(cmd);
   if(cmd == "") return;
   g_lastCmd = cmd;
   g_lastCmdTime = TimeCurrent();
   if(cmd == "kill")        KillAll();
   else if(cmd == "pause")  { SetPaused(true);  Print("Dashboard: paused (no new entries)."); }
   else if(cmd == "resume") { SetPaused(false); Print("Dashboard: resumed."); }
}

string J(const string k, const double v, const int d = 2) { return "\"" + k + "\":" + DoubleToString(v, d); }
string JS(const string k, const string v) { return "\"" + k + "\":\"" + v + "\""; }

void WriteStatus()
{
   double bal = AccountInfoDouble(ACCOUNT_BALANCE);
   double eq  = AccountInfoDouble(ACCOUNT_EQUITY);
   MqlDateTime dt; TimeToStruct(TimeCurrent(), dt);
   datetime dayStart = TimeCurrent() - (dt.hour * 3600 + dt.min * 60 + dt.sec);

   // closed trades from history (this bot only)
   double todayPnl = 0, weekPnl = 0, allPnl = 0, grossWin = 0, grossLoss = 0;
   int consec = 0; datetime lastLoss = 0;
   int todayN = 0, todayWins = 0, allN = 0, allWins = 0;
   string recent = "";
   datetime from = TimeCurrent() - 30 * 86400;
   if(HistorySelect(from, TimeCurrent() + 86400))
   {
      int total = HistoryDealsTotal();
      double cum = 0;
      string curve = "";
      for(int i = 0; i < total; i++)
      {
         ulong d = HistoryDealGetTicket(i);
         if(d == 0) continue;
         if(HistoryDealGetString(d, DEAL_SYMBOL) != _Symbol) continue;
         if(HistoryDealGetInteger(d, DEAL_MAGIC) != InpMagic) continue;
         long entry = HistoryDealGetInteger(d, DEAL_ENTRY);
         double net = HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP) +
                      HistoryDealGetDouble(d, DEAL_COMMISSION) + HistoryDealGetDouble(d, DEAL_FEE);
         datetime tm = (datetime)HistoryDealGetInteger(d, DEAL_TIME);
         if(tm >= dayStart) todayPnl += net;
         if(tm >= dayStart - 6 * 86400) weekPnl += net;
         allPnl += net;
         if(entry != DEAL_ENTRY_OUT && entry != DEAL_ENTRY_INOUT) continue;
         allN++;
         if(net > 0) { allWins++; grossWin += net; } else grossLoss += -net;
         // a "real" loss is worse than 1 pip, so break-even scratches do not count towards the loss streak
         double tsz = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
         double onePip = (tsz > 0) ? HistoryDealGetDouble(d, DEAL_VOLUME) * SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE) / tsz * Pip() : 0;
         if(net < -onePip) { consec++; lastLoss = tm; }
         else if(net > 0) consec = 0;
         if(tm >= dayStart) { todayN++; if(net > 0) todayWins++; }
         cum += net;
         string row = "{" + JS("t", TimeToString(tm, TIME_DATE | TIME_SECONDS)) + "," +
                      JS("side", HistoryDealGetInteger(d, DEAL_TYPE) == DEAL_TYPE_SELL ? "BUY" : "SELL") + "," +   // closing deal is opposite side
                      J("lots", HistoryDealGetDouble(d, DEAL_VOLUME), 2) + "," +
                      J("price", HistoryDealGetDouble(d, DEAL_PRICE), 2) + "," +
                      J("net", net, 2) + "," + J("cum", cum, 2) + "}";
         if(curve != "") curve += ",";
         curve += row;
      }
      recent = curve;
   }
   // trim to the last 40 closed trades
   {
      string items[];
      int n = 0;
      int depth = 0, start = -1;
      for(int i = 0; i < StringLen(recent); i++)
      {
         ushort c = StringGetCharacter(recent, i);
         if(c == '{') { if(depth == 0) start = i; depth++; }
         else if(c == '}') { depth--; if(depth == 0 && start >= 0) { ArrayResize(items, n + 1); items[n++] = StringSubstr(recent, start, i - start + 1); } }
      }
      string out = "";
      for(int k = MathMax(0, n - 40); k < n; k++) { if(out != "") out += ","; out += items[k]; }
      recent = out;
   }

   g_todayPnl = todayPnl;
   g_consecLoss = consec; g_lastLossTime = lastLoss;

   // open positions
   string pos = "";
   double floating = 0;
   int openN = 0;
   for(int i = 0; i < PositionsTotal(); i++)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      double pr = PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP);
      floating += pr;
      openN++;
      if(pos != "") pos += ",";
      pos += "{" + JS("side", PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? "BUY" : "SELL") + "," +
             J("lots", PositionGetDouble(POSITION_VOLUME), 2) + "," + J("open", PositionGetDouble(POSITION_PRICE_OPEN), 2) + "," +
             J("sl", PositionGetDouble(POSITION_SL), 2) + "," + J("profit", pr, 2) + "}";
   }
   int pend = 0;
   for(int i = 0; i < OrdersTotal(); i++)
   {
      ulong t = OrderGetTicket(i);
      if(t == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol || OrderGetInteger(ORDER_MAGIC) != InpMagic) continue;
      pend++;
   }

   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID), ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double ddPct = (bal > 0) ? (bal - eq) / bal * 100.0 : 0;
   bool goalStop = (InpStopAtTarget && InpDailyTarget > 0 && todayPnl >= InpDailyTarget);
   string state = g_paused ? "PAUSED" : (DailyLossHit() ? "DAILY LOSS LIMIT" : (goalStop && openN == 0 ? "GOAL REACHED" : (InCooldown() && openN == 0 ? "COOLING DOWN" : (openN > 0 ? "IN TRADE" : ((ask - bid) > InpMaxSpreadPips * Pip() ? "SPREAD TOO WIDE" : "WAITING")))));

   string js = "{" +
      JS("updated", TimeToString(TimeLocal(), TIME_DATE | TIME_SECONDS)) + "," +
      J("heartbeat", (double)(long)TimeGMT(), 0) + "," +
      JS("state", state) + "," + "\"paused\":" + (g_paused ? "true" : "false") + "," +
      JS("symbol", _Symbol) + "," + JS("account", (string)AccountInfoInteger(ACCOUNT_LOGIN)) + "," +
      JS("server", AccountInfoString(ACCOUNT_SERVER)) + "," + JS("currency", AccountInfoString(ACCOUNT_CURRENCY)) + "," +
      "\"demo\":" + (AccountInfoInteger(ACCOUNT_TRADE_MODE) == ACCOUNT_TRADE_MODE_DEMO ? "true" : "false") + "," +
      "\"algo\":" + (TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) ? "true" : "false") + "," +
      "\"connected\":" + (TerminalInfoInteger(TERMINAL_CONNECTED) ? "true" : "false") + "," +
      J("balance", bal) + "," + J("equity", eq) + "," + J("floating", floating) + "," + J("margin_free", AccountInfoDouble(ACCOUNT_MARGIN_FREE)) + "," +
      J("drawdown_pct", ddPct) + "," + J("bid", bid) + "," + J("ask", ask) + "," + J("spread_pips", (ask - bid) / Pip(), 1) + "," +
      J("lots_next", CalcLots(), 2) + "," + J("day_start_balance", g_dayStartBal) + "," + J("max_daily_loss_pct", InpMaxDailyLossPct, 1) + "," +
      J("daily_target", InpDailyTarget) + "," +
      J("pnl_today", todayPnl) + "," + J("pnl_week", weekPnl) + "," + J("pnl_30d", allPnl) + "," +
      J("trades_today", todayN, 0) + "," + J("wins_today", todayWins, 0) + "," + J("trades_30d", allN, 0) + "," + J("wins_30d", allWins, 0) + "," +
      J("profit_factor", grossLoss > 0 ? grossWin / grossLoss : 0, 2) + "," +
      J("open_positions", openN, 0) + "," + J("pending_orders", pend, 0) + "," +
      JS("last_cmd", g_lastCmd) + "," +
      "\"positions\":[" + pos + "],\"trades\":[" + recent + "]}";

   int h = FileOpen(STATUS_FILE, FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON | FILE_SHARE_READ | FILE_SHARE_WRITE);
   if(h == INVALID_HANDLE) return;
   FileWriteString(h, js);
   FileClose(h);
}

void OnTimer()
{
   ProcessCommand();
   WriteStatus();
}

//+------------------------------------------------------------------+
// Counts this bot's open trades; ticket receives the last one found.
int CountPositions(ulong &ticket)
{
   int n = 0;
   ticket = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      n++;
      ticket = t;
   }
   return n;
}

bool GetPending(const ENUM_ORDER_TYPE type, ulong &ticket, double &price)
{
   for(int i = OrdersTotal() - 1; i >= 0; i--)
   {
      ulong t = OrderGetTicket(i);
      if(t == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol) continue;
      if(OrderGetInteger(ORDER_MAGIC) != InpMagic) continue;
      if((ENUM_ORDER_TYPE)OrderGetInteger(ORDER_TYPE) != type) continue;
      ticket = t;
      price  = OrderGetDouble(ORDER_PRICE_OPEN);
      return true;
   }
   return false;
}

// An order may only be modified or removed when it is outside the freeze level.
bool OutsideFreeze(const ENUM_ORDER_TYPE type, const double orderPrice)
{
   double mkt = (type == ORDER_TYPE_BUY_STOP) ? SymbolInfoDouble(_Symbol, SYMBOL_ASK)
                                              : SymbolInfoDouble(_Symbol, SYMBOL_BID);
   return (MathAbs(orderPrice - mkt) > FreezeLevelPrice() + _Point);
}

bool ThrottleOk()
{
   ulong now = GetTickCount64();
   if(now - g_lastModMs < 300) return false;
   g_lastModMs = now;
   return true;
}

void DeletePending(const ENUM_ORDER_TYPE type)
{
   for(int k = 0; k < 3; k++)
   {
      ulong t; double p;
      if(!GetPending(type, t, p)) return;
      if(!OutsideFreeze(type, p)) return;      // try again on a later tick
      if(!trade.OrderDelete(t)) return;
   }
}

double SlFor(const ENUM_ORDER_TYPE type, const double price)
{
   return NormPrice(type == ORDER_TYPE_BUY_STOP ? price - InpSLPips * Pip() : price + InpSLPips * Pip());
}

// Place the order if missing, otherwise move it when it is far enough from where it should be.
void EnsurePending(const ENUM_ORDER_TYPE type, const double desiredRaw, const double thresholdPips, const bool allowPlace)
{
   double desired = NormPrice(desiredRaw);
   ulong t; double p;
   // a stop order must sit on the correct side of the live price, or the broker rejects it
   double askNow = SymbolInfoDouble(_Symbol, SYMBOL_ASK), bidNow = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   bool sideOk = (type == ORDER_TYPE_BUY_STOP) ? (desired > askNow + StopsLevelPrice() + _Point)
                                               : (desired < bidNow - StopsLevelPrice() - _Point);
   if(!GetPending(type, t, p))
   {
      if(!allowPlace || !sideOk) return;
      if(GetTickCount64() < g_failUntilMs) return;
      double lots = CalcLots();
      if(!MarginOk(type, lots, desired)) return;
      bool ok = (type == ORDER_TYPE_BUY_STOP)
                ? trade.BuyStop(lots, desired, _Symbol, SlFor(type, desired), 0, ORDER_TIME_GTC, 0, "SAR")
                : trade.SellStop(lots, desired, _Symbol, SlFor(type, desired), 0, ORDER_TIME_GTC, 0, "SAR");
      if(!ok) { Print("Place failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription()); OnOrderFail(trade.ResultRetcode()); }
      return;
   }
   double thr = MathMax(thresholdPips * Pip(), _Point);
   if(MathAbs(desired - p) < thr) return;
   if(!sideOk) return;
   if(!OutsideFreeze(type, p)) return;
   if(!ThrottleOk()) return;
   if(GetTickCount64() < g_failUntilMs) return;
   if(!trade.OrderModify(t, desired, SlFor(type, desired), 0, ORDER_TIME_GTC, 0))
   {
      Print("Move failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription());
      OnOrderFail(trade.ResultRetcode());
   }
}

//+------------------------------------------------------------------+
// After a run of losing trades, sit out for a while instead of trading into a bad patch.
bool InCooldown()
{
   if(InpMaxConsecLosses <= 0 || g_consecLoss < InpMaxConsecLosses) return false;
   return (TimeCurrent() - g_lastLossTime < InpCooldownMinutes * 60);
}

// Would this order need too much of the free margin? Protects small accounts.
bool MarginOk(const ENUM_ORDER_TYPE type, const double lots, const double price)
{
   if(InpMaxMarginUsePct <= 0) return true;
   double need = 0;
   ENUM_ORDER_TYPE t = (type == ORDER_TYPE_BUY_STOP) ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   if(!OrderCalcMargin(t, _Symbol, lots, price, need)) return true;
   double freeM = AccountInfoDouble(ACCOUNT_MARGIN_FREE);
   if(need <= freeM * InpMaxMarginUsePct / 100.0) return true;
   if(TimeCurrent() - g_lastMarginMsg > 300)
   {
      g_lastMarginMsg = TimeCurrent();
      Print("Not enough free margin for ", DoubleToString(lots, 2), " lots (needs ", DoubleToString(need, 2),
            ", free ", DoubleToString(freeM, 2), "). Skipping new orders.");
   }
   return false;
}

//+------------------------------------------------------------------+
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

//+------------------------------------------------------------------+
// Break-even once in profit, then follow price. Runs on every tick; the stop only moves in the trade's favour.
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
      double atr = AtrValue();
      if(atr > 0) trailDist = MathMax(trailDist, InpATRTrailMult * atr);
   }

   if(type == POSITION_TYPE_BUY)
   {
      if(bid - open < beDist) return;
      double newSL = NormPrice(MathMax(open + InpBEPlusPips * Pip(), bid - trailDist));
      if(newSL > bid - lvl) newSL = NormPrice(bid - lvl);
      if(curSL == 0.0 || newSL >= curSL + minStep)
         if(!trade.PositionModify(ticket, newSL, tp))
            Print("Trail modify failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription());
   }
   else if(type == POSITION_TYPE_SELL)
   {
      if(open - ask < beDist) return;
      double newSL = NormPrice(MathMin(open - InpBEPlusPips * Pip(), ask + trailDist));
      if(newSL < ask + lvl) newSL = NormPrice(ask + lvl);
      if(curSL == 0.0 || newSL <= curSL - minStep)
         if(!trade.PositionModify(ticket, newSL, tp))
            Print("Trail modify failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription());
   }
}

//+------------------------------------------------------------------+
// With one trade open: keep the reversal order just beyond the trailing stop once the trade is in profit.
void ManageReversal(const ulong ticket)
{
   if(!PositionSelectByTicket(ticket)) return;
   long   type = PositionGetInteger(POSITION_TYPE);
   double open = PositionGetDouble(POSITION_PRICE_OPEN);
   double sl   = PositionGetDouble(POSITION_SL);
   bool   buy  = (type == POSITION_TYPE_BUY);

   ENUM_ORDER_TYPE sameType = buy ? ORDER_TYPE_BUY_STOP  : ORDER_TYPE_SELL_STOP;
   ENUM_ORDER_TYPE revType  = buy ? ORDER_TYPE_SELL_STOP : ORDER_TYPE_BUY_STOP;

   DeletePending(sameType);                       // never stack a second trade in the same direction
   if(g_paused) { DeletePending(revType); return; }

   bool locked = buy ? (sl >= open) : (sl > 0.0 && sl <= open);   // stop at break-even or better
   if(!InpReverse || !locked)
   {
      DeletePending(revType);                     // no reversal until the trade is in profit
      return;
   }

   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double lvl = StopsLevelPrice() + 2 * _Point;
   double desired;
   if(buy)
   {
      desired = sl - InpReverseOffsetPips * Pip();
      desired = MathMin(desired, bid - lvl);
   }
   else
   {
      desired = sl + InpReverseOffsetPips * Pip();
      desired = MathMax(desired, ask + lvl);
   }
   EnsurePending(revType, desired, InpMinStepPips, true);
}

//+------------------------------------------------------------------+
// Flat: buy and sell stops follow the live price.
void ManageFlat()
{
   if(DailyLossHit()) { DeletePending(ORDER_TYPE_BUY_STOP); DeletePending(ORDER_TYPE_SELL_STOP); return; }
   if(InpStopAtTarget && InpDailyTarget > 0 && g_todayPnl >= InpDailyTarget)
   { DeletePending(ORDER_TYPE_BUY_STOP); DeletePending(ORDER_TYPE_SELL_STOP); return; }
   if(InCooldown())
   { DeletePending(ORDER_TYPE_BUY_STOP); DeletePending(ORDER_TYPE_SELL_STOP); return; }

   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   if(ask <= 0 || bid <= 0) return;
   bool spreadOk = ((ask - bid) <= InpMaxSpreadPips * Pip());

   double dist = MathMax(InpEntryDistPips * Pip(), StopsLevelPrice() + 2 * _Point);
   EnsurePending(ORDER_TYPE_BUY_STOP,  ask + dist, InpRepegPips, spreadOk);
   EnsurePending(ORDER_TYPE_SELL_STOP, bid - dist, InpRepegPips, spreadOk);
}

//+------------------------------------------------------------------+
void OnTick()
{
   ulong ticket;
   int n = CountPositions(ticket);
   if(n == 0)
   {
      if(g_paused) { DeletePending(ORDER_TYPE_BUY_STOP); DeletePending(ORDER_TYPE_SELL_STOP); return; }
      ManageFlat();
      return;
   }
   // one or more trades open: trail all of them, manage the reversal order for the single-trade case
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      ManageTrail(t);
   }
   if(n == 1) ManageReversal(ticket);
}
//+------------------------------------------------------------------+
