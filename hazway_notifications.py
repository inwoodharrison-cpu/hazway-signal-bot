"""Owner-only notification setup, with a capability receipt from the device."""
import asyncio,json,time,secrets,base64,struct,zlib
from fastapi import Request,HTTPException
from fastapi.responses import HTMLResponse,JSONResponse,Response
import hazway_push as P
import hazway_brand as Brand

PAGE="""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="theme-color" content="#101923"><link rel="manifest" href="/notifications/manifest.json?v=3"><link rel="apple-touch-icon" sizes="180x180" href="/brand/alerts/180.png?v=3"><link rel="icon" href="/brand/alerts/icon.svg?v=3" type="image/svg+xml"><title>Hazway Alerts</title><style>body{background:#101923;color:#e8f0f7;font:17px system-ui;max-width:440px;margin:auto;padding:24px}button,a{color:#98caff}button{display:block;width:100%;padding:14px;margin:12px 0;background:#203248;border:1px solid #597892;border-radius:8px;font:inherit}pre{white-space:pre-wrap;font:14px system-ui}p{line-height:1.5}</style></head><body><h1>Hazway Alerts</h1><p>On iPhone: open this page in Safari, tap Share, then Add to Home Screen. Open the new app and allow notifications.</p><p><a href="/notifications/sign-in">Sign in with your Hazway chart password</a></p><button id="enable">Enable phone notifications</button><button id="test">Send test notification</button><button id="disable">Disable this device</button><pre id="status">Ready to configure.</pre><a href="/city">Open Hazway City</a><script>
const out=document.querySelector('#status');
const tell=s=>out.textContent=s;
async function api(path,body){const r=await fetch('/notifications/'+path,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json','X-Hazway-Request':'1'},body:body===undefined?undefined:JSON.stringify(body),credentials:'same-origin',cache:'no-store'});if(!r.ok)throw new Error(r.status===401?'Sign in first using your Hazway chart password.':'Request failed ('+r.status+')');return r.json()}
function bytes(s){const raw=atob(s.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-s.length%4)%4));return Uint8Array.from(raw,c=>c.charCodeAt(0))}
async function reg(){if(!('serviceWorker'in navigator)||!('PushManager'in window)||!('Notification'in window))throw new Error('Open the Home Screen web app on your iPhone, not an ordinary Safari tab.');await navigator.serviceWorker.register('/notifications/sw.js',{scope:'/notifications/'});return navigator.serviceWorker.ready}
async function run(fn){try{await fn()}catch(e){tell(e.message)}}
document.querySelector('#enable').onclick=()=>run(async()=>{if(!('Notification'in window))throw new Error('Add Hazway Alerts to the Home Screen first.');const permission=await Notification.requestPermission();if(permission!=='granted')throw new Error('Notification permission was not granted. Check iPhone Settings.');const k=await api('key'),r=await reg();let s=await r.pushManager.getSubscription();if(!s)s=await r.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:bytes(k.public_key)});const a=await api('subscribe',s.toJSON());localStorage.setItem('hazwayDevice',a.device);tell('Device subscribed. Tap Send test notification to verify delivery.')});
document.querySelector('#test').onclick=()=>run(async()=>{const device=localStorage.getItem('hazwayDevice');if(!device)throw new Error('Enable notifications first.');tell('Sending test…');const a=await api('test',{device});tell(JSON.stringify(a,null,2)+'\\nCheck your notification centre.');});
document.querySelector('#disable').onclick=()=>run(async()=>{const device=localStorage.getItem('hazwayDevice');if(device)await api('unsubscribe',{device});const r=await reg(),s=await r.pushManager.getSubscription();if(s)await s.unsubscribe();localStorage.removeItem('hazwayDevice');tell('Notifications disabled for this device.')});
</script></body></html>"""
SW="""self.addEventListener('push',e=>{e.waitUntil((async()=>{let d;try{d=e.data.json()}catch(_){return}const expired=Date.now()/1000>d.expires;await self.registration.showNotification(expired?'Hazway: delayed alert':d.title,{body:expired?'This alert expired. Open Hazway to review; do not use it as a new entry.':d.body,tag:d.tag,data:{url:'/notifications/'},icon:'/brand/alerts/192.png?v=3'});if(d.receipt){try{await fetch('/notifications/receipt',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({receipt:d.receipt,expired})})}catch(_){}}})())});self.addEventListener('notificationclick',e=>{e.notification.close();e.waitUntil(clients.openWindow('/notifications/'))});"""
# The main installed Hazway app keeps its own root-scope subscription.
# No fetch interception, caching or registration of additional workers.
MAIN_SW="""self.addEventListener('install',e=>e.waitUntil(self.skipWaiting()));
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
function route(tag){return typeof tag==='string'&&tag.startsWith('signal:')?'/scanner#workspace-gold':typeof tag==='string'&&tag.startsWith('test:')?'/scanner#settings':'/scanner#auto'}
self.addEventListener('push',e=>{e.waitUntil((async()=>{let d;try{d=e.data.json()}catch(_){return}const expired=Date.now()/1000>d.expires;await self.registration.showNotification(expired?'Hazway: delayed alert':d.title,{body:expired?'This alert expired. Open Hazway to review; do not use it as a new entry.':d.body,tag:d.tag,data:{url:route(d.tag)},icon:'/brand/scanner/192.png?v=4'});if(d.receipt){try{await fetch('/notifications/receipt',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({receipt:d.receipt,expired})})}catch(_){}}})())});
self.addEventListener('notificationclick',e=>{e.notification.close();e.waitUntil((async()=>{const allowed=['/scanner#auto','/scanner#workspace-gold','/scanner#settings'],path=allowed.includes(e.notification.data?.url)?e.notification.data.url:'/scanner#auto',windows=await clients.matchAll({type:'window',includeUncontrolled:true});for(const c of windows){const u=new URL(c.url);if(u.origin===self.location.origin&&u.pathname==='/scanner'){try{await c.navigate(path);return await c.focus()}catch(_){}}}return clients.openWindow(path)})())});"""
def icon():
    # Small original dark-and-gold PNG, no external asset dependency.
    n=192
    def chunk(t,v): return struct.pack(">I",len(v))+t+v+struct.pack(">I",zlib.crc32(t+v)&0xffffffff)
    rows=[]
    for y in range(n):
        row=bytearray()
        for x in range(n):
            gold=(48<=x<66 or 126<=x<144) and 45<=y<147 or 66<=x<126 and 86<=y<106
            row.extend((228,186,83) if gold else (16,25,35))
        rows.append(b"\x00"+bytes(row))
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",n,n,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(rows)))+chunk(b"IEND",b"")
def install(S):
    app=S.app
    def auth(req):
        if not S.broker_authorized(req): raise HTTPException(401,"Sign in required")
    async def data(req,authorized=True):
        if authorized:
            auth(req)
            from broker_access import valid_origin
            origin=req.headers.get("origin")
            if origin and origin!="null" and not valid_origin(origin):
                raise HTTPException(403,"Invalid origin")
            # Required non-simple header + JSON + SameSite session cookie.
            # Cross-origin browser requests cannot pass without a CORS preflight.
            if req.headers.get("x-hazway-request")!="1" or req.headers.get("sec-fetch-site") in ("cross-site","same-site"):
                raise HTTPException(403,"Open Hazway Alerts directly")
        if not req.headers.get("content-type","").startswith("application/json"): raise HTTPException(415,"JSON required")
        body=await req.body()
        if len(body)>4096: raise HTTPException(413,"Request too large")
        try:
            j=json.loads(body)
            if not isinstance(j,dict): raise ValueError()
            return j
        except Exception: raise HTTPException(400,"Invalid JSON")
    @app.get("/notifications/",response_class=HTMLResponse)
    async def page(): return HTMLResponse(PAGE,headers={"Cache-Control":"no-store","X-Frame-Options":"DENY"})
    @app.get("/notifications/manifest.json")
    async def manifest(): return Brand.manifest("alerts")
    @app.get("/notifications/icon.png")
    async def png(): return Response(Brand.png("alerts",192),media_type="image/png",headers={"Cache-Control":"no-cache"})
    @app.get("/notifications/sw.js")
    async def sw(): return Response(SW,media_type="application/javascript",headers={"Cache-Control":"no-cache"})
    @app.get("/hazway-sw.js")
    async def main_sw(): return Response(MAIN_SW,media_type="application/javascript",headers={"Cache-Control":"no-cache","Service-Worker-Allowed":"/","X-Content-Type-Options":"nosniff"})
    @app.post("/notifications/device-status")
    async def device_status(req:Request):
        j=await data(req)
        return JSONResponse(P.device_status(S.db,j.get("device")),headers={"Cache-Control":"no-store"})
    @app.get("/notifications/key")
    async def key(req:Request):
        auth(req); return JSONResponse({"public_key":P.keys(S.db)[1]},headers={"Cache-Control":"no-store"})
    @app.post("/notifications/subscribe")
    async def subscribe(req:Request):
        s=await data(req)
        try: return {"device":P.register(S.db,s)}
        except ValueError: raise HTTPException(400,"Invalid subscription")
    @app.post("/notifications/unsubscribe")
    async def unsubscribe(req:Request):
        j=await data(req); P.remove(S.db,str(j.get("device",""))); return {"ok":True}
    @app.post("/notifications/test")
    async def test(req:Request):
        j=await data(req); device=str(j.get("device",""))
        with S.db() as con:
            if not con.execute("SELECT 1 FROM hazway_push_devices WHERE id=?",(device,)).fetchone(): raise HTTPException(404,"Subscribe first")
            if con.execute("SELECT 1 FROM hazway_push_delivery WHERE device=? AND event LIKE 'test:%' AND created>?",(device,time.time()-20)).fetchone(): raise HTTPException(429,"Test already sent recently")
        return await P.publish(S.db,"test:"+secrets.token_hex(12),"Hazway notification test","TEST ONLY — no trade. Your direct alert channel is connected.",device=device,ttl=120)
    @app.post("/notifications/receipt")
    async def receipt(req:Request):
        j=await data(req,False); return {"ok":P.receipt(S.db,j.get("receipt"),j.get("expired") if type(j.get("expired")) is bool else None)}
    @app.get("/api/desk/push-status")
    async def push_status(): return JSONResponse(P.status(S.db),headers={"Cache-Control":"no-store"})
