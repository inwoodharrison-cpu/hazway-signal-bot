import ast, datetime as dt, json, os, pathlib, sqlite3, tempfile, unittest
from pathlib import Path


class Reset(unittest.TestCase):
    def test_archives_then_clears_once(self):
        tree = ast.parse((pathlib.Path(__file__).parents[1] / "server.py").read_text())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "reset_paper_ledger_once")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.db")
            with sqlite3.connect(path) as con:
                con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY, status TEXT)")
                con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY, v TEXT)")
                con.executemany("INSERT INTO signals(status) VALUES(?)", [("SL",)] * 3)
                con.execute("INSERT INTO settings VALUES('dropped','{}')")
            ns = dict(dt=dt, json=json, os=os, sqlite3=sqlite3, Path=Path, DB_PATH=path,
                      db=lambda: sqlite3.connect(path), LEDGER_RESET_KEY="k", LEDGER_RESET_AT=None)
            exec(compile(ast.Module([fn], []), "server.py", "exec"), ns)
            ns["reset_paper_ledger_once"]()
            con = sqlite3.connect(path)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM signals").fetchone()[0], 0)
            self.assertIsNone(con.execute("SELECT v FROM settings WHERE k='dropped'").fetchone())
            backup = next(Path(d, "backups").glob("*.sqlite"))
            self.assertEqual(sqlite3.connect(backup).execute("SELECT COUNT(*) FROM signals").fetchone()[0], 3)
            con.execute("INSERT INTO signals(status) VALUES('TP2')"); con.commit()
            ns["reset_paper_ledger_once"]()
            self.assertEqual(con.execute("SELECT COUNT(*) FROM signals").fetchone()[0], 1)
