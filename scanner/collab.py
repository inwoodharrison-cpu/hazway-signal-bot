"""Invite another trader to watch the scanner. The invitee can see signals and the risk panel.

Approve, reject, strategy switching, pause, auto and MT5 stay with the signed-in owner.
Invite codes and session tokens are stored as hashes. The raw code is shown once.
"""
import hashlib
import secrets
import time

COOKIE = "hazway_collab"
INVITE_TTL = 2 * 86400
SESSION_TTL = 14 * 86400


def _hash(value):
    return hashlib.sha256(str(value).encode()).hexdigest()


def init(db):
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS scanner_collab_invite(
            id INTEGER PRIMARY KEY AUTOINCREMENT, code_hash TEXT UNIQUE, label TEXT, created REAL, expires REAL, used REAL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS scanner_collab_session(
            id INTEGER PRIMARY KEY AUTOINCREMENT, token_hash TEXT UNIQUE, label TEXT, created REAL, expires REAL, revoked REAL)""")


def invite(db, label="", now=None):
    now = now or time.time()
    code = secrets.token_urlsafe(18)
    name = (str(label or "Trader").strip() or "Trader")[:40]
    with db() as con:
        con.execute("INSERT INTO scanner_collab_invite(code_hash,label,created,expires,used) VALUES(?,?,?,?,NULL)",
                    (_hash(code), name, now, now + INVITE_TTL))
        iid = con.execute("SELECT last_insert_rowid()").fetchone()[0]
    return {"id": iid, "code": code, "label": name, "expires": now + INVITE_TTL, "path": "/scanner/join"}


def accept(db, code, now=None):
    now = now or time.time()
    raw = str(code or "").strip()
    if len(raw) < 12 or len(raw) > 80: return None
    with db() as con:
        row = con.execute("SELECT id,label,expires,used FROM scanner_collab_invite WHERE code_hash=?", (_hash(raw),)).fetchone()
        if not row or row[3] or row[2] < now: return None
        con.execute("UPDATE scanner_collab_invite SET used=? WHERE id=?", (now, row[0]))
        token = secrets.token_urlsafe(24)
        con.execute("INSERT INTO scanner_collab_session(token_hash,label,created,expires,revoked) VALUES(?,?,?,?,NULL)",
                    (_hash(token), row[1], now, now + SESSION_TTL))
    return {"token": token, "label": row[1], "expires": now + SESSION_TTL}


def session_ok(db, token, now=None):
    now = now or time.time()
    raw = str(token or "")
    if len(raw) < 16 or len(raw) > 80: return None
    with db() as con:
        row = con.execute("SELECT id,label,expires,revoked FROM scanner_collab_session WHERE token_hash=?", (_hash(raw),)).fetchone()
    if not row or row[3] or row[2] < now: return None
    return {"id": row[0], "label": row[1]}


def revoke(db, sid, now=None):
    now = now or time.time()
    try: sid = int(sid)
    except (TypeError, ValueError): return False
    with db() as con:
        cur = con.execute("UPDATE scanner_collab_session SET revoked=? WHERE id=? AND revoked IS NULL", (now, sid))
        return cur.rowcount == 1


def listing(db, now=None):
    now = now or time.time()
    with db() as con:
        invites = [{"id": r[0], "label": r[1], "expires": r[2], "used": bool(r[3])}
                   for r in con.execute("SELECT id,label,expires,used FROM scanner_collab_invite WHERE expires>? ORDER BY id DESC LIMIT 20", (now,))]
        sessions = [{"id": r[0], "label": r[1], "expires": r[2]}
                    for r in con.execute("SELECT id,label,expires FROM scanner_collab_session WHERE revoked IS NULL AND expires>? ORDER BY id DESC LIMIT 20", (now,))]
    return {"invites": invites, "watching": sessions,
            "note": "A watcher can see live signals and the risk panel. Approve, reject and strategy switching stay with the owner."}


def role(owner, token, db, now=None):
    if owner: return "owner"
    if session_ok(db, token, now): return "collab"
    return "public"
