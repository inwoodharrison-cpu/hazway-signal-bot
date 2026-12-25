"""Does the live bot call the same trades the Results backtest shows? Every bar since 2019, every strategy the backtest ever held:
the live signal code, seeing only the last 400 closed bars, against the backtest's calls.

    python tools/lab_match.py DATA [history_seed.json]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.dirname(HERE), HERE]
import numpy as np
import lab_history as LH
from scanner import lab as L, sources as SRC
from scanner.labrun import Lab

if __name__ == "__main__":
    D = sys.argv[1]; seed = json.load(open(sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(HERE), "scanner", "history_seed.json")))
    want = sorted({Lab.spec(p["id"]) for _, q in seed["plan"] for p in q}, key=str); t0 = LH.ts(2019, 1, 1); same = only_live = only_test = 0; off = []; miss = {}
    for f in sorted(os.listdir(D)):
        rows, sp, g = LH.load(os.path.join(D, f)); mine = [s for s in want if s[0] == g]
        if not mine: continue
        fr = L.frames(rows, sp, g)
        for tf in {s[3] for s in mine}:
            live = SRC.resample([(*r, 0.0) for r in rows], tf, 9e9) if tf > 60 else rows                       # the bars as the live feed builds them
            b, T = fr[tf], [r[0] for r in live]; X = np.asarray([r[:5] for r in live], float); at = {int(t): i for i, t in enumerate(T)}
            for s in [s for s in mine if s[3] == tf]:
                test = {int(b["t"][i]): int(v) for i, v in enumerate(L.signals(b, s[1], s[2], tf)) if v and not (s[5] == "long" and v < 0)}
                for t in b["t"][b["t"] >= t0]:
                    i = at.get(int(t))
                    if i is None or i < 399: continue
                    w = X[i - 399:i + 1]; q = dict(zip("tohlc", (w[:, 0].astype(np.int64), *(w[:, k].copy() for k in range(1, 5))))); q["atr"] = L.atr(q["h"], q["l"], q["c"])
                    v = L.live_signal(q, s); a, z = (1 if v["side"] == "BUY" else -1) if v else 0, test.get(int(t), 0)
                    if a and a == z:
                        same += 1; k = int(np.searchsorted(b["t"], t)); off.append(abs(v["risk"] / (L.EXITS[s[4]][0] * b["atr"][k]) - 1))
                    else: only_live += bool(a); only_test += bool(z); miss[L.name(s)] = miss.get(L.name(s), 0) + (a != z)
    print(f"{len(want)} strategies. Same call: {same}. Live only: {only_live}. Backtest only: {only_test}. Biggest difference in stop distance: {max(off) * 100:.3f}%", miss)
