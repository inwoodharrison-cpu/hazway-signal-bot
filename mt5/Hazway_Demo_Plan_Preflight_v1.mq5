// Standalone MT5 DEMO volume preflight. Not an Expert Advisor or bridge.
// Compile manually in MetaEditor when the demo terminal is available.
// Supplied specs are a snapshot from the broker's symbol specification.
// No account risk sizing, orders, trade functions, network or file writes.
#property strict
#property script_show_inputs
#property version "1.00"
#property description "DEMO only: exact hypothetical plan volume grid check (no execution)"

#define HZPF_VERSION "mt5-demo-volume-preflight-v1"
#define HZPF_SCALE 100000000
#define HZPF_MAX_WHOLE 1000000
#define HZPF_MAX_LEGS 8

input string InpHypotheticalTotal = "";  // Already specified total, decimal text (not calculated here)
input string InpBrokerMin = "";          // Actual broker-symbol volume minimum
input string InpBrokerMax = "";          // Actual broker-symbol volume maximum
input string InpBrokerStep = "";         // Actual broker-symbol volume step
input string InpLegKinds = "";           // Ordered target/runner tokens, comma separated
input string InpLegFractions = "";       // Exact ordered decimal fractions, comma separated

// Unsigned decimal text, at most eight fractional digits. No double conversion.
bool ParseUnits(const string value, long &units)
{
   units=0;
   int len=StringLen(value), wd=0, fd=0;
   long whole=0, frac=0;
   bool dot=false;
   if(len<1 || len>16) return false;
   for(int i=0;i<len;i++)
   {
      ushort ch=StringGetCharacter(value,i);
      if(ch==46)
      {
         if(dot || wd==0) return false;
         dot=true;
         continue;
      }
      if(ch<48 || ch>57) return false;
      long digit=(long)(ch-48);
      if(!dot)
      {
         if(whole>(HZPF_MAX_WHOLE-digit)/10) return false;
         whole=whole*10+digit;
         wd++;
      }
      else
      {
         if(fd>=8) return false;
         frac=frac*10+digit;
         fd++;
      }
   }
   if(wd==0 || (dot && fd==0)) return false;
   while(fd<8) { frac*=10; fd++; }
   if(whole==HZPF_MAX_WHOLE && frac!=0) return false;
   units=whole*(long)HZPF_SCALE+frac;
   return true;
}

long Gcd(long a, long b)
{
   while(b!=0)
   {
      long remainder=a%b;
      a=b; b=remainder;
   }
   return a;
}

string FormatUnits(const long units)
{
   string frac=(string)(units%HZPF_SCALE);
   while(StringLen(frac)<8) frac="0"+frac;
   return (string)(units/HZPF_SCALE)+"."+frac;
}

// No partial output is accepted on rejection. Legs are in existing plan order.
// A runner can only be the last leg. It remains a runner, not a finite target.
string Allocate(const string total_text,const string min_text,const string max_text,const string step_text,
                string &kinds[],string &fractions[],long &volumes[],long &leg_steps[])
{
   ArrayResize(volumes,0);ArrayResize(leg_steps,0);
   long total=0,vmin=0,vmax=0,step=0;
   if(!ParseUnits(total_text,total) || !ParseUnits(min_text,vmin) ||
      !ParseUnits(max_text,vmax) || !ParseUnits(step_text,step) ||
      total<=0 || vmin<=0 || vmax<=0 || step<=0) return "invalid_specs_or_total";
   if(vmin>vmax || vmin%step!=0 || vmax%step!=0) return "invalid_spec_grid";
   if(total<vmin || total>vmax || total%step!=0) return "outside_total_grid";
   int n=ArraySize(kinds);
   if(n<1 || n>HZPF_MAX_LEGS || ArraySize(fractions)!=n) return "invalid_legs";
   long f[HZPF_MAX_LEGS],sum=0;
   for(int i=0;i<n;i++)
   {
      if((kinds[i]!="target" && kinds[i]!="runner") || (kinds[i]=="runner" && i!=n-1))
         return "invalid_legs";
      if(!ParseUnits(fractions[i],f[i]) || f[i]<=0 || f[i]>HZPF_SCALE)
         return "invalid_legs";
      sum+=f[i];
   }
   if(sum!=HZPF_SCALE) return "fraction_sum_not_one";
   long steps=total/step, v[HZPF_MAX_LEGS], ns[HZPF_MAX_LEGS], allocated=0;
   for(int i=0;i<n;i++)
   {
      // Reduce ratio before multiplication; exact divisibility, no rounding.
      // Because 0 < f[i]/scale <= 1, products do not exceed total.
      long common=Gcd(f[i],HZPF_SCALE);
      long den=HZPF_SCALE/common, num=f[i]/common;
      if(steps%den!=0) return "fraction_not_representable";
      ns[i]=(steps/den)*num;
      v[i]=ns[i]*step;
      if(v[i]<vmin || v[i]>vmax || v[i]%step!=0) return "leg_outside_grid";
      allocated+=ns[i];
   }
   if(allocated!=steps) return "fraction_not_representable";
   if(ArrayResize(volumes,n)!=n || ArrayResize(leg_steps,n)!=n)
   {
      ArrayResize(volumes,0);ArrayResize(leg_steps,0);
      return "unavailable";
   }
   for(int i=0;i<n;i++) { volumes[i]=v[i]; leg_steps[i]=ns[i]; }
   return "volume_only_representable";
}

// Bound and check the text syntax before StringSplit allocates anything.
bool SplitInput(const string raw,string &parts[])
{
   int n=StringLen(raw);
   if(n<1 || n>HZPF_MAX_LEGS*17 || StringGetCharacter(raw,0)==44 ||
      StringGetCharacter(raw,n-1)==44 || StringFind(raw,",,")>=0) return false;
   int count=StringSplit(raw,(ushort)44,parts);
   return count>0 && count<=HZPF_MAX_LEGS && ArraySize(parts)==count;
}

void OnStart()
{
   // Hard DEMO guard: no opt-in switch, and no real-account operation.
   if(AccountInfoInteger(ACCOUNT_TRADE_MODE)!=ACCOUNT_TRADE_MODE_DEMO)
   {
      Print(HZPF_VERSION,": refused: DEMO account required.");
      return;
   }
   string kinds[],fractions[];
   if(!SplitInput(InpLegKinds,kinds) || !SplitInput(InpLegFractions,fractions))
   {
      Print(HZPF_VERSION,": invalid_legs; explicit complete CSV tokens required; no execution.");
      return;
   }
   long vols[],steps[];
   string result=Allocate(InpHypotheticalTotal,InpBrokerMin,InpBrokerMax,InpBrokerStep,kinds,fractions,vols,steps);
   Print(HZPF_VERSION,": ",result,"; supplied-volume arithmetic only; no execution.");
   if(result!="volume_only_representable") return;
   for(int i=0;i<ArraySize(vols);i++)
      Print("Leg ",i+1,": ",kinds[i]," fraction ",fractions[i],"; exact steps ",steps[i],
            "; hypothetical volume ",FormatUnits(vols[i]));
   Print("Target values, broker specs, margin, entry, stops, fills, break-even, deadline and trailing are not verified here. No order or strategy activation.");
}
