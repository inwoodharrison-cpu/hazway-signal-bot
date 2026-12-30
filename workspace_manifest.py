"""Canonical Hazway workspace catalogue; routing metadata only."""
from copy import deepcopy

# id, title, section, href, description, native scanner look, owner required
_ENTRIES=(
 ("live","Scanner desk","Core","/scanner#live","Live opportunity desk and alerts","overview",False),
 ("brain","Hazway H · Brain","Core","/scanner#live","Interactive data-rich H and scanner brain","new",False),
 ("flow","Scanner flow","Core","/scanner#live","Original scan, sort and shortlist animation","old",False),
 ("auto","Auto trader","Core","/scanner#auto","Existing automation, risk and MT5 controls","",False),
 ("room","Gold Trade Room","Core","/scanner#trade-room","Desk · Analysis · News · Lots","",False),
 ("gold","Gold Signal Bot","Core","/gold","Gold signal call book and desk",None,False),
 ("command","Core · Command Centre","Core","/command","Existing 3D trading command desk",None,False),
 ("os","Strategy OS","Research","/os","Backtests, strategy evidence and testing",None,False),
 ("lab","Strategy Lab","Research","/scanner#lab","Native scanner research and validation","",False),
 ("results","Results & replay","Research","/scanner#results","Paper, broker and historical results","",False),
 ("training","Training Centre","Research","/training","Practice and trading education",None,False),
 ("competition","Strategy league","Research","/competition","Compare strategy records",None,False),
 ("skipped","Missed opportunities","Research","/skipped","Review took vs skipped decisions",None,False),
 ("review","Weekly review","Research","/review","Existing weekly performance review",None,False),
 ("groups","Trading groups","Research","/groups","Authorized public call comparison",None,False),
 ("external","External signal research","Research","/research/external","Independent historical signal replay",None,False),
 ("chart","HazView charts","Chart & coaching","/quant","Live chart, drawings and indicators",None,True),
 ("screener","HazView screener","Chart & coaching","/quant#screener","Existing market screening and technical rankings",None,True),
 ("orderflow","Order flow","Chart & coaching","/quant#orderflow","Existing footprint and quoted liquidity tools",None,True),
 ("replay","Market replay","Chart & coaching","/quant#replay","Historical simulation; no live positions",None,True),
 ("coach","Trading Coach","Chart & coaching","/quant#coach","Journal, practice and decision feedback",None,True),
 ("lots","Lot calculator","Chart & coaching","/quant#lots","Existing broker-aware GBP sizing",None,True),
 ("jarvis","Chart Jarvis","Chart & coaching","/quant#jarvis","Chart assistant; start voice yourself",None,True),
 ("city","Hazway City","Operations","/city","Existing 3D operations and agent views",None,False),
 ("bots","Bots & agents","Operations","/scanner#bots","Native MT5 and worker reports","",False),
 ("markets","Markets","Operations","/scanner#markets","Native market and news scanner","",False),
 ("settings","Risk & settings","Operations","/scanner#settings","Original safety controls and limits","",False),
)
MODULES=tuple({"id":i,"title":title,"group":group,"href":href,"description":description,
               "native":mode is not None,"look":mode or None,"owner":owner}
              for i,title,group,href,description,mode,owner in _ENTRIES)
BY_ID={m["id"]:m for m in MODULES}
FRAME_PATHS=frozenset(m["href"].split("#",1)[0] for m in MODULES if not m["native"]) | {"/city-v8","/city-v9","/city-v10","/quant/"}

def catalogue():
    return {"version":"hazway-workspace-v1","modules":deepcopy(MODULES),"home":"/scanner",
            "scope":"Navigation only; existing program access and execution safeguards still apply."}

def install(S):
    from fastapi.responses import JSONResponse
    @S.app.get("/api/workspace/modules")
    def workspace_modules():
        return JSONResponse(catalogue(),headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})

    S.app.add_middleware(WorkspaceFramePolicy)

class WorkspaceFramePolicy:
    """Pure ASGI header policy; do not wrap, buffer or delay price SSE."""
    def __init__(self,app):self.app=app

    async def __call__(self,scope,receive,send):
        if scope.get("type")!="http" or scope.get("path") not in FRAME_PATHS:
            return await self.app(scope,receive,send)
        async def secured(message):
            if message.get("type")=="http.response.start":
                headers=list(message.get("headers",[]));names={k.lower():v for k,v in headers}
                if names.get(b"content-type",b"").startswith(b"text/html"):
                    if b"x-frame-options" not in names:headers.append((b"x-frame-options",b"SAMEORIGIN"))
                    if b"content-security-policy" not in names:headers.append((b"content-security-policy",b"frame-ancestors 'self'"))
                    message={**message,"headers":headers}
            await send(message)
        return await self.app(scope,receive,secured)
