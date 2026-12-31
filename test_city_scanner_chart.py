import unittest,struct
from city_scanner_chart import snapshot
from hazway_brand import APPS,png,svg,manifest,page

class CityChartTests(unittest.TestCase):
    def setUp(self):
        self.now=10005
        self.candle={"time":9600,"open":2600,"high":2602,"low":2599,"close":2601}
        self.cache={"provider":"oanda","source":"spot","c":[self.candle],"at":10000}
        self.quote={"provider":"oanda","status":"STREAMING","streaming":True,"price":2603,"timestamp":10003}
        self.form={"5":{"time":9900,"open":2601,"high":2604,"low":2600,"close":2603}}
    def chart(self,cache=None,quote=None,forming=None,private=True):
        return snapshot(cache or self.cache,quote or self.quote,forming or self.form,{"at":10000,"strategy_ms":100},self.now,private)
    def test_real_scanner_data(self):
        d=self.chart()
        self.assertEqual(d["candles"],[self.candle])
        self.assertEqual(d["quote"]["price"],2603)
        self.assertEqual(d["bars"],self.form)
        self.assertEqual(d["state"],"LIVE SCANNER FEED")
        self.assertEqual(d["scan_at"],10000)
    def test_wrong_source_and_stale(self):
        self.assertIsNone(self.chart(quote={**self.quote,"provider":"twelve_data"})["quote"])
        self.assertIsNone(self.chart(quote={**self.quote,"timestamp":9900})["quote"])
        self.assertIsNone(self.chart(cache={**self.cache,"at":9000})["quote"])
        self.assertFalse(self.chart(cache={**self.cache,"source":"futures_fallback"})["ok"])
        self.assertEqual(self.chart(forming={"5":{**self.form["5"],"time":10200}})["bars"],{})
    def test_private_feed(self):
        d=self.chart(private=False)
        self.assertFalse(d["ok"]);self.assertEqual(d["candles"],[]);self.assertIsNone(d["quote"])
        d=self.chart(cache={**self.cache,"provider":"oanda"},quote={**self.quote,"provider":"oanda"},private=True)
        self.assertTrue(d["ok"])
    def test_brand(self):
        for app in APPS:
            m=manifest(app)
            self.assertIn(app, m["icons"][0]["src"])
            if app!="scanner":       # the Trading Bot's icon is a picture of its 3D H and brain
                self.assertIn("<polyline",svg(app))
                self.assertIn("#D7BB80",svg(app))
            self.assertIn("/brand/"+app,page("<head></head>",app))
        self.assertEqual(len({svg(app) for app in APPS}),len(APPS))
        self.assertEqual(manifest("alerts")["id"],"/notifications/")
        self.assertEqual(manifest("alerts")["scope"],"/notifications/")
        self.assertEqual(manifest("scanner")["name"],"Hazway Trading Bot")
        self.assertEqual(manifest("scanner")["background_color"],"#0d181c")
        self.assertEqual(manifest("scanner")["theme_color"],"#0d181c")
        self.assertEqual(manifest("alerts")["theme_color"],"#101820")
        self.assertEqual(struct.unpack(">2I",png("scanner",512)[16:24]),(512,512))
        data=png("alerts",180)
        self.assertEqual(data[:8],b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">2I",data[16:24]),(180,180))

    def test_retained_chart_never_claims_live(self):
        from city_scanner_chart import snapshot
        d=snapshot(self.cache,{}, {},{},self.now+600,True,True)
        self.assertEqual(d["state"],"STALE SCANNER HISTORY")
        self.assertIsNone(d["quote"])
        self.assertTrue(d["ok"])
