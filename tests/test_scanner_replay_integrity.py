import datetime as dt
import gzip
import json
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from scanner import book, replay, universe

T=1800000000
def ohlc(o,h,l,c): return dict(zip("ohlc",map(str,(o,h,l,c))))
def candle(t=T,complete=True):
    return {"complete":complete,"time":dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat(),"volume":20,
            "mid":ohlc(2000,2002,1999,2001),"bid":ohlc(1999.8,2001.8,1998.8,2000.8),
            "ask":ohlc(2000.2,2002.2,1999.2,2001.2)}
def market():
    m=universe.Market("XAUUSD","METALS","oanda","XAU_USD","Gold",("USD",))
    rows, sides=replay.candles({"candles":[candle(),candle(T+300)]})
    m.bars={5:rows};m.execution={5:sides}
    return m

class Integrity(unittest.TestCase):
    def test_native_mid_and_price_sides(self):
        x=candle();x["mid"]["h"]="2001.9"
        rows,sides=replay.candles({"candles":[x,candle(T+300,False),x]})
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0][2],2001.9)
        self.assertEqual(sides[T][0][4],2000.8)
    def test_invalid_and_missing_sides_rejected(self):
        x=candle();x["ask"]["c"]="2000"
        y=candle(T+300);y.pop("mid")
        z=candle(T+600);z["mid"]["l"]="3000"
        self.assertEqual(replay.candles({"candles":[x,y,z]}),([],{}))
    def test_conflicting_executable_duplicates_are_a_gap_in_either_order(self):
        x=candle(); y=candle(); y["bid"]["l"]="1997.0"
        for pair in ([x,y,x],[y,x,y]):
            self.assertEqual(replay.candles({"candles":pair}),([],{}))
        m=market(); m.bars[5],m.execution[5]=replay.candles({"candles":[x,y,candle(T+300)]})
        self.assertIsNone(replay.at(m,T+300,300).quote)
    def test_conflicting_page_cannot_resurrect_candle_and_bounds_apply(self):
        rows,sides,conflicts={}, {}, set()
        x=candle(); y=candle(); y["mid"]["h"]="2003"
        for page in ([x,candle(T+300)],[y,candle(T+150),candle(T+600)],[x]):
            replay.merge_candles(rows,sides,conflicts,{"candles":page},step=300,start=T,end=T+600)
        self.assertEqual(conflicts,{T})
        self.assertEqual(set(rows),{T+300})
        self.assertEqual(set(sides),{T+300})
    def test_close_boundary_no_stale_or_future(self):
        m=market()
        self.assertIsNone(replay.at(m,T+299,300).quote)
        r=replay.at(m,T+300,300)
        self.assertEqual(len(r.bars[5]),1)
        self.assertEqual(r.quote["bid"],2000.8)
        self.assertEqual(r.quote["ask"],2001.2)
        self.assertEqual(len(r.replay_bars["BUY"]),1)
        self.assertIsNone(replay.at(m,T+900,300).quote)
        self.assertIsNone(replay.at(m,T+301,300).quote)
    def test_executable_side_and_stop_first(self):
        m=replay.at(market(),T+300,300)
        t={"side":"BUY","entry":2000,"stop":1999,"target":2001,"opened":T,"last_bar":T,"spread":.4,"live_r":0}
        status,price,r,last,_=book.paper_market_step(t,m,m.quote,T+300)
        self.assertEqual((status,price,r,last),("STOP",1999,-1,T+300))
    def test_sell_uses_ask_not_bid(self):
        m=replay.at(market(),T+300,300)
        t={"side":"SELL","entry":2000,"stop":2002,"target":1998,"opened":T,"last_bar":T,"spread":.4,"live_r":0}
        status,price,*_=book.paper_market_step(t,m,m.quote,T+300)
        self.assertEqual((status,price),("STOP",2002))
    def test_gap_does_not_reprice_open_trade(self):
        with tempfile.TemporaryDirectory() as d:
            db=lambda:sqlite3.connect(d+"/test.db")
            book.init(db)
            with db() as con: con.execute("INSERT INTO scanner_paper(sym,status) VALUES('XAUUSD','OPEN')")
            self.assertEqual(replay.missing_open_prices(db,{"XAUUSD":replay.at(market(),T+900,300)}),["XAUUSD"])
    def test_legacy_cache_not_reported_as_current(self):
        with tempfile.TemporaryDirectory() as d:
            db=lambda:sqlite3.connect(d+"/test.db")
            book.init(db); desk=replay.Desk(SimpleNamespace(S=SimpleNamespace(db=db),gold_mode=True))
            day="2026-01-01"
            def put(data):
                with db() as c: c.execute("INSERT OR REPLACE INTO scanner_replays VALUES(?,?,?)",(day,T,gzip.compress(json.dumps(data).encode())))
            put({"total_r":5});self.assertIsNone(desk.saved(day))
            put({"version":"scanner-paper-replay-v2","gold_only":True});self.assertIsNone(desk.saved(day))
            put({"version":replay.VERSION,"gold_only":False});self.assertIsNone(desk.saved(day))
            put({"version":replay.VERSION,"gold_only":True});self.assertIsNotNone(desk.saved(day))
