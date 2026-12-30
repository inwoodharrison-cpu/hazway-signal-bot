//+------------------------------------------------------------------+
//| Hazway_Bridge_EA.mq5  -  joins MT5 to the Hazway scanner          |
//|                                                                   |
//| Put it on ONE chart of its own (any symbol). It does not trade    |
//| by itself. Every few seconds it:                                  |
//|  - reports the account, open trades and broker spreads            |
//|  - passes on the status of Hazway_Gold_EA and XAU_SAR_EA, and     |
//|    delivers pause / resume / kill from the scanner page           |
//|  - collects trades the server has cleared, checks them again,     |
//|    sizes them from the stop, places them with stop and target,   |
//|    and closes them at their time limit                            |
//|                                                                   |
//| SAFETY: demo account actions only unless InpAllowRealAccount     |
//| is on. Other accounts remain reporting-only by default.          |
//| Fixed risk per trade, daily stop over ALL bots, weekly stop,      |
//| open-trade limit. An order id is never placed twice. No martingale|
//| no grid. Needs a hedging account (netting accounts are refused).  |
//| Non-crypto trades flatten before the Friday weekend gap.          |
//|                                                                   |
//| SETUP: Tools > Options > Expert Advisors > allow WebRequest for   |
//| the server address below, paste your key into InpKey.             |
//+------------------------------------------------------------------+
#property strict
#property version   "1.28"
#property description "Connects MT5 to the Hazway scanner. Demo only by default."

#include <Trade/Trade.mqh>

input group "Connection"
input string InpServer            = "https://hazway-signal-bot-production.up.railway.app"; // Server (must be allowed in Tools > Options)
input string InpKey               = "";       // Connector key (same text as HAZWAY_MT5_TOKEN on the server)
input int    InpPollSeconds       = 3;        // Seconds between check-ins

input group "Safety (these limits apply here whatever the server says)"
input bool   InpAllowRealAccount  = false;    // false = demo accounts only
input double InpMaxRiskPct        = 1.0;      // Most a scanner trade may risk, % of balance
input double InpDailyStopPct      = 2.0;      // No new scanner trades once the whole account is down this % today
input double InpWeeklyStopPct     = 5.0;      // No new scanner trades once the whole account is down this % this week (until Monday)
input bool   InpPauseBotsAtStop   = true;     // At that point also pause Hazway Gold and Stop & Reverse
input int    InpMaxOpen           = 4;        // Most scanner trades open at once (your other bots do not count)
input double InpMaxSpreadOfStop   = 0.15;     // Skip if the spread is more than this share of the stop distance
input double InpMaxPriceGap       = 0.5;      // Skip if the broker price is more than this share of the stop away from the plan
input double InpMaxMarginUsePct   = 50.0;     // Skip if margin would use more than this % of free margin

input group "Weekend gap (FX, gold, indices: crypto stays open)"
input bool   InpFridayFlatten     = true;     // Close non-crypto scanner trades before the weekend
input int    InpFridayFlattenHour = 20;       // UK hour to flatten (broker-offset safe: uses GMT + London DST)
input int    InpFridayFlattenMin  = 30;       // UK minute to flatten
input int    InpFridayNoEntryHour = 12;       // UK hour after which new non-crypto entries are refused on Friday

input group "Breakeven and trailing (single-target trades)"
input double InpBreakevenR        = 1.0;      // Move SL to entry + buffer once price is this many R in profit (0 = off)
input int    InpBreakevenBufferPts= 2;        // Extra points beyond entry so spread does not stop the trade at once
input double InpTrailAfterR       = 0.0;      // Start an R-based trail once profit reaches this many R (0 = off)
input double InpTrailStepR        = 0.5;      // Trail distance in R behind the best price
input double InpTrailMinChangeR   = 0.10;     // Ignore SL updates smaller than this many R, so PositionModify is not spammed

#define BRIDGE_MAGIC 20270202
#define TAG "HZS"

CTrade  trade;
string   g_sym[], g_alias[], g_broker[];   // our name, other names to try, this broker's name ("" = not found)
bool     g_quote[];                        // true = report its price, false = only used to name positions
datetime g_tried[];
string   g_all[], g_allUp[];               // the broker's symbol list, cached
string   g_acks[];                         // finished command ids waiting to be delivered
ulong    g_lastSync = 0, g_startMs = 0;
string  g_results[];                  // order results waiting to be delivered
string  g_note = "starting";
bool    g_busy = false;
int     g_dealAt = 0, g_dealNext = 0; // how far through the account's trade history the server has been told
datetime g_dealFrom = 0;
ulong   g_dealReset = 0;
string  g_dealLogin = "";

//+------------------------------------------------------------------+
string Upper(string s) { StringToUpper(s); return s; }
string Esc(string s) { StringReplace(s, "\\", "/"); StringReplace(s, "\"", "'"); StringReplace(s, "\n", " "); StringReplace(s, "\r", " "); return s; }
string JS(const string k, const string v) { return "\"" + k + "\":\"" + Esc(v) + "\""; }
string JN(const string k, const double v, const int d = 2) { return "\"" + k + "\":" + (MathIsValidNumber(v) ? DoubleToString(v, d) : "0"); }
string JB(const string k, const bool v) { return "\"" + k + "\":" + (v ? "true" : "false"); }
double Eq() { return AccountInfoDouble(ACCOUNT_EQUITY) - AccountInfoDouble(ACCOUNT_CREDIT); }     // bonus credit is not the trader's money
bool   Hedging() { return AccountInfoInteger(ACCOUNT_MARGIN_MODE) == ACCOUNT_MARGIN_MODE_RETAIL_HEDGING; }
bool   Online() { return (bool)TerminalInfoInteger(TERMINAL_CONNECTED); }
string LoginHash()                         // identifies the account without revealing the login
{
   uchar b[]; int n = StringToCharArray((string)AccountInfoInteger(ACCOUNT_LOGIN) + "|" + AccountInfoString(ACCOUNT_SERVER), b, 0, WHOLE_ARRAY, CP_UTF8);
   uint h1 = 2166136261, h2 = 33554467;
   for(int i = 0; i < n - 1; i++) { h1 = (h1 ^ b[i]) * 16777619; h2 = (h2 ^ b[i]) * 16777619 + 97; }
   return StringFormat("%08x%08x", h1, h2);
}
bool   IsDemo() { return AccountInfoInteger(ACCOUNT_TRADE_MODE) == ACCOUNT_TRADE_MODE_DEMO; }
// Recheck the current account for every mutation, including existing positions and other EA commands.
bool   AccountActionsAllowed() { return IsDemo() || InpAllowRealAccount; }
bool   AllowedClose(const ulong ticket) { return AccountActionsAllowed() && trade.PositionClose(ticket); }
bool   AllowedModify(const ulong ticket, const double sl, const double tp) { return AccountActionsAllowed() && trade.PositionModify(ticket, sl, tp); }
bool   AlgoOn() { return (bool)TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) && (bool)MQLInfoInteger(MQL_TRADE_ALLOWED) && (bool)AccountInfoInteger(ACCOUNT_TRADE_EXPERT); }

int OnInit()
{
   if(StringLen(InpKey) < 24) { Print("Hazway bridge: paste the connector key (24+ characters) into InpKey."); return INIT_PARAMETERS_INCORRECT; }
   if(StringFind(InpServer, "https://") != 0) { Print("Hazway bridge: the server address must start with https://"); return INIT_PARAMETERS_INCORRECT; }
   trade.SetExpertMagicNumber(BRIDGE_MAGIC);
   ArrayResize(g_sym, 0); ArrayResize(g_alias, 0); ArrayResize(g_broker, 0); ArrayResize(g_quote, 0); ArrayResize(g_tried, 0);   // the account may have changed
   ArrayResize(g_all, 0); ArrayResize(g_allUp, 0);
   g_startMs = GetTickCount64(); g_lastSync = 0; g_busy = false;
   EventSetTimer(1);
   if(!Hedging()) Print("Hazway bridge: this is a netting account. Scanner orders are refused; a hedging account is needed.");
   Print("Hazway bridge started. ", IsDemo() ? "Demo account." : (InpAllowRealAccount ? "REAL account, allowed by you." : "REAL account: bridge account actions blocked (reporting only)."));
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason) { EventKillTimer(); Comment(""); }

//+------------------------------------------------------------------+
// Symbols: exact name first, then the name plus a broker suffix (XAUUSD+, XAUUSD.r, XAUUSDm).
bool SuffixOk(const string rest)
{
   if(StringLen(rest) == 0 || StringLen(rest) > 4) return false;
   for(int i = 0; i < StringLen(rest); i++) { ushort d = StringGetCharacter(rest, i); if(d >= '0' && d <= '9') return false; }     // -F7 and the like are dated futures
   ushort c = StringGetCharacter(rest, 0);
   return (c == '.' || c == '+' || c == '-' || c == '_' || c == '#' || (c >= 'a' && c <= 'z'));
}

string FindBroker(const string name, const string aliases)
{
   int total = SymbolsTotal(false);
   if(ArraySize(g_all) != total)
   {
      ArrayResize(g_all, total); ArrayResize(g_allUp, total);
      for(int i = 0; i < total; i++) { g_all[i] = SymbolName(i, false); g_allUp[i] = Upper(g_all[i]); }
   }
   string want[]; int n = StringSplit(name + (aliases == "" ? "" : "," + aliases), ',', want);
   for(int w = 0; w < n; w++)
   {
      if(want[w] == "") continue;
      string best = "", up = Upper(want[w]);
      for(int i = 0; i < total; i++)
      {
         if(StringFind(g_allUp[i], up) != 0) continue;
         bool exact = (g_allUp[i] == up);
         if(!exact && !SuffixOk(StringSubstr(g_all[i], StringLen(up)))) continue;
         if(SymbolInfoInteger(g_all[i], SYMBOL_TRADE_MODE) != SYMBOL_TRADE_MODE_FULL) continue;
         if(exact) { best = g_all[i]; break; }
         if(best == "" || StringLen(g_all[i]) < StringLen(best)) best = g_all[i];
      }
      if(best != "") return best;
   }
   return "";
}

int Index(const string name)
{
   for(int i = 0; i < ArraySize(g_sym); i++) if(g_sym[i] == name) return i;
   return -1;
}
string Broker(const string name) { int i = Index(name); return i < 0 ? "" : g_broker[i]; }
string Ours(const string broker)
{
   for(int i = 0; i < ArraySize(g_sym); i++) if(g_broker[i] == broker && broker != "") return g_sym[i];
   return broker;
}
void Watch(const string name, const string aliases, const bool quote)
{
   int i = Index(name);
   if(i < 0)
   {
      i = ArraySize(g_sym);
      if(i >= 200) return;
      ArrayResize(g_sym, i + 1); ArrayResize(g_alias, i + 1); ArrayResize(g_broker, i + 1); ArrayResize(g_quote, i + 1); ArrayResize(g_tried, i + 1);
      g_sym[i] = name; g_alias[i] = aliases; g_broker[i] = ""; g_quote[i] = false; g_tried[i] = 0;
   }
   if(g_broker[i] == "" && TimeLocal() - g_tried[i] >= 300) { g_tried[i] = TimeLocal(); g_broker[i] = FindBroker(name, aliases); }
   if(quote && !g_quote[i] && g_broker[i] != "") g_quote[i] = SymbolSelect(g_broker[i], true);
   if(!quote) g_quote[i] = false;
}

//+------------------------------------------------------------------+
// Balance at the start of the server day, rebuilt from history so a restart cannot reset the daily stop. -1 = not known.
double DayStart()
{
   if(!Online()) return -1;
   MqlDateTime dt; TimeToStruct(TimeTradeServer(), dt);
   datetime from = TimeTradeServer() - (dt.hour * 3600 + dt.min * 60 + dt.sec);
   double net = 0;
   if(!HistorySelect(from, TimeTradeServer() + 86400)) return -1;
   for(int i = 0; i < HistoryDealsTotal(); i++)
   {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0) continue;
      long type = HistoryDealGetInteger(d, DEAL_TYPE);
      if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL) continue;       // deposits and withdrawals are not trading results
      net += HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP) + HistoryDealGetDouble(d, DEAL_COMMISSION) + HistoryDealGetDouble(d, DEAL_FEE);
   }
   return AccountInfoDouble(ACCOUNT_BALANCE) - net;
}
double Today() { MqlDateTime dt; TimeToStruct(TimeTradeServer(), dt); return dt.year * 1000.0 + dt.day_of_year; }
bool   DoneToday(const string gv) { return GlobalVariableCheck(gv) && GlobalVariableGet(gv) == Today(); }

// Once hit, the stop stays on for the rest of the server day, for this account only.
bool StopLatched() { return DoneToday("HZB_STOP_" + LoginHash()); }
bool DailyStop(const double start)
{
   if(StopLatched()) return true;
   if(start <= 0 || Eq() > start * (1.0 - MathMin(2.0, InpDailyStopPct) / 100.0)) return false;
   GlobalVariableSet("HZB_STOP_" + LoginHash(), Today()); GlobalVariablesFlush();
   Print("Hazway bridge: account down ", DoubleToString(MathMin(2.0, InpDailyStopPct), 1), "% today. No new scanner trades until tomorrow.");
   return true;
}

// Last Sunday of `month` in `year`, 01:00 GMT, as a GMT datetime. Used for London DST.
datetime LastSunday(const int year, const int month)
{
   MqlDateTime dt;
   dt.year = year; dt.mon = month; dt.day = 31; dt.hour = 1; dt.min = 0; dt.sec = 0;
   datetime t = StructToTime(dt);
   TimeToStruct(t, dt);
   while(dt.day_of_week != 0) { t -= 86400; TimeToStruct(t, dt); }
   return t;
}
bool LondonDST(const datetime gmt)
{
   MqlDateTime dt; TimeToStruct(gmt, dt);
   return gmt >= LastSunday(dt.year, 3) && gmt < LastSunday(dt.year, 10);
}
datetime LondonNow() { datetime gmt = TimeGMT(); return gmt + (LondonDST(gmt) ? 3600 : 0); }

bool CryptoSym(const string name)
{
   string u = Upper(name);
   string keys[] = {"BTC","XBT","ETH","SOL","XRP","ADA","DOGE","XDG","LTC","LINK","AVAX","DOT","BCH","UNI","ATOM","XLM","AAVE","TRX"};
   for(int i = 0; i < ArraySize(keys); i++) if(StringFind(u, keys[i]) == 0 || StringFind(u, keys[i]) > 0 && StringFind(u, "USD") >= 0 && StringFind(u, keys[i]) <= 3) return true;
   return false;
}

bool FridayNoEntry()
{
   MqlDateTime dt; TimeToStruct(LondonNow(), dt);
   if(dt.day_of_week == 0 || dt.day_of_week == 6) return true;                 // Sunday / Saturday
   return dt.day_of_week == 5 && dt.hour >= InpFridayNoEntryHour;
}
bool FridayFlattenNow()
{
   if(!InpFridayFlatten) return false;
   MqlDateTime dt; TimeToStruct(LondonNow(), dt);
   if(dt.day_of_week == 6 || dt.day_of_week == 0) return true;
   if(dt.day_of_week != 5) return false;
   return dt.hour > InpFridayFlattenHour || (dt.hour == InpFridayFlattenHour && dt.min >= InpFridayFlattenMin);
}
datetime FridayCloseGmt()
{
   datetime london = LondonNow();
   MqlDateTime dt; TimeToStruct(london, dt);
   int add = (5 - dt.day_of_week + 7) % 7;
   datetime flat = london - (dt.hour * 3600 + dt.min * 60 + dt.sec) + add * 86400 + InpFridayFlattenHour * 3600 + InpFridayFlattenMin * 60;
   if(flat <= london) flat += 7 * 86400;
   datetime gmt = TimeGMT();
   return flat - (london - gmt);                                              // London wall time back to GMT unix
}

// Balance at Monday 00:00 Europe/London, rebuilt from deal history so a restart cannot reset the weekly stop. -1 = not known.
double WeekStart()
{
   if(!Online()) return -1;
   datetime london = LondonNow();
   MqlDateTime dt; TimeToStruct(london, dt);
   int back = (dt.day_of_week + 6) % 7;                                       // Monday = 1 in MQL (Sunday = 0)
   datetime mondayLondon = london - (dt.hour * 3600 + dt.min * 60 + dt.sec) - back * 86400;
   datetime from = mondayLondon - (london - TimeGMT());                       // convert London midnight to GMT, then broker deals use server time window
   datetime fromServer = TimeTradeServer() - (TimeGMT() - from);
   double net = 0;
   if(!HistorySelect(fromServer, TimeTradeServer() + 86400)) return -1;
   for(int i = 0; i < HistoryDealsTotal(); i++)
   {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0) continue;
      long type = HistoryDealGetInteger(d, DEAL_TYPE);
      if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL) continue;
      net += HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP) + HistoryDealGetDouble(d, DEAL_COMMISSION) + HistoryDealGetDouble(d, DEAL_FEE);
   }
   return AccountInfoDouble(ACCOUNT_BALANCE) - net;
}
double ThisWeek()
{
   MqlDateTime dt; TimeToStruct(LondonNow(), dt);
   int back = (dt.day_of_week + 6) % 7;
   datetime monday = LondonNow() - (dt.hour * 3600 + dt.min * 60 + dt.sec) - back * 86400;
   TimeToStruct(monday, dt);
   return dt.year * 1000.0 + dt.day_of_year;
}
bool WeekLatched() { return GlobalVariableCheck("HZB_WEEK_" + LoginHash()) && GlobalVariableGet("HZB_WEEK_" + LoginHash()) == ThisWeek(); }
bool WeeklyStop(const double start)
{
   if(WeekLatched()) return true;
   if(start <= 0 || Eq() > start * (1.0 - MathMin(5.0, InpWeeklyStopPct) / 100.0)) return false;
   GlobalVariableSet("HZB_WEEK_" + LoginHash(), ThisWeek()); GlobalVariablesFlush();
   Print("Hazway bridge: account down ", DoubleToString(MathMin(5.0, InpWeeklyStopPct), 1), "% this week. No new scanner trades until Monday.");
   return true;
}

//+------------------------------------------------------------------+
// The other two bots talk through files in the shared folder.
string ReadCommon(const string file)
{
   if(!FileIsExist(file, FILE_COMMON)) return "";
   int h = FileOpen(file, FILE_READ | FILE_TXT | FILE_ANSI | FILE_COMMON | FILE_SHARE_READ | FILE_SHARE_WRITE);
   if(h == INVALID_HANDLE) return "";
   string s = "";
   while(!FileIsEnding(h)) s += FileReadString(h);
   FileClose(h);
   return s;
}
bool KillWaiting(const string file)       // a kill the bot has not read yet must never be overwritten
{
   string s = ReadCommon(file); StringTrimLeft(s); StringTrimRight(s); StringToLower(s);
   return s == "kill";
}
bool SendCommand(const string file, const string cmd)
{
   if(!AccountActionsAllowed()) return false;
   if(KillWaiting(file)) return cmd == "kill";
   int h = FileOpen(file, FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON | FILE_SHARE_READ | FILE_SHARE_WRITE);
   if(h == INVALID_HANDLE) { Print("Hazway bridge: could not write ", file); return false; }
   FileWriteString(h, cmd);
   FileClose(h);
   Print("Hazway bridge: sent '", cmd, "' to ", file);
   return true;
}
string Field(const string js, const string key)       // raw value of a top-level field in a status file
{
   int p = StringFind(js, "\"" + key + "\":");
   if(p < 0) return "";
   p += StringLen(key) + 3;
   bool quoted = (StringGetCharacter(js, p) == '"');
   if(quoted) p++;
   int e = p;
   while(e < StringLen(js))
   {
      ushort c = StringGetCharacter(js, e);
      if(quoted ? (c == '"') : (c == ',' || c == '}')) break;
      e++;
   }
   return StringSubstr(js, p, e - p);
}
string BotJson(const string file)
{
   string js = ReadCommon(file);
   if(js == "") return "null";
   string nums[8] = {"heartbeat", "pnl_today", "pnl_week", "pnl_30d", "trades_30d", "wins_30d", "profit_factor", "open_positions"};
   string out = "{" + JS("state", Field(js, "state")) + "," + JS("why", Field(js, "why")) + "," + JS("trend", Field(js, "trend")) + "," + JB("paused", Field(js, "paused") == "true");
   for(int i = 0; i < 8; i++) out += "," + JN(nums[i], StringToDouble(Field(js, nums[i])));
   return out + "}";
}

//+------------------------------------------------------------------+
// Each command id is carried out once, even across restarts, and acknowledged until the server has heard.
void RunCommand(const string cid, const string bot, const string cmd)
{
   if(!AccountActionsAllowed()) return;  // no command file or acknowledgement of a blocked command
   if(StringLen(cid) == 0 || StringLen(cid) > 20 || (cmd != "pause" && cmd != "resume" && cmd != "kill")) return;
   string gv = "HZK_" + cid;
   if(!GlobalVariableCheck(gv))
   {
      string file = (bot == "gold") ? "HZ_cmd.txt" : (bot == "sar" ? "XAU_SAR_cmd.txt" : "");
      if(file == "" || !SendCommand(file, cmd)) return;                // not done: the server will send it again
      GlobalVariableSet(gv, (double)TimeGMT()); GlobalVariablesFlush();
   }
   for(int i = 0; i < ArraySize(g_acks); i++) if(g_acks[i] == cid) return;
   int n = ArraySize(g_acks); ArrayResize(g_acks, n + 1); g_acks[n] = cid;
}
void PauseAtStop(const string file, const string status, const string key)
{
   if(!AccountActionsAllowed()) return;
   string gv = "HZB_" + key + "_" + LoginHash();
   if(DoneToday(gv) || MathAbs((double)TimeGMT() - StringToDouble(Field(ReadCommon(status), "heartbeat"))) > 120) return;    // done, or not running
   if(SendCommand(file, "pause") || KillWaiting(file)) GlobalVariableSet(gv, Today());                                      // a waiting kill pauses it too
}

//+------------------------------------------------------------------+
// Which idea a position belongs to. The comment says so; if the broker rewrote it, our own ticket record does.
double IdNumber(const string id)
{
   double v = 0;
   for(int i = 0; i < StringLen(id); i++)
   {
      ushort c = StringGetCharacter(id, i); int d = (c >= '0' && c <= '9') ? c - '0' : ((c >= 'a' && c <= 'f') ? c - 'a' + 10 : -1);
      if(d < 0) return -1;
      v = v * 16 + d;
   }
   return StringLen(id) == 10 ? v : -1;
}
void Remember(const ulong ticket, const string id) { double v = IdNumber(id); if(ticket > 0 && v >= 0) GlobalVariableSet("HZT_" + (string)ticket, v); }
string IdeaOf(const ulong ticket, const string comment)
{
   if(StringFind(comment, TAG) == 0 && IdNumber(StringSubstr(comment, 3)) >= 0) return StringSubstr(comment, 3);
   string gv = "HZT_" + (string)ticket;
   return GlobalVariableCheck(gv) ? StringFormat("%010I64x", (long)GlobalVariableGet(gv)) : "";
}
int CountIdea(const string id, ulong &newest)
{
   int n = 0; newest = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0 || PositionGetInteger(POSITION_MAGIC) != BRIDGE_MAGIC || IdeaOf(t, PositionGetString(POSITION_COMMENT)) != id) continue;
      n++; if(t > newest) newest = t;
   }
   return n;
}
// Any position of ours on this symbol that no idea owns yet, for a reply that got lost on the way.
ulong FindOrphan(const string id, const string symbol, const ulong notThis)
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0 || t == notThis || PositionGetInteger(POSITION_MAGIC) != BRIDGE_MAGIC || PositionGetString(POSITION_SYMBOL) != symbol) continue;
      string who = IdeaOf(t, PositionGetString(POSITION_COMMENT));
      if(who == id || who == "") return t;
   }
   return 0;
}

//+------------------------------------------------------------------+
// The account's own trade history, for the Results screen: the last 400 days, 150 deals at a time, then new ones as they happen.
// Everything is sent again every six hours; the server keeps one copy of each deal.
string Deals()
{
   g_dealNext = g_dealAt;
   if(ArraySize(g_sym) == 0) return "";                              // market names arrive with the first reply
   ulong ms = GetTickCount64();
   if(g_dealLogin != LoginHash() || ms - g_dealReset >= 21600000) { g_dealLogin = LoginHash(); g_dealReset = ms; g_dealAt = 0; g_dealFrom = TimeTradeServer() - 400 * 86400; }
   g_dealNext = g_dealAt;
   if(!Online() || !HistorySelect(g_dealFrom, TimeTradeServer() + 86400)) return "";
   int total = HistoryDealsTotal(), n = 0; string out = "";
   if(g_dealAt > total) g_dealAt = 0;
   for(g_dealNext = g_dealAt; g_dealNext < total && n < 150; g_dealNext++)
   {
      ulong d = HistoryDealGetTicket(g_dealNext);
      if(d == 0) break;
      long type = HistoryDealGetInteger(d, DEAL_TYPE);
      if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL) continue;
      string note = HistoryDealGetString(d, DEAL_COMMENT), who = IdeaOf((ulong)HistoryDealGetInteger(d, DEAL_POSITION_ID), note);
      double net = HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP) + HistoryDealGetDouble(d, DEAL_COMMISSION) + HistoryDealGetDouble(d, DEAL_FEE);
      out += (n > 0 ? "," : "") + "{" + JS("t", (string)d) + "," + JS("p", (string)HistoryDealGetInteger(d, DEAL_POSITION_ID)) + "," + JN("e", (double)HistoryDealGetInteger(d, DEAL_ENTRY), 0) + "," + JN("at", (double)HistoryDealGetInteger(d, DEAL_TIME), 0) + "," +
             JS("s", Ours(HistoryDealGetString(d, DEAL_SYMBOL))) + "," + JB("b", type == DEAL_TYPE_BUY) + "," + JN("v", HistoryDealGetDouble(d, DEAL_VOLUME)) + "," + JN("x", HistoryDealGetDouble(d, DEAL_PRICE), 6) + "," + JN("n", net) + "," +
             JN("m", (double)HistoryDealGetInteger(d, DEAL_MAGIC), 0) + "," + JN("r", (double)HistoryDealGetInteger(d, DEAL_REASON), 0) + "," + JS("c", who == "" ? "" : TAG + who) + "}";
      n++;
   }
   return out;
}

string Report(const double dayStart, const double weekStart)
{
   string pos = "", sym = "", res = "";
   for(int i = 0; i < PositionsTotal(); i++)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(pos != "") pos += ",";
      int d = (int)SymbolInfoInteger(PositionGetString(POSITION_SYMBOL), SYMBOL_DIGITS);
      string note = PositionGetString(POSITION_COMMENT);
      if(PositionGetInteger(POSITION_MAGIC) == BRIDGE_MAGIC) { string who = IdeaOf(t, note); if(who != "") note = TAG + who; }
      pos += "{" + JS("ticket", (string)t) + "," + JS("sym", Ours(PositionGetString(POSITION_SYMBOL))) + "," + JS("side", PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? "BUY" : "SELL") + "," +
             JN("magic", (double)PositionGetInteger(POSITION_MAGIC), 0) + "," + JS("comment", note) + "," + JN("lots", PositionGetDouble(POSITION_VOLUME)) + "," +
             JN("open", PositionGetDouble(POSITION_PRICE_OPEN), d) + "," + JN("sl", PositionGetDouble(POSITION_SL), d) + "," + JN("tp", PositionGetDouble(POSITION_TP), d) + "," +
             JN("profit", PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP)) + "}";
   }
   int sent = 0, no = 0, nu = 0;
   string offered = "", unmatched = "";
   for(int i = 0; i < ArraySize(g_sym); i++)
   {
      if(g_broker[i] == "")
      {
         if(nu < 140) { if(unmatched != "") unmatched += ","; unmatched += "\"" + g_sym[i] + "\""; nu++; }
         continue;
      }
      if(no < 140) { if(offered != "") offered += ","; offered += "\"" + g_sym[i] + "\""; no++; }
      if(!g_quote[i] || sent >= 130) continue;
      MqlTick tk;
      if(!SymbolInfoTick(g_broker[i], tk) || tk.bid <= 0 || tk.ask < tk.bid || TimeTradeServer() - tk.time > 300) continue;
      if(sym != "") sym += ",";
      int d = (int)SymbolInfoInteger(g_broker[i], SYMBOL_DIGITS);
      sym += "\"" + g_sym[i] + "\":{" + JN("bid", tk.bid, d) + "," + JN("ask", tk.ask, d) + "}"; sent++;
   }
   for(int i = 0; i < ArraySize(g_results); i++) res += (i > 0 ? "," : "") + g_results[i];
   string login = (string)AccountInfoInteger(ACCOUNT_LOGIN), acks = "";
   for(int i = 0; i < ArraySize(g_acks); i++) acks += (i > 0 ? "," : "") + "\"" + Esc(g_acks[i]) + "\"";
   return "{\"v\":1," + JB("demo", IsDemo()) + "," + JB("hedging", Hedging()) + "," + JB("trail", true) + "," + JB("stop_latched", StopLatched()) + "," + JB("week_stop_latched", WeekLatched()) + "," + JS("login_hash", LoginHash()) + "," + JB("algo", AlgoOn()) + "," + JS("currency", AccountInfoString(ACCOUNT_CURRENCY)) + "," + JS("server", AccountInfoString(ACCOUNT_SERVER)) + "," +
          JS("login_tail", StringSubstr(login, (int)MathMax(0, StringLen(login) - 4))) + "," + JN("balance", AccountInfoDouble(ACCOUNT_BALANCE)) + "," + JN("equity", Eq()) + "," +
          JN("day_start", MathMax(0, dayStart)) + "," + JN("week_start", MathMax(0, weekStart)) + ",\"positions\":[" + pos + "],\"symbols\":{" + sym + "},\"offered\":[" + offered + "],\"unmatched\":[" + unmatched + "],\"bots\":{\"gold\":" + BotJson("HZ_status.json") + ",\"sar\":" + BotJson("XAU_SAR_status.json") + "},\"acks\":[" + acks + "],\"results\":[" + res + "],\"clock\":" + (string)(long)(TimeTradeServer() - TimeGMT()) + ",\"deals\":[" + Deals() + "]}";
}

void Result(const string id, const bool ok, const string msg, const ulong ticket = 0, const double price = 0, const double lots = 0)
{
   int n = ArraySize(g_results);
   ArrayResize(g_results, n + 1);
   g_results[n] = "{" + JS("id", id) + "," + JB("ok", ok) + "," + JS("msg", msg) + "," + JS("ticket", (string)ticket) + "," + JN("price", price, 5) + "," + JN("lots", lots) + "}";
   Print("Hazway bridge: idea ", id, ok ? " placed. " : " not placed: ", msg);
}

//+------------------------------------------------------------------+
int OpenIdeas()                 // scanner trades open now: a two-part trade counts once, a trade with no known owner counts on its own
{
   string seen = ","; int n = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0 || PositionGetInteger(POSITION_MAGIC) != BRIDGE_MAGIC) continue;
      string who = IdeaOf(t, PositionGetString(POSITION_COMMENT));
      if(who == "") { n++; continue; }
      if(StringFind(seen, "," + who + ",") < 0) { seen += who + ","; n++; }
   }
   return n;
}
bool Holds(const string broker)
{
   for(int i = PositionsTotal() - 1; i >= 0; i--) { ulong t = PositionGetTicket(i); if(t != 0 && PositionGetString(POSITION_SYMBOL) == broker) return true; }
   return false;
}

bool LiveTick(const string s, MqlTick &tk)      // a symbol only just added to Market Watch needs a moment for its first price
{
   for(int k = 0; k < 13; k++)
   {
      if(SymbolInfoTick(s, tk) && tk.bid > 0 && tk.ask >= tk.bid && TimeTradeServer() - tk.time <= 120) return true;
      Sleep(250);
   }
   return false;
}

// Sends one market order. 1 = open, 0 = refused, -1 = the broker never gave a clear answer.
int Send(const bool buy, const double lots, const string s, const double sl, const double tp, const string id, const ulong other, ulong &ticket, double &price, double &filled)
{
   ticket = 0; price = 0; filled = lots;
   if(!AccountActionsAllowed()) return 0;
   bool sent = buy ? trade.Buy(lots, s, 0, sl, tp, TAG + id) : trade.Sell(lots, s, 0, sl, tp, TAG + id);
   uint rc = trade.ResultRetcode();
   bool clear = sent && (rc == TRADE_RETCODE_DONE || rc == TRADE_RETCODE_DONE_PARTIAL);
   bool unsure = !clear && (rc == TRADE_RETCODE_TIMEOUT || rc == TRADE_RETCODE_CONNECTION || rc == TRADE_RETCODE_PLACED || rc == 0);
   if(!clear && !unsure) return 0;
   if(clear)
   {
      ticket = trade.ResultOrder(); price = trade.ResultPrice();
      if(trade.ResultVolume() > 0) filled = trade.ResultVolume();
      Remember(ticket, id); GlobalVariablesFlush();
      return 1;
   }
   for(int k = 0; k < 20; k++)
   {
      ulong t = FindOrphan(id, s, other);
      if(t != 0 && PositionSelectByTicket(t))
      {
         ticket = t; price = PositionGetDouble(POSITION_PRICE_OPEN); filled = PositionGetDouble(POSITION_VOLUME);
         Remember(t, id); GlobalVariablesFlush();
         return 1;
      }
      Sleep(250);
   }
   return -1;
}

// Average round-trip commission per lot from this account's recent deals on the symbol. 0 when none is known.
double CommissionPerLot(const string s)
{
   if(!HistorySelect(TimeTradeServer() - 30 * 86400, TimeTradeServer() + 60)) return 0;
   double paid = 0, lots = 0;
   for(int i = HistoryDealsTotal() - 1; i >= 0 && lots < 50; i--)
   {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0) continue;
      if(HistoryDealGetString(d, DEAL_SYMBOL) != s) continue;
      long type = HistoryDealGetInteger(d, DEAL_TYPE);
      if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL) continue;
      double v = HistoryDealGetDouble(d, DEAL_VOLUME);
      if(v <= 0) continue;
      paid += MathAbs(HistoryDealGetDouble(d, DEAL_COMMISSION) + HistoryDealGetDouble(d, DEAL_FEE));
      lots += v;
   }
   if(lots <= 0) return 0;
   return 2.0 * paid / lots;                                          // open and close
}

// ORDER|id|symbol|side|entry|stop|target|tp1|risk %|demo only|expires|close by (both unix GMT, close by 0 = no time limit)|exit
// exit (only on the tested gold rules): a price distance = trail the stop that far behind the best price; -1 = leave the stop where it is.
void PlaceOrder(string &f[], const double dayStart, const double weekStart)
{
   if(ArraySize(f) < 12) return;
   string id = f[1], gv = "HZB_" + id;
   if(IdNumber(id) < 0 || GlobalVariableCheck(gv)) return;           // seen before: never place it twice
   if(GlobalVariableSet(gv, (double)TimeGMT()) == 0) { Result(id, false, "could not record the order, so it was not sent"); return; }
   GlobalVariablesFlush();
   bool buy = (f[3] == "BUY");
   double entry = StringToDouble(f[4]), stop = StringToDouble(f[5]), target = StringToDouble(f[6]), tp1 = StringToDouble(f[7]);
   double risk = MathMin(StringToDouble(f[8]), MathMin(1.0, InpMaxRiskPct)), dist = MathAbs(entry - stop);
   long closeBy = StringToInteger(f[11]);
   if(!buy && f[3] != "SELL") { Result(id, false, "unknown side"); return; }
   if(!AccountActionsAllowed() || (!IsDemo() && f[9] != "0")) { Result(id, false, "real account is blocked"); return; }
   if(!Hedging()) { Result(id, false, "netting account: a hedging account is needed"); return; }
   if(!AlgoOn()) { Result(id, false, "Algo Trading is off"); return; }
   if(!CryptoSym(f[2]) && FridayNoEntry()) { Result(id, false, "no new non-crypto trades after Friday midday UK"); return; }
   if(!CryptoSym(f[2]))
   {
      long flat = (long)FridayCloseGmt();
      if(closeBy <= 0 || closeBy > flat) closeBy = flat;             // never hold FX/gold/indices through the weekend gap
   }
   if((long)TimeGMT() > StringToInteger(f[10]) || (closeBy > 0 && (long)TimeGMT() >= closeBy)) { Result(id, false, "arrived too late (or the PC clock is wrong)"); return; }
   if(dist <= 0 || risk <= 0 || (buy ? !(stop < entry && target > entry) : !(stop > entry && target < entry))) { Result(id, false, "stop or target on the wrong side"); return; }
   if(tp1 > 0 && (buy ? !(tp1 > entry && tp1 < target) : !(tp1 < entry && tp1 > target))) tp1 = 0;
   if(DailyStop(dayStart)) { Result(id, false, "daily stop reached"); return; }
   if(dayStart <= 0) { Result(id, false, "today's results are not loaded, so the daily stop can't be checked"); return; }
   if(WeeklyStop(weekStart)) { Result(id, false, "weekly stop reached"); return; }
   if(weekStart <= 0) { Result(id, false, "this week's results are not loaded, so the weekly stop can't be checked"); return; }
   if(OpenIdeas() >= MathMin(4, InpMaxOpen)) { Result(id, false, "too many open trades"); return; }
   string s = Broker(f[2]);
   if(s == "") { Result(id, false, f[2] + " is not offered on this account"); return; }
   SymbolSelect(s, true);
   if(Holds(s)) { Result(id, false, "already a trade open on " + s); return; }
   MqlTick tk;
   if(!LiveTick(s, tk)) { Result(id, false, "no live price for " + s); return; }
   if(tk.ask - tk.bid > InpMaxSpreadOfStop * dist) { Result(id, false, "spread too wide at the broker"); return; }
   double px = buy ? tk.ask : tk.bid;
   if(MathAbs(px - entry) > InpMaxPriceGap * dist) { Result(id, false, "broker price is too far from the plan"); return; }

   // Keep the planned distances, measured from this broker's own price.
   int dg = (int)SymbolInfoInteger(s, SYMBOL_DIGITS); int dir = buy ? 1 : -1;
   double sl = NormalizeDouble(px - dir * dist, dg), tp = NormalizeDouble(px + dir * MathAbs(target - entry), dg);
   double part = (tp1 > 0) ? NormalizeDouble(px + dir * MathAbs(tp1 - entry), dg) : 0;
   double minDist = (double)SymbolInfoInteger(s, SYMBOL_TRADE_STOPS_LEVEL) * SymbolInfoDouble(s, SYMBOL_POINT);
   if(dist <= minDist) { Result(id, false, "stop is closer than the broker allows"); return; }

   ENUM_ORDER_TYPE type = buy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   double loss = 0;
   if(!OrderCalcProfit(type, s, 1.0, px, sl, loss) || loss >= 0) { Result(id, false, "could not work out the lot size"); return; }
   double step = SymbolInfoDouble(s, SYMBOL_VOLUME_STEP), vmin = SymbolInfoDouble(s, SYMBOL_VOLUME_MIN), vmax = SymbolInfoDouble(s, SYMBOL_VOLUME_MAX);
   if(step <= 0) { Result(id, false, "could not read the lot step"); return; }
   double money = MathMin(AccountInfoDouble(ACCOUNT_BALANCE), Eq()) * risk / 100.0;
   double comm = CommissionPerLot(s);                                 // round-trip commission per lot, when recent deals show it
   double perLot = -loss + MathMax(0, comm);
   double lots = NormalizeDouble(MathMin(vmax, MathFloor(money / perLot / step + 1e-9) * step), 8);          // always rounded down, commission included
   if(lots < vmin) { Result(id, false, "even the smallest size risks more than " + DoubleToString(risk, 2) + "%"); return; }
   double need = 0;
   if(!OrderCalcMargin(type, s, lots, px, need) || need > AccountInfoDouble(ACCOUNT_MARGIN_FREE) * InpMaxMarginUsePct / 100.0) { Result(id, false, "not enough free margin"); return; }

   trade.SetTypeFillingBySymbol(s);
   trade.SetDeviationInPoints((ulong)MathMax(1, 0.05 * dist / SymbolInfoDouble(s, SYMBOL_POINT)));
   double half = NormalizeDouble(MathFloor(lots / 2.0 / step + 1e-9) * step, 8);
   bool split = (part > 0 && half >= vmin && lots - half >= vmin - 1e-9);
   if(part > 0) GlobalVariableSet("HZP_" + id, part);                // at this price the stop goes to entry
   if(closeBy > 0) GlobalVariableSet("HZC_" + id, (double)closeBy);  // time limit
   GlobalVariableSet("HZR_" + id, dist);                             // original stop distance, for +1R breakeven and trailing
   if(ArraySize(f) > 12) GlobalVariableSet("HZL_" + id, StringToDouble(f[12]));   // tested exit: no breakeven, trail if above 0
   GlobalVariablesFlush();                                           // both survive a crash straight after the order
   ulong t1 = 0, t2 = 0; double p1 = 0, p2 = 0, v1 = 0, v2 = 0; string note = "";
   int one = Send(buy, split ? half : lots, s, sl, split ? part : tp, id, 0, t1, p1, v1);
   if(one == 0) { Result(id, false, "broker said: " + trade.ResultRetcodeDescription()); return; }
   if(one < 0) { Print("Hazway bridge: idea ", id, ": no clear answer from the broker. Check the terminal."); return; }              // no result: the server flags it for a human
   if(split)
   {
      int two = Send(buy, NormalizeDouble(lots - half, 8), s, sl, tp, id, t1, t2, p2, v2);
      if(two == 1) { GlobalVariableSet("HZQ_" + id, 1); GlobalVariablesFlush(); }
      else { v2 = 0; note = two == 0 ? "second half refused: " + trade.ResultRetcodeDescription() : "second half unconfirmed: check the terminal"; }
   }
   Result(id, true, note, t1, p1, v1 + v2);
}

// Has the first target traded since the position opened? One-minute bars catch a spike that fell between two checks.
bool TouchedSince(const string s, const bool buy, const datetime opened, const double at)
{
   double bid = SymbolInfoDouble(s, SYMBOL_BID), ask = SymbolInfoDouble(s, SYMBOL_ASK);
   if(bid <= 0 || ask <= 0) return false;
   if(buy ? bid >= at : ask <= at) return true;
   int bars = iBarShift(s, PERIOD_M1, opened);                       // leaves out the minute it opened in
   if(bars < 1) return false;
   int k = buy ? iHighest(s, PERIOD_M1, MODE_HIGH, bars, 0) : iLowest(s, PERIOD_M1, MODE_LOW, bars, 0);
   if(k < 0) return false;
   double x = buy ? iHigh(s, PERIOD_M1, k) : iLow(s, PERIOD_M1, k) + (ask - bid);
   return x > 0 && (buy ? x >= at : x <= at);
}

bool ProtectModify(const ulong ticket, const string s, const bool buy, const double want, const double tp, const double minChange)
{
   if(!AccountActionsAllowed()) return false;
   if(!PositionSelectByTicket(ticket)) return false;
   double sl = PositionGetDouble(POSITION_SL);
   double point = SymbolInfoDouble(s, SYMBOL_POINT);
   double room = (double)SymbolInfoInteger(s, SYMBOL_TRADE_STOPS_LEVEL) * point;
   double bid = SymbolInfoDouble(s, SYMBOL_BID), ask = SymbolInfoDouble(s, SYMBOL_ASK);
   double px = buy ? bid : ask;
   if(px <= 0 || point <= 0) return false;
   if(buy && want >= px - room) return false;                        // broker would reject a stop inside SYMBOL_TRADE_STOPS_LEVEL
   if(!buy && want <= px + room) return false;
   if(sl > 0 && (buy ? want <= sl + minChange : want >= sl - minChange)) return true;   // already protected; do not spam PositionModify
   int dg = (int)SymbolInfoInteger(s, SYMBOL_DIGITS);
   return AllowedModify(ticket, NormalizeDouble(want, dg), tp) && trade.ResultRetcode() == TRADE_RETCODE_DONE;
}

// Trail the stop a fixed distance behind the best price since the trade opened. One-minute bars cover time the PC was away.
void Follow(const ulong t, const string s, const bool buy, const double open, const datetime opened, const double tp, const double d, const double minChange, ulong &quietUntil)
{
   if(!AccountActionsAllowed()) return;
   double bid = SymbolInfoDouble(s, SYMBOL_BID), ask = SymbolInfoDouble(s, SYMBOL_ASK);
   if(bid <= 0 || ask <= 0) return;
   double best = buy ? MathMax(open, bid) : MathMin(open, ask);
   int bars = iBarShift(s, PERIOD_M1, opened);
   if(bars >= 1)
   {
      int k = buy ? iHighest(s, PERIOD_M1, MODE_HIGH, bars, 0) : iLowest(s, PERIOD_M1, MODE_LOW, bars, 0);
      if(k >= 0) best = buy ? MathMax(best, iHigh(s, PERIOD_M1, k)) : MathMin(best, iLow(s, PERIOD_M1, k) + (ask - bid));
   }
   double want = buy ? best - d : best + d;
   if(buy ? bid <= want : ask >= want)                               // already through where the stop belongs
   {
      if(!(AllowedClose(t) && trade.ResultRetcode() == TRADE_RETCODE_DONE)) { Print("Hazway bridge: could not close trailed trade ", t, ": ", trade.ResultRetcodeDescription()); quietUntil = GetTickCount64() + 2000; }
      return;
   }
   double point = SymbolInfoDouble(s, SYMBOL_POINT);
   if(!ProtectModify(t, s, buy, want, tp, MathMax(point, minChange)) && PositionSelectByTicket(t))
   {
      double room = (double)SymbolInfoInteger(s, SYMBOL_TRADE_STOPS_LEVEL) * point;
      if(buy ? want < bid - room : want > ask + room) { Print("Hazway bridge: could not trail ", t, ": ", trade.ResultRetcodeDescription()); quietUntil = GetTickCount64() + 2000; }
   }
}

// Two-target trades: once the first target trades, the stop on what is left goes to entry. Trades past their time limit are closed.
// Single-target trades move to breakeven at +1R, then an optional R-based trail. Non-crypto trades flatten before the weekend.
void ManageOpen()
{
   static ulong quietUntil = 0;
   if(!AccountActionsAllowed() || GetTickCount64() < quietUntil || !Online() || !AlgoOn()) return;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong t = PositionGetTicket(i);
      if(t == 0 || PositionGetInteger(POSITION_MAGIC) != BRIDGE_MAGIC) continue;
      string id = IdeaOf(t, PositionGetString(POSITION_COMMENT));
      if(id == "") continue;
      string s = PositionGetString(POSITION_SYMBOL);
      bool buy = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      double open = PositionGetDouble(POSITION_PRICE_OPEN), sl = PositionGetDouble(POSITION_SL), tp = PositionGetDouble(POSITION_TP);
      datetime opened = (datetime)PositionGetInteger(POSITION_TIME);
      Remember(t, id);                                               // reading keeps the record from expiring
      if(FridayFlattenNow() && !CryptoSym(Ours(s)) && !CryptoSym(s))
      {
         if(AllowedClose(t) && trade.ResultRetcode() == TRADE_RETCODE_DONE && !PositionSelectByTicket(t)) Print("Hazway bridge: ", s, " closed before the weekend gap.");
         else { Print("Hazway bridge: could not flatten ", t, " before the weekend: ", trade.ResultRetcodeDescription()); quietUntil = GetTickCount64() + 5000; }
         continue;
      }
      if(GlobalVariableCheck("HZC_" + id) && (double)TimeGMT() >= GlobalVariableGet("HZC_" + id))
      {
         if(AllowedClose(t) && trade.ResultRetcode() == TRADE_RETCODE_DONE && !PositionSelectByTicket(t)) Print("Hazway bridge: ", s, " closed at its time limit.");
         else { Print("Hazway bridge: could not close ", t, " at its time limit: ", trade.ResultRetcodeDescription()); quietUntil = GetTickCount64() + 5000; }
         continue;
      }
      double now = buy ? SymbolInfoDouble(s, SYMBOL_BID) : SymbolInfoDouble(s, SYMBOL_ASK);
      if(now <= 0) continue;
      double gain = buy ? now - open : open - now;
      double risk = GlobalVariableCheck("HZR_" + id) ? GlobalVariableGet("HZR_" + id) : MathAbs(open - sl);
      double point = SymbolInfoDouble(s, SYMBOL_POINT);
      double minChange = MathMax(point, (InpTrailMinChangeR > 0 && risk > 0) ? InpTrailMinChangeR * risk : point);
      if(GlobalVariableCheck("HZP_" + id) && !(sl > 0 && (buy ? sl >= open : sl <= open)))
      {
         ulong newest; bool alone = GlobalVariableCheck("HZQ_" + id) && CountIdea(id, newest) == 1;     // the first half has already closed
         if(alone || TouchedSince(s, buy, opened, GlobalVariableGet("HZP_" + id)))
         {
            double room = (double)SymbolInfoInteger(s, SYMBOL_TRADE_STOPS_LEVEL) * point;
            bool ok = true;
            if(gain > room) ok = AllowedModify(t, NormalizeDouble(open, (int)SymbolInfoInteger(s, SYMBOL_DIGITS)), tp) && trade.ResultRetcode() == TRADE_RETCODE_DONE;
            else if(gain <= 0) ok = AllowedClose(t) && trade.ResultRetcode() == TRADE_RETCODE_DONE && !PositionSelectByTicket(t);                // price is already back at entry: this is where the stop would have been
            if(!ok) { Print("Hazway bridge: could not protect ", t, " at entry: ", trade.ResultRetcodeDescription()); quietUntil = GetTickCount64() + 2000; }
            continue;
         }
      }
      if(GlobalVariableCheck("HZL_" + id))                           // tested gold rules: exactly the exit that was tested
      {
         double d = GlobalVariableGet("HZL_" + id);
         if(d > 0) Follow(t, s, buy, open, opened, tp, d, minChange, quietUntil);
         continue;
      }
      if(risk <= 0) continue;
      bool single = !GlobalVariableCheck("HZP_" + id);
      if(single && InpBreakevenR > 0 && gain >= InpBreakevenR * risk)
      {
         double buf = MathMax(point, InpBreakevenBufferPts * point);
         double be = buy ? open + buf : open - buf;
         if(!(sl > 0 && (buy ? sl >= be - point : sl <= be + point)))
         {
            if(!ProtectModify(t, s, buy, be, tp, minChange))
            { Print("Hazway bridge: could not move ", t, " to breakeven: ", trade.ResultRetcodeDescription()); quietUntil = GetTickCount64() + 2000; }
         }
      }
      if(InpTrailAfterR > 0 && InpTrailStepR > 0 && gain >= InpTrailAfterR * risk)
      {
         if(!PositionSelectByTicket(t)) continue;
         sl = PositionGetDouble(POSITION_SL);
         double trail = buy ? now - InpTrailStepR * risk : now + InpTrailStepR * risk;
         if(buy ? trail > open : trail < open)                       // never trail back through entry once the trail is live
         {
            if(!ProtectModify(t, s, buy, trail, tp, minChange) && trade.ResultRetcode() != TRADE_RETCODE_DONE)
            { Print("Hazway bridge: could not trail ", t, ": ", trade.ResultRetcodeDescription()); quietUntil = GetTickCount64() + 2000; }
         }
      }
   }
}

//+------------------------------------------------------------------+
void OnTimer()
{
   if(g_busy) return;
   g_busy = true;
   ManageOpen();
   ulong ms = GetTickCount64();
   if(ms - g_startMs >= 8000 && ms - g_lastSync >= (ulong)MathMax(2, InpPollSeconds) * 1000)        // give the terminal a moment to load history first
   {
      g_lastSync = ms;
      double start = DayStart();
      double week = WeekStart();
      if(AccountActionsAllowed() && DailyStop(start) && InpPauseBotsAtStop)
      {
         PauseAtStop("HZ_cmd.txt", "HZ_status.json", "PG");
         PauseAtStop("XAU_SAR_cmd.txt", "XAU_SAR_status.json", "PS");
      }
      if(AccountActionsAllowed()) WeeklyStop(week);
      if(Online()) Sync(start, week); else g_note = "MT5 is offline";
      Comment("Hazway bridge  |  ", IsDemo() ? "DEMO" : "REAL", Hedging() ? "" : " NETTING (orders refused)", AccountActionsAllowed() ? "" : " REPORTING ONLY", "  |  ", g_note, "\nToday ", start > 0 ? DoubleToString(Eq() - start, 2) : "?", " ", AccountInfoString(ACCOUNT_CURRENCY),
              StopLatched() ? "  |  DAILY STOP" : "", WeekLatched() ? "  |  WEEKLY STOP" : "", "  |  scanner trades open: ", OpenIdeas());
   }
   g_busy = false;
}

void Sync(const double dayStart, const double weekStart)
{
   char data[], reply[]; string replyHeaders;
   int delivered = ArraySize(g_results), acked = ArraySize(g_acks);
   int n = StringToCharArray(Report(dayStart, weekStart), data, 0, WHOLE_ARRAY, CP_UTF8);
   if(n > 0) ArrayResize(data, n - 1);                               // drop the end-of-string byte
   ResetLastError();
   int code = WebRequest("POST", InpServer + "/api/scanner/mt5/sync", "Content-Type: application/json\r\nX-Hazway-MT5: " + InpKey + "\r\n", 5000, data, reply, replyHeaders);
   if(code == -1) { int e = GetLastError(); g_note = (e == 4014) ? "BLOCKED: allow " + InpServer + " in Tools > Options > Expert Advisors" : "no connection (error " + (string)e + ")"; return; }
   if(code != 200) { g_note = (code == 401) ? "wrong key" : (code == 503 ? "key not set on the server" : "server answered " + (string)code); return; }
   string left[]; int keep = ArraySize(g_results) - delivered;
   ArrayResize(left, MathMax(0, keep));
   for(int i = 0; i < keep; i++) left[i] = g_results[delivered + i];
   ArrayResize(g_results, MathMax(0, keep));
   for(int i = 0; i < keep; i++) g_results[i] = left[i];
   if(ArraySize(g_acks) == acked) ArrayResize(g_acks, 0);
   g_dealAt = g_dealNext;                                            // only once the server has them
   g_note = "connected";

   string lines[]; int m = StringSplit(CharArrayToString(reply, 0, WHOLE_ARRAY, CP_UTF8), '\n', lines);
   if(m < 1 || StringFind(lines[0], "OK|1") != 0) { g_note = "unexpected answer from the server"; return; }
   for(int i = 1; i < m; i++)
   {
      string f[]; int k = StringSplit(lines[i], '|', f);
      if(k >= 2 && (f[0] == "WATCH" || f[0] == "NAME")) Watch(f[1], k >= 3 ? f[2] : "", f[0] == "WATCH");
      else if(k >= 12 && f[0] == "ORDER") PlaceOrder(f, dayStart, weekStart);
      else if(k >= 4 && f[0] == "CMD") RunCommand(f[1], f[2], f[3]);
   }
}
//+------------------------------------------------------------------+
