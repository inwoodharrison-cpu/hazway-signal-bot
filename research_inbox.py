"""Authenticated research receipts are claims, not independent trading validation."""
import datetime as dt
import hashlib
import json
import math

MAX_BODY = 64 * 1024
UNVERIFIED = "Unverified — research only"
FIELDS = ("date_tested", "strategy", "settings", "source", "market",
          "sharpe_is", "sharpe_oos", "return_oos", "maxdd_oos", "trades", "verdict")


def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS research_receipts(
        fingerprint TEXT PRIMARY KEY, research_id INTEGER UNIQUE,
        received_at TEXT NOT NULL, claimed_verdict TEXT)""")


def _text(value, name, limit, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError("invalid " + name)
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ValueError("invalid " + name) from None
    return value.strip()


def _number(value, name):
    if value is None:
        return None
    if type(value) not in (int, float, str):
        raise ValueError("invalid " + name)
    try:
        n = float(value)
    except (ValueError, OverflowError):
        raise ValueError("invalid " + name) from None
    if not math.isfinite(n):
        raise ValueError("invalid " + name)
    return n


def normalize(payload, today):
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object")
    date = payload.get("date_tested")
    if date is not None:
        date = _text(date, "date_tested", 10, True)
        try:
            d = dt.date.fromisoformat(date)
        except ValueError:
            raise ValueError("invalid date_tested") from None
        if d.isoformat() != date or d > today:
            raise ValueError("invalid date_tested")
    settings = payload.get("settings")
    if isinstance(settings, (dict, list)):
        settings = json.dumps(settings, sort_keys=True, separators=(",", ":"), allow_nan=False)
    settings = _text(settings, "settings", 16_384)
    trades = _number(payload.get("trades"), "trades")
    if trades is not None and (trades < 0 or trades > 2_147_483_647 or not trades.is_integer()):
        raise ValueError("invalid trades")
    return dict(date_tested=date, strategy=_text(payload.get("strategy"), "strategy", 200, True),
                settings=settings, source=_text(payload.get("source"), "source", 500, True),
                market=_text(payload.get("market_when_tested"), "market_when_tested", 100, True),
                sharpe_is=_number(payload.get("sharpe_2015_20"), "sharpe_2015_20"),
                sharpe_oos=_number(payload.get("sharpe_2021_25"), "sharpe_2021_25"),
                return_oos=_number(payload.get("return_yr_2021_25"), "return_yr_2021_25"),
                maxdd_oos=_number(payload.get("worst_drop_2021_25"), "worst_drop_2021_25"),
                trades=int(trades) if trades is not None else None,
                verdict=_text(payload.get("verdict"), "verdict", 500))


def store(con, claim, received):
    """Insert atomically in the caller's transaction; exact repeated claims are idempotent."""
    canonical=json.dumps(claim, sort_keys=True, separators=(",", ":"), allow_nan=False)
    fingerprint=hashlib.sha256(canonical.encode()).hexdigest()
    receipt=con.execute("INSERT OR IGNORE INTO research_receipts(fingerprint,received_at,claimed_verdict) VALUES(?,?,?)",
                        (fingerprint, received.isoformat(), claim["verdict"]))
    if not receipt.rowcount:
        existing=con.execute("SELECT research_id FROM research_receipts WHERE fingerprint=?", (fingerprint,)).fetchone()
        return existing[0], True
    record={**claim, "date_tested":claim["date_tested"] or received.date().isoformat(), "verdict":UNVERIFIED}
    row=con.execute("""INSERT INTO research(date_tested,strategy,settings,source,market,sharpe_is,sharpe_oos,return_oos,maxdd_oos,trades,verdict)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?)""", tuple(record[k] for k in FIELDS))
    con.execute("UPDATE research_receipts SET research_id=? WHERE fingerprint=?", (row.lastrowid,fingerprint))
    return row.lastrowid, False


def recent(con, n):
    rows=[]
    for r in con.execute("""SELECT r.*,rr.received_at,rr.claimed_verdict,rr.fingerprint
                            FROM research r LEFT JOIN research_receipts rr ON rr.research_id=r.id
                            ORDER BY r.id DESC LIMIT ?""", (n,)):
        row=dict(r)
        # Keep legacy submitted values visible, but do not present their labels as verified.
        if row["fingerprint"] is None:
            row["claimed_verdict"]=row["verdict"]
            row["validation_state"]="legacy_unverified"
        else:
            row["validation_state"]="unverified"
        row["verdict"]=UNVERIFIED
        rows.append(row)
    return rows
