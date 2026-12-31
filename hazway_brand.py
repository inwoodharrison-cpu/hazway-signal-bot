"""Original vector app marks. Flat geometric shapes, no external image services."""
from functools import lru_cache
from pathlib import Path
import base64,struct,zlib
from fastapi import HTTPException
from fastapi.responses import Response,JSONResponse

VERSION="4"
BG="#101820"
GOLD="#D7BB80"
INK="#101820"
# Coordinate system: 100 x 100. Large simple H, with restrained corner accent.
APPS={
 "desk":("Hazway Desk","Desk","/gold","gold"),
 "city":("Hazway City","City","/city-v9","blue"),
 "alerts":("Hazway Alerts","Alerts","/notifications/","gold"),
 "strategy":("Hazway Strategy","Strategy","/os","green"),
 "training":("Hazway Training","Training","/training","silver"),
 "research":("Hazway Research","Research","/research/external","silver"),
 "scanner":("Hazway Trading Bot","Trading Bot","/scanner","green"),
 "station":("Hazway Trading","Trading","/classic","gold"),
}
# One recognisable symbol per app, all in the approved charcoal/gold palette.
def quad(a,b,c):
    return [((1-t)**2*a[0]+2*t*(1-t)*b[0]+t*t*c[0],(1-t)**2*a[1]+2*t*(1-t)*b[1]+t*t*c[1]) for t in (i/24 for i in range(25))]
def cubic(a,b,c,d):
    return [((1-t)**3*a[0]+3*(1-t)**2*t*b[0]+3*(1-t)*t*t*c[0]+t**3*d[0],(1-t)**3*a[1]+3*(1-t)**2*t*b[1]+3*(1-t)*t*t*c[1]+t**3*d[1]) for t in (i/32 for i in range(33))]
def circle(x,y,r):
    from math import sin,cos,pi
    return [(x+r*cos(2*pi*i/64),y+r*sin(2*pi*i/64)) for i in range(65)]
SYMBOLS={
 "desk":(11,[[(30,26),(30,74)],[(70,26),(70,74)],[(30,50),(70,50)]]),
 "city":(6,[[(20,76),(80,76)],[(25,76),(25,43),(40,43),(40,76)],[(40,76),(40,22),(60,22),(60,76)],[(60,76),(60,35),(75,35),(75,76)]]),
 "alerts":(6,[cubic((28,45),(28,16),(72,16),(72,45))+[(72,58),(80,68),(20,68),(28,58),(28,45)],quad((43,79),(50,88),(57,79))]),
 "strategy":(6,[[(23,72),(43,49),(57,58),(78,28)],[(59,28),(78,28),(78,47)]]),
 "training":(6,[quad((20,30),(38,25),(50,36))+quad((50,36),(62,25),(80,30))[1:]+[(80,72)]+quad((80,72),(62,67),(50,78))[1:]+quad((50,78),(38,67),(20,72))[1:]+[(20,30)],[(50,36),(50,78)]]),
 "research":(6,[circle(43,42,22),[(59,59),(78,78)]]),
 "scanner":(6,[[(20,50),(46,50),(78,24)],[(46,50),(78,41)],[(46,50),(78,59)],[(46,50),(78,76)]]),
 "station":(5,[[(28,30),(28,75)],[(22,41),(34,41),(34,61),(22,61),(22,41)],[(50,21),(50,68)],[(44,30),(56,30),(56,52),(44,52),(44,30)],[(72,35),(72,80)],[(66,45),(78,45),(78,68),(66,68),(66,45)]]),
}
def spec(app):
    if app not in APPS: raise HTTPException(404,"Unknown Hazway app")
    return APPS[app]
def svg(app):
    spec(app)
    if app=="scanner":       # the H and brain is a render of the page's own 3D model, so the SVG just holds that picture
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><image width="512" height="512" href="data:image/png;base64,{base64.b64encode(png(app,512)).decode()}"/></svg>'
    width,paths=SYMBOLS[app]
    def path(p):return '<polyline points="'+' '.join(f"{x:.3f},{y:.3f}" for x,y in p)+'"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="{BG}"/><g fill="none" stroke="{GOLD}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">'+''.join(path(p) for p in paths)+'</g></svg>'
def rgb(v):return tuple(bytes.fromhex(v[1:]))
@lru_cache(maxsize=24)
def png(app,n):
    spec(app)
    if n not in (180,192,512): raise HTTPException(404,"Unsupported icon size")
    if app=="scanner": return (Path(__file__).parent/"static"/f"icon-scanner-{n}.png").read_bytes()
    # Rasterise the exact same strokes at 2x resolution. Round joins and caps
    # are the union of bounded line-segment capsules; downsample for smooth edges.
    from math import floor,ceil
    width,paths=SYMBOLS[app];size=n*2;scale=size/100
    mask=bytearray(size*size);radius=width*scale/2;rr=radius*radius
    for path in paths:
        for (x1,y1),(x2,y2) in zip(path,path[1:]):
            a,b,c,d=x1*scale,y1*scale,x2*scale,y2*scale
            dx,dy=c-a,d-b;length=dx*dx+dy*dy
            for j in range(max(0,floor(min(b,d)-radius)),min(size,ceil(max(b,d)+radius)+1)):
                for i in range(max(0,floor(min(a,c)-radius)),min(size,ceil(max(a,c)+radius)+1)):
                    px,py=i+.5-a,j+.5-b
                    t=max(0,min(1,(px*dx+py*dy)/length)) if length else 0
                    if (px-t*dx)**2+(py-t*dy)**2<=rr:mask[j*size+i]=1
    bg,fg=rgb(BG),rgb(GOLD);palette=[bytes(round((b*(4-k)+f*k)/4) for b,f in zip(bg,fg)) for k in range(5)]
    rows=[]
    for j in range(n):
        row=bytearray();offset=2*j*size
        for i in range(n):
            o=offset+2*i
            row.extend(palette[mask[o]+mask[o+1]+mask[o+size]+mask[o+size+1]])
        rows.append(b"\x00"+bytes(row))
    def chunk(t,v):return struct.pack(">I",len(v))+t+v+struct.pack(">I",zlib.crc32(t+v)&0xffffffff)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",n,n,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(rows)))+chunk(b"IEND",b"")
def manifest(app):
    name,short,url,_=spec(app)
    # Keep the existing Alerts installation ID/scope and push registration.
    chrome = "#081218" if app=="scanner" else BG
    return {"name":name,"short_name":"Hazway" if app=="alerts" else "Hazway "+short,"id":url,"start_url":url,"scope":"/notifications/" if app=="alerts" else "/","display":"standalone","background_color":chrome,"theme_color":chrome,"icons":[{"src":f"/brand/{app}/{n}.png?v={VERSION}","sizes":f"{n}x{n}","type":"image/png","purpose":"any"} for n in (192,512)]}
def tags(app,include_manifest=True):
    name=spec(app)[0]
    theme = '<meta name="theme-color" content="#081218">' if app=="scanner" else ""
    return theme+f'<meta name="apple-mobile-web-app-title" content="{name}"><link rel="icon" type="image/svg+xml" href="/brand/{app}/icon.svg?v={VERSION}"><link rel="apple-touch-icon" sizes="180x180" href="/brand/{app}/180.png?v={VERSION}">'+(f'<link rel="manifest" href="/brand/{app}/manifest.json?v={VERSION}">' if include_manifest else "")

def rejected_rows(con):
    import json
    from desk_forward import VERSION
    tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "desk_cases" not in tables: return []
    join="LEFT JOIN desk_forward f ON c.case_id=f.case_id AND f.version=? AND f.variant='original'" if "desk_forward" in tables else ""
    outcome="f.result" if join else "NULL"
    rows=[]
    for raw,selection,result in con.execute(f"SELECT c.evidence,c.selection,{outcome} FROM desk_cases c {join} ORDER BY c.confirmed_at DESC", (VERSION,) if join else ()):
        d=json.loads(raw)
        if d.get("decision")=="TAKE" and selection not in ("approved runner-up","final publication gate held"): continue
        s=d.get("signal") or {}
        rows.append({"strategy":d.get("strategy"),"confirmed_at":d.get("confirmed_at"),"score":d.get("score"),"support":d.get("support"),"decision":d.get("decision"),"selection":selection,**{k:s.get(k) for k in ("side","tf","entry","sl","tp1","tp2")},"reasons":(s.get("strong_review") or {}).get("reasons",[]),"votes":[{k:v.get(k) for k in ("agent","dir","conf","reason","veto")} for v in d.get("votes",[])],"outcome":json.loads(result) if result else {"status":"pending" if d.get("forward_version")==VERSION else "unavailable"}})
        if len(rows)>=200: break
    return rows

def rejected_panel():
    return """<script>
document.addEventListener('DOMContentLoaded',()=>{
const b=document.createElement('button');b.textContent='Rejected setups';b.style.cssText='position:fixed;right:12px;bottom:70px;z-index:9998;background:#172531;color:#f2d28c;border:1px solid #a68c56;border-radius:8px;padding:10px;font:600 13px system-ui';document.body.append(b);
const p=document.createElement('dialog');p.style.cssText='width:min(850px,90vw);max-height:75vh;overflow:auto;background:#101820;color:#eaf0f5;border:1px solid #a68c56;border-radius:12px;padding:16px;font:14px system-ui';document.body.append(p);
const add=(parent,tag,t)=>{const e=document.createElement(tag);e.textContent=t;parent.append(e);return e};
add(p,'button','Close').onclick=()=>p.close();add(p,'h2','Rejected setups · paper research');
const note=add(p,'p','Loading');const filter=document.createElement('input');filter.placeholder='Filter strategy, timeframe, reason or side';filter.style.cssText='width:95%;padding:8px';p.append(filter);const body=add(p,'div','');let rows=[];
function age(t){if(!t)return 'Time unavailable';const n=Math.max(0,Math.floor(Date.now()/1000-t));return n<60?'Just now':n<3600?Math.floor(n/60)+' min ago':n<86400?Math.floor(n/3600)+' hr ago':Math.floor(n/86400)+' day'+(n>=172800?'s':'')+' ago'}
function render(){body.replaceChildren();for(const x of rows.filter(x=>JSON.stringify(x).toLowerCase().includes(filter.value.toLowerCase())&&(mode.value==='all'||(mode.value==='profit'&&x.outcome.R>0)||(mode.value==='loss'&&x.outcome.R<0)||(mode.value==='pending'&&x.outcome.R==null)))){const a=add(body,'article','');a.style.cssText='border-top:1px solid #41505c;padding:10px 0';add(a,'strong',x.strategy+' · '+x.side+' · '+x.tf+'m · '+(x.score??'—')+'/10 · '+x.decision);add(a,'div',age(x.confirmed_at)+' · '+new Date(x.confirmed_at*1000).toLocaleString()+' | Council '+(x.support??'—')+'% | '+x.selection);add(a,'div','Entry '+x.entry+' | SL '+x.sl+' | TP1 '+x.tp1+' | TP2 '+x.tp2);add(a,'div',x.reasons.join(' · ')||'No explicit rejection reason recorded');const verdict=x.outcome.R==null?'Awaiting resolved outcome':x.outcome.R>0?'Profitable rejected candidate':x.outcome.R<0?'Loss avoided':'Flat paper outcome';add(a,'strong',verdict);add(a,'div','Paper: '+x.outcome.status+' | TP1 '+(x.outcome.tp1==null?'unknown':x.outcome.tp1?'hit':'not hit')+' | R '+(x.outcome.R??'—'));const d=add(a,'details','');add(d,'summary','Agent evidence');for(const v of x.votes)add(d,'div',v.agent+': '+v.dir+' '+v.conf+'% · '+(v.veto?'VETO · ':'')+v.reason)}}
const mode=document.createElement('select');for(const [v,t] of [['all','All outcomes'],['profit','Profitable rejected candidates'],['loss','Losses avoided'],['pending','Unresolved / unavailable']]){const o=document.createElement('option');o.value=v;o.textContent=t;mode.append(o)}p.insertBefore(mode,body);mode.onchange=render;filter.oninput=render;let busy=false;async function load(){if(busy)return;busy=true;try{const r=await fetch('/api/desk/rejected',{cache:'no-store'});if(!r.ok)throw Error(r.status);const j=await r.json();rows=j.rows;note.textContent='Latest '+rows.length+' recorded holds / runner-ups · '+rows.filter(x=>x.outcome.R>0).length+' profitable / '+rows.filter(x=>x.outcome.R<0).length+' losing paper outcomes. Not actual trades.';render()}catch(e){note.textContent='Data unavailable; displayed records may be stale.'}finally{busy=false}}
b.onclick=()=>{if(!p.open)p.showModal();load()};setInterval(()=>{if(p.open&&!document.hidden)load()},15000);
});
</script>"""

# The City follows Hazway Auto, so its button opens Auto's own took-and-skipped list. The gold desk keeps the gold bot's.
SKIPPED_LINK="""<script>addEventListener('DOMContentLoaded',()=>{const a=document.createElement('a');a.textContent='Took vs skipped';a.href='/skipped';a.style.cssText='position:fixed;right:12px;bottom:70px;z-index:9998;background:#172531;color:#f2d28c;border:1px solid #a68c56;border-radius:8px;padding:10px;font:600 13px system-ui;text-decoration:none';document.body.append(a)});</script>"""

def page(html,app):
    if "</head>" not in html: return html
    extra=tags(app)+(rejected_panel() if app=="desk" else SKIPPED_LINK if app=="city" else "")
    return html.replace("</head>",extra+"</head>",1)
def install(S):
    @S.app.get("/api/desk/rejected")
    def rejected_api():
        with S.db() as con:
            rows=rejected_rows(con)
        return JSONResponse({"rows":rows},headers={"Cache-Control":"no-store"})
    @S.app.get("/brand/{app}/icon.svg")
    def brand_svg(app:str):return Response(svg(app),media_type="image/svg+xml",headers={"Cache-Control":"public,max-age=86400"})
    @S.app.get("/brand/{app}/{size}.png")
    def brand_png(app:str,size:int):return Response(png(app,size),media_type="image/png",headers={"Cache-Control":"public,max-age=86400"})
    @S.app.get("/brand/{app}/manifest.json")
    def brand_manifest(app:str):return JSONResponse(manifest(app),headers={"Cache-Control":"no-cache"})
    @S.app.get("/favicon.ico")
    def favicon():return Response(png("desk",180),media_type="image/png",headers={"Cache-Control":"public,max-age=86400"})
