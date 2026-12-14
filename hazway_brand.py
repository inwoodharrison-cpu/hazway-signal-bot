"""Original vector app marks. Flat geometric shapes, no external image services."""
from functools import lru_cache
import struct,zlib
from fastapi import HTTPException
from fastapi.responses import Response,JSONResponse

VERSION="2"
BG="#101820"
GOLD="#D7BB80"
INK="#101820"
# Coordinate system: 100 x 100. Large simple H, with restrained corner accent.
APPS={
 "desk":("Hazway Desk","Desk","/","gold"),
 "city":("Hazway City","City","/city-v9","blue"),
 "alerts":("Hazway Alerts","Alerts","/notifications/","gold"),
 "strategy":("Hazway Strategy","Strategy","/os","green"),
 "training":("Hazway Training","Training","/training","silver"),
 "research":("Hazway Research","Research","/research/external","silver"),
 "station":("Hazway Trading","Trading","/classic","gold"),
}
ACCENTS={"gold":"#D7BB80","blue":"#8EB4C6","green":"#91B9A5","silver":"#B7C0CA"}
# Flat H drawn as a single architectural form. App variations share the mark,
# distinguished by a small functional glyph below (not tiny text).
H=[(22,22),(35,22),(35,43),(65,43),(65,22),(78,22),(78,68),(65,68),(65,54),(35,54),(35,68),(22,68)]
GLYPHS={
 "desk":[[(40,79),(60,79),(60,83),(40,83)]],
 "city":[[(38,83),(38,77),(44,77),(44,83)],[(47,83),(47,73),(53,73),(53,83)],[(56,83),(56,77),(62,77),(62,83)]],
 "alerts":[[(43,81),(43,77),(46,73),(54,73),(57,77),(57,81)],[(48,83),(52,83),(50,86)]],
 "strategy":[[(38,81),(45,74),(51,79),(60,72),(63,75),(51,85),(45,80),(41,84)]],
 "training":[[(39,74),(50,78),(61,74),(61,81),(50,85),(39,81)]],
 "research":[[(39,74),(61,74),(61,77),(39,77)],[(39,81),(55,81),(55,84),(39,84)]],
 "station":[[(38,80),(42,80),(42,74),(46,74),(46,80),(50,80),(50,71),(54,71),(54,80),(58,80),(58,76),(62,76),(62,84),(38,84)]],
}
def spec(app):
    if app not in APPS: raise HTTPException(404,"Unknown Hazway app")
    return APPS[app]
def svg(app):
    _,_,_,accent=spec(app); col=ACCENTS[accent]
    def poly(p): return '<polygon points="'+' '.join(f"{x},{y}" for x,y in p)+'"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="{BG}"/><g fill="{col}">'+poly(H)+''.join(poly(p) for p in GLYPHS[app])+'</g></svg>'
def contains(p,x,y):
    inside=False
    for i,(a,b) in enumerate(p):
        c,d=p[i-1]
        if (b>y)!=(d>y) and x<(c-a)*(y-b)/(d-b)+a: inside=not inside
    return inside
def rgb(v):return tuple(bytes.fromhex(v[1:]))
@lru_cache(maxsize=24)
def png(app,n):
    _,_,_,accent=spec(app)
    if n not in (180,192,512): raise HTTPException(404,"Unsupported icon size")
    bg,fg=rgb(BG),rgb(ACCENTS[accent]);polys=[H,*GLYPHS[app]]
    # Rasterise the same vector geometry; four subpixel samples at the edge.
    rows=[]
    for j in range(n):
        row=bytearray()
        for i in range(n):
            x=(i+.5)*100/n;y=(j+.5)*100/n
            if x<21 or x>79 or y<21 or y>87: row.extend(bg);continue
            count=sum(any(contains(p,(i+dx)*100/n,(j+dy)*100/n) for p in polys) for dx,dy in ((.25,.25),(.75,.25),(.25,.75),(.75,.75)))
            row.extend(round((b*(4-count)+f*count)/4) for b,f in zip(bg,fg))
        rows.append(b"\x00"+bytes(row))
    def chunk(t,v):return struct.pack(">I",len(v))+t+v+struct.pack(">I",zlib.crc32(t+v)&0xffffffff)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",n,n,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(rows)))+chunk(b"IEND",b"")
def manifest(app):
    name,short,url,_=spec(app)
    # Keep the existing Alerts installation ID/scope and push registration.
    return {"name":name,"short_name":"Hazway" if app=="alerts" else "Hazway "+short,"id":url,"start_url":url,"scope":"/notifications/" if app=="alerts" else "/","display":"standalone","background_color":BG,"theme_color":BG,"icons":[{"src":f"/brand/{app}/{n}.png?v={VERSION}","sizes":f"{n}x{n}","type":"image/png","purpose":"any"} for n in (192,512)]}
def tags(app,include_manifest=True):
    spec(app)
    return f'<link rel="icon" type="image/svg+xml" href="/brand/{app}/icon.svg?v={VERSION}"><link rel="apple-touch-icon" sizes="180x180" href="/brand/{app}/180.png?v={VERSION}">'+(f'<link rel="manifest" href="/brand/{app}/manifest.json?v={VERSION}">' if include_manifest else "")
def page(html,app):
    if "</head>" not in html: return html
    extra=tags(app)
    if app=="city":extra+='<script defer src="/brand/city-chart.js?v=2"></script>'
    return html.replace("</head>",extra+"</head>",1)
def install(S):
    @S.app.get("/brand/{app}/icon.svg")
    def brand_svg(app:str):return Response(svg(app),media_type="image/svg+xml",headers={"Cache-Control":"public,max-age=86400"})
    @S.app.get("/brand/{app}/{size}.png")
    def brand_png(app:str,size:int):return Response(png(app,size),media_type="image/png",headers={"Cache-Control":"public,max-age=86400"})
    @S.app.get("/brand/{app}/manifest.json")
    def brand_manifest(app:str):return JSONResponse(manifest(app),headers={"Cache-Control":"no-cache"})
    @S.app.get("/favicon.ico")
    def favicon():return Response(png("desk",180),media_type="image/png",headers={"Cache-Control":"public,max-age=86400"})
