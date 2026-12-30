"""Desktop replay is a current-configuration what-if, not historical evidence."""
import datetime as dt
import unittest
from unittest.mock import patch, AsyncMock

import replay as RP

DAY="2026-12-15"
START=int(dt.datetime.fromisoformat(DAY).replace(tzinfo=dt.timezone.utc).timestamp())+12*3600
NOW=START+2*86400

def bar(t,px=2000,**extra):
    return dict(time=t,open=px,high=px+1,low=px-1,close=px,**extra)

class ClosedReplay(unittest.TestCase):
    def test_closed_sorted_no_future_or_conflict(self):
        c=RP.closed_bars([bar(START+300),bar(START),bar(START),bar(START+600,complete=False),
            bar(START+900),bar(START+900,2100),bar(START+1200),bar(START+1)],300,START+1200)
        self.assertEqual([x["time"] for x in c],[START,START+300])

    def test_unknown_fill_path_not_counted_as_win(self):
        name="fixture"
        sig={"side":"BUY","entry":2000,"sl":1994,"tp1":2006,"tp2":2012,"time":START,"risk_pips":60}
        c=[bar(START),bar(START+300),bar(START+900,2013)]
        with patch.object(RP.SG,"ALL",{name:(None,{},5)}),patch.object(RP.SG,"session_of",return_value="ASIA"), \
             patch.object(RP.SG,"signals",return_value=[sig]),patch("council.collect",return_value=[]), \
             patch("council.regime",return_value={}),patch("council.decide",return_value={"verdict":"TAKE","support":100,"risk_pct":1,"headline":"fixture"}), \
             patch("strong_policy.strong_review",return_value={"approved":True}):
            r=RP.run(c,DAY,{"ASIA":[name]},{},lambda *a:(9,{}),zones=False)
        self.assertEqual(r["calls"][0]["result"],"DATA_GAP")
        self.assertIsNone(r["calls"][0]["R"])
        self.assertEqual(r["summary"]["closed"],0)

class DesktopCache(unittest.IsolatedAsyncioTestCase):
    async def test_cache_uses_zones_and_actual_snapshot_not_date_only(self):
        import server as S
        st={"by_session":{"ASIA":["fixture"]},"entry_mode":{},"min_score":8,"leaderboard":{"rows":[{"strategy":"fixture","score":2}]},"agent_accuracy":{"a":1}}
        vals=[bar(START),bar(START+300),bar(START+600,complete=False),bar(START+86400)]
        vault=[True]; captures=[]
        def run(c,day,by_session,entry_mode,score,min_score,max_sl,daily_above,rows,v,accuracy,zones):
            captures.append((len(c),zones,by_session.copy(),v("fixture"),accuracy.copy()))
            return {"ok":True,"summary":{"calls":len(captures)}}
        with patch.object(S,"REPLAY_CACHE",{}),patch.object(S._time,"time",return_value=NOW) as clock, \
             patch.object(S,"_replay_candles",new=AsyncMock(return_value=vals)),patch.object(S,"_replay_daily_bias",new=AsyncMock(return_value=True)), \
             patch.object(RP,"available_days",return_value=[DAY]),patch.object(RP,"run",side_effect=run), \
             patch.object(S.agents,"get_settings",side_effect=lambda _:st),patch.object(S.agents,"vault_ok",side_effect=lambda _:vault[0]):
            a=await S._replay_one(DAY,True)
            a["summary"]["calls"]=1000
            same=await S._replay_one(DAY,True)
            self.assertEqual(same["summary"]["calls"],1)
            self.assertFalse(same["provenance"]["independent_validation"])
            b=await S._replay_one(DAY,False)
            self.assertFalse(b["provenance"]["zones"])
            self.assertEqual(captures[:2],[(2,True,{"ASIA":["fixture"]},True,{"a":1}),(2,False,{"ASIA":["fixture"]},True,{"a":1})])
            st["agent_accuracy"]["a"]=2
            await S._replay_one(DAY,False)
            vault[0]=False
            await S._replay_one(DAY,False)
            vals[0]["close"]=2000.5
            await S._replay_one(DAY,False)
            self.assertEqual(len(captures),5)
            self.assertEqual(captures[-1][3],False)
            for i in range(20):
                st["min_score"]=i
                await S._replay_one(DAY,True)
            self.assertLessEqual(len(S.REPLAY_CACHE["results"]),S.REPLAY_RESULT_LIMIT)
            clock.return_value=NOW+S.REPLAY_CACHE_TTL+1
            count=len(captures)
            await S._replay_one(DAY,True)
            self.assertEqual(len(captures),count+1)

    async def test_future_day_refused_without_loading_data(self):
        import server as S
        with patch.object(S._time,"time",return_value=NOW),patch.object(S,"_replay_candles",new=AsyncMock()) as load:
            result=await S._replay_one("2026-12-17")
        self.assertFalse(result["ok"])
        self.assertIn("completed historical",result["error"])
        load.assert_not_called()

    async def test_historical_daily_bias_uses_only_full_daily_bars(self):
        import server as S
        import feeds
        d0=int(dt.datetime.fromisoformat(DAY).replace(tzinfo=dt.timezone.utc).timestamp())
        rows=[bar(d0-i*86400,2000) for i in range(200,0,-1)]
        rows.append(bar(d0,4000))
        rows.append(bar(d0+86400,5000,complete=False))
        with patch.object(S,"REPLAY_CACHE",{}),patch.object(S._time,"time",return_value=NOW),patch.object(feeds,"_bars",return_value=rows) as feed:
            self.assertFalse(await S._replay_daily_bias(d0))
            self.assertFalse(await S._replay_daily_bias(d0))
            feed.assert_called_once()
            self.assertEqual(feed.call_args.args[0],1440)

    async def test_range_is_bounded_before_allocating_days(self):
        import server as S
        from types import SimpleNamespace
        result={"ok":True,"summary":{"calls":0,"closed":0,"wins":0,"R":0},"calls":[]}
        with patch.object(S,"_owner_prices"),patch.object(S,"_replay_one",new=AsyncMock(return_value=result)) as run:
            response=await S.replay_range(SimpleNamespace(),"0001-01-01","9999-12-31")
            self.assertEqual(len(response["days"]),31)
            self.assertEqual(run.await_count,31)
            self.assertFalse(response["provenance"]["independent_validation"])
