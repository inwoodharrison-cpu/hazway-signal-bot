"""playbook.py must give the same answers as quant/playbook.js on the same candles."""
import json, os, random, shutil, subprocess, tempfile, unittest
import playbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = r"""
const Pb = require(process.argv[2]); const fs = require('fs');
const cases = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const out = cases.map(c => { const a = Pb.analyse(c.d, c.tf, { mode: c.mode, zones: [], dg: 2, sym: 'XAUUSD', now: c.d.t[c.d.t.length - 1] });
  return { state: a.state, side: a.side || null, trigger: a.trigger || null, alert: !!a.alert, plan: a.plan ? [a.plan.entry, a.plan.stop, a.plan.tp1, a.plan.tp2] : null }; });
fs.writeFileSync(process.argv[4], JSON.stringify(out));
"""

def candles(seed, n=900, step=3600):
    r = random.Random(seed); t0 = 1_600_000_000 - 1_600_000_000 % step; p = 1800 + r.random() * 800; drift = 0
    d = {k: [] for k in "tohlc"}
    for i in range(n):
        if i % 120 == 0: drift = r.uniform(-.25, .25)
        o = p; ret = drift + r.gauss(0, 3.2); c = o + ret
        h = max(o, c) + abs(r.gauss(0, 2)); l = min(o, c) - abs(r.gauss(0, 2))
        for k, v in zip("tohlc", (t0 + i * step, o, h, l, c)): d[k].append(v)
        p = c
    return d

class Parity(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_same_as_js(self):
        cases = []
        for seed in range(6):
            full = candles(seed)
            for end in range(300, 900, 7):
                cases.append(dict(mode="swing", tf=60, d={k: v[:end] for k, v in full.items()}))
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in (("run.js", JS),):
                open(os.path.join(tmp, name), "w").write(text)
            json.dump(cases, open(os.path.join(tmp, "in.json"), "w"))
            subprocess.run(["node", os.path.join(tmp, "run.js"), os.path.join(ROOT, "quant", "playbook.js"), os.path.join(tmp, "in.json"), os.path.join(tmp, "out.json")], check=True)
            js = json.load(open(os.path.join(tmp, "out.json")))
        fired = 0
        for c, j in zip(cases, js):
            py = playbook.analyse(c["d"], 60, "swing")
            got = dict(state=py["state"], side=py["side"], trigger=py["trigger"], alert=py["alert"])
            self.assertEqual(got, {k: j[k] for k in got}, f"len {len(c['d']['c'])}")
            if j["plan"]:
                for a, b in zip([py["plan"][k] for k in ("entry", "stop", "tp1", "tp2")], j["plan"]):
                    self.assertAlmostEqual(a, b, places=6)
            fired += j["state"] != "WAIT"
        self.assertGreater(fired, 5, "the cases never produce a setup, so the test proves nothing")

if __name__ == "__main__":
    unittest.main()
