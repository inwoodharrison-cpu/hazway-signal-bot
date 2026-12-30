"""Pending flag must not become signal ID 1 or a published result."""
import json,sqlite3,unittest
import agents
import strategy_direct as SD

def cand(t=1800000000):
    return {"strat":"Gold","side":"BUY","tf":"5","time":t,"entry":2000,"sl":1992,"tp1":2016,"tp2":2024,"strategy_direct":{"verified":True}}

class Receipt(unittest.TestCase):
    def test_typed_return(self):
        self.assertEqual(agents.publication_receipt(True),{"state":"pending","signal_id":None})
        self.assertEqual(agents.publication_receipt(1),{"state":"published","signal_id":1})
        for r in (False,None,0,-1,"1"):
            self.assertEqual(agents.publication_receipt(r)["state"],"held_or_error")

    def test_pending_and_mismatched_case_cannot_mutate_unrelated_ledger(self):
        c=sqlite3.connect(":memory:");self.addCleanup(c.close)
        c.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY,raw TEXT)")
        SD.schema(c)
        correct=cand();other=cand(1800000300)
        raw=json.dumps(correct)
        c.execute("INSERT INTO signals VALUES(1,?)",(raw,))
        c.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",(SD.case_key(correct),1800000300,"{}",1))
        e={"votes":[],"decision":"SKIP","score":3,"score_parts":{"test":0}}
        for receipt in (agents.publication_receipt(True),agents.publication_receipt(False),{"state":"published","signal_id":True}):
            self.assertFalse(agents.attach_advisory_to_signal(c,correct,receipt,e))
            self.assertEqual(c.execute("SELECT raw FROM signals WHERE id=1").fetchone()[0],raw)
        self.assertFalse(agents.attach_advisory_to_signal(c,other,agents.publication_receipt(1),e))
        self.assertEqual(c.execute("SELECT raw FROM signals WHERE id=1").fetchone()[0],raw)
        # Even an inconsistent case pointer cannot write raw metadata to its wrong signal.
        c.execute("INSERT INTO strategy_direct_cases VALUES(?,?,?,?)",(SD.case_key(other),1800000600,"{}",1))
        self.assertFalse(agents.attach_advisory_to_signal(c,other,agents.publication_receipt(1),e))
        self.assertTrue(agents.attach_advisory_to_signal(c,correct,agents.publication_receipt(1),e))
        updated=json.loads(c.execute("SELECT raw FROM signals WHERE id=1").fetchone()[0])
        self.assertEqual(updated["research_score"],3)
        self.assertEqual(updated["strategy_direct"]["optional"],{"test":0})
        self.assertEqual(updated["entry"],correct["entry"])
        self.assertEqual(updated["council"]["verdict"],"SKIP")
if __name__=="__main__":unittest.main()
