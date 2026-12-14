"""Original vector app marks. Flat geometric shapes, no external image services."""
from functools import lru_cache
import struct,zlib
from fastapi import HTTPException
from fastapi.responses import Response,JSONResponse

VERSION="3"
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
 "station":(5,[[(28,30),(28,75)],[(22,41),(34,41),(34,61),(22,61),(22,41)],[(50,21),(50,68)],[(44,30),(56,30),(56,52),(44,52),(44,30)],[(72,35),(72,80)],[(66,45),(78,45),(78,68),(66,68),(66,45)]]),
}
def spec(app):
    if app not in APPS: raise HTTPException(404,"Unknown Hazway app")
    return APPS[app]
def svg(app):
    spec(app);width,paths=SYMBOLS[app]
    def path(p):return '<polyline points="'+' '.join(f"{x:.3f},{y:.3f}" for x,y in p)+'"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="{BG}"/><g fill="none" stroke="{GOLD}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">'+''.join(path(p) for p in paths)+'</g></svg>'
def rgb(v):return tuple(bytes.fromhex(v[1:]))
@lru_cache(maxsize=24)
def png(app,n):
    spec(app)
    if n not in (180,192,512): raise HTTPException(404,"Unsupported icon size")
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
    return {"name":name,"short_name":"Hazway" if app=="alerts" else "Hazway "+short,"id":url,"start_url":url,"scope":"/notifications/" if app=="alerts" else "/","display":"standalone","background_color":BG,"theme_color":BG,"icons":[{"src":f"/brand/{app}/{n}.png?v={VERSION}","sizes":f"{n}x{n}","type":"image/png","purpose":"any"} for n in (192,512)]}
def tags(app,include_manifest=True):
    spec(app)
    return f'<link rel="icon" type="image/svg+xml" href="/brand/{app}/icon.svg?v={VERSION}"><link rel="apple-touch-icon" sizes="180x180" href="/brand/{app}/180.png?v={VERSION}">'+(f'<link rel="manifest" href="/brand/{app}/manifest.json?v={VERSION}">' if include_manifest else "")
def page(html,app):
    if "</head>" not in html: return html
    extra=tags(app)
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
