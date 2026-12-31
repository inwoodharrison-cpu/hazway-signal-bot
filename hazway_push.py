"""Independent Web Push channel. Never sends orders or publishes stale entries."""
import asyncio,base64,hashlib,json,secrets,time
from urllib.parse import urlsplit
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization

def b64(x): return base64.urlsafe_b64encode(x).decode().rstrip("=")
def unb64(x): return base64.urlsafe_b64decode(x+"="*((-len(x))%4))
def init(db):
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS hazway_push_devices(id TEXT PRIMARY KEY,subscription TEXT NOT NULL,created REAL NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS hazway_push_delivery(event TEXT NOT NULL,device TEXT NOT NULL,receipt TEXT NOT NULL,state TEXT NOT NULL,created REAL NOT NULL,updated REAL NOT NULL,PRIMARY KEY(event,device))")
        con.execute("CREATE TABLE IF NOT EXISTS hazway_push_key(id INTEGER PRIMARY KEY CHECK(id=1),private TEXT NOT NULL,public TEXT NOT NULL)")
        if not con.execute("SELECT 1 FROM hazway_push_key WHERE id=1").fetchone():
            key=ec.generate_private_key(ec.SECP256R1())
            der=key.private_bytes(serialization.Encoding.DER,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
            pub=key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
            con.execute("INSERT OR IGNORE INTO hazway_push_key VALUES(1,?,?)",(b64(der),b64(pub)))
def keys(db):
    with db() as con:
        row=con.execute("SELECT private,public FROM hazway_push_key WHERE id=1").fetchone()
    return tuple(row)
def valid_subscription(s):
    try:
        url=s["endpoint"]; u=urlsplit(url); host=u.hostname or ""
        allowed=host.endswith(".push.apple.com") or host=="fcm.googleapis.com" or host=="updates.push.services.mozilla.com"
        if not (u.scheme=="https" and allowed and u.port in (None,443) and not u.username and not u.password and not u.fragment and len(url)<=2000):
            return False
        k=s["keys"]
        return len(unb64(k["auth"]))==16 and len(unb64(k["p256dh"]))==65 and unb64(k["p256dh"])[0]==4
    except Exception: return False
def register(db,s):
    if not valid_subscription(s): raise ValueError("Invalid push subscription")
    device=hashlib.sha256(s["endpoint"].encode()).hexdigest()
    clean={"endpoint":s["endpoint"],"keys":{"auth":s["keys"]["auth"],"p256dh":s["keys"]["p256dh"]}}
    with db() as con:
        con.execute("INSERT INTO hazway_push_devices VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET subscription=excluded.subscription",(device,json.dumps(clean),time.time()))
    return device
def remove(db,device):
    with db() as con: con.execute("DELETE FROM hazway_push_devices WHERE id=?",(device,))
def status(db):
    with db() as con:
        count=con.execute("SELECT count(*) FROM hazway_push_devices").fetchone()[0]
        rows=con.execute("SELECT state,count(*) FROM hazway_push_delivery WHERE created>? GROUP BY state",(time.time()-86400,)).fetchall()
    return {"subscribed_devices":count,"delivery_last_24h":dict(rows),"scope":"accepted by push service is not proof of phone display; device receipt reports service-worker display and whether alert was delayed; older clients may not report timing"}
def device_status(db,device):
    """Owner UI can verify this device, never expose the subscription endpoint or keys."""
    if not isinstance(device,str) or len(device)!=64 or any(c not in "0123456789abcdef" for c in device):
        return {"registered":False,"last_test":None}
    with db() as con:
        registered=bool(con.execute("SELECT 1 FROM hazway_push_devices WHERE id=?",(device,)).fetchone())
        row=con.execute("SELECT event,state,updated FROM hazway_push_delivery WHERE device=? AND event LIKE 'test:%' ORDER BY created DESC LIMIT 1",(device,)).fetchone()
    return {"registered":registered,"last_test":{"event":row[0],"state":row[1],"updated":row[2]} if row else None}

def receipt(db,token,expired=None):
    if not isinstance(token,str) or len(token)!=43:return False
    stamp=time.time()
    state=("device receipt: delayed" if expired is True else "device receipt" if expired is False else "device receipt: timing unverified")
    with db() as con:
        # First device receipt is idempotent; repeated receipts do not rewrite
        # the timing or convert a delayed alert into a fresh notification.
        row=con.execute("SELECT state FROM hazway_push_delivery WHERE receipt=? AND created>?",(token,stamp-86400)).fetchone()
        if not row:return False
        if str(row[0]).startswith("device receipt"):return True
        return bool(con.execute("UPDATE hazway_push_delivery SET state=?,updated=? WHERE receipt=? AND created>? AND state NOT LIKE 'device receipt%'",(state,stamp,token,stamp-86400)).rowcount)
async def publish(db,event,title,body,preflight=None,device=None,ttl=60):
    from pywebpush import webpush,WebPushException
    import requests
    key,_=keys(db)
    with db() as con:
        rows=con.execute("SELECT id,subscription FROM hazway_push_devices"+(" WHERE id=?" if device else ""),(device,) if device else ()).fetchall()
    async def send(row):
        did,sub=row; token=secrets.token_urlsafe(32); stamp=time.time()
        with db() as con:
            claimed=con.execute("INSERT OR IGNORE INTO hazway_push_delivery VALUES(?,?,?,?,?,?)",(event,did,token,"sending",stamp,stamp)).rowcount
        if not claimed: return "duplicate prevented"
        deadline=stamp+ttl
        payload=json.dumps({"title":title,"body":body,"tag":event,"receipt":token,"expires":int(deadline)})
        class EntryHeld(Exception):pass
        class DeliveryExpired(Exception):pass
        def transport():
            # Execution here, not before thread scheduling. A busy executor
            # cannot send a now-invalid paper call or restart its original TTL.
            remaining=deadline-time.time()
            if remaining<=0:raise DeliveryExpired()
            try:
                if preflight:preflight()
            except Exception as exc:raise EntryHeld() from exc
            remaining=deadline-time.time()
            if remaining<=0:raise DeliveryExpired()
            return webpush(subscription_info=json.loads(sub),data=payload,
                vapid_private_key=key,vapid_claims={"sub":"https://hazway-signal-bot-production.up.railway.app"},
                ttl=max(1,int(remaining)),headers={"Urgency":"high"},timeout=min(5,max(.1,remaining)))
        state="failed or uncertain"
        for attempt in range(3):
            try:
                await asyncio.to_thread(transport)
                state="push service accepted";break
            except EntryHeld:
                state="held: entry no longer valid";break
            except DeliveryExpired:
                state="expired before delivery";break
            except WebPushException as exc:
                code=getattr(exc.response,"status_code",None)
                if code in (404,410):
                    remove(db,did); state="subscription expired"; break
                if code in (429,503) and attempt<2:
                    await asyncio.sleep(.5*(attempt+1)); continue
                state="push HTTP "+str(code); break
            except requests.exceptions.ConnectTimeout:
                if attempt<2: await asyncio.sleep(.5*(attempt+1)); continue
                state="connection failed"; break
            except Exception as exc:
                state="failed or uncertain: "+type(exc).__name__; break
        with db() as con:
            con.execute("UPDATE hazway_push_delivery SET state=?,updated=? WHERE event=? AND device=? AND state NOT LIKE 'device receipt%'",(state,time.time(),event,did))
        return state
    results=await asyncio.gather(*(send(row) for row in rows))
    summary={"event":event,"devices":len(rows),"results":results}
    print("HAZWAY_PUSH_DELIVERY",json.dumps(summary),flush=True)
    return summary
