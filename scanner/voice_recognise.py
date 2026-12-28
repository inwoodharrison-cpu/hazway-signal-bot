"""Accuracy-first dual decoding for spoken HazView turns.

Never invent words absent from the audio recognisers. Use an independent
unprompted decode to recover short/uncertain utterances. Conflicting prices,
negation, trade directions and commands are not silently executed.
"""
import asyncio
import difflib
import io
import math
import re
import time
import wave

import httpx

PRIMARY = "whisper-large-v3"
SECONDARY = "whisper-large-v3-turbo"
DOMAIN = re.compile(r"\b(?:chart|indicator|candles?|fibonacci|retracement|rsi|macd|vwap|sdp|fvg|liquidity|resistance|support|trendline|timeframe|bullish|bearish|gold|nasdaq|xauusd|order blocks?)\b", re.I)
ACTION = re.compile(r"\b(?:clear|remove|delete|hide|add|draw|mark|show|buy|sell|long|short|switch|change|close|open|place|stop|cancel)\b",re.I)
NEGATIVE = re.compile(r"\b(?:don't|do not|never|not|no|without|except)\b",re.I)
NUMBERS = re.compile(r"\b(?:\d+(?:[.,]\d+)*|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|thirty|forty|fifty|hundred|thousand)\b",re.I)

SMALL = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety".split(),list(range(21))+list(range(30,100,10))))
NUMBER_WORDS = set(SMALL)|{"hundred","thousand","million","point"}

def normal(text):
    # Comparison-only normalization of common numeral spellings, acronyms and
    # punctuation. Returned transcript always stays verbatim from a recogniser.
    raw=str(text).lower().replace("’","'")
    raw=re.sub(r"(?<=\d),(?=\d{3}\b)","",raw)
    raw=re.sub(r"(?<!\d)\.|\.(?!\d)"," ",raw)
    tokens=re.findall(r"[a-z']+|\d+(?:\.\d+)?",raw)
    out=[];i=0
    while i<len(tokens):
        if tokens[i] not in NUMBER_WORDS:out.append(tokens[i]);i+=1;continue
        total=part=0;dec=[];point=False
        while i<len(tokens) and (tokens[i] in NUMBER_WORDS or (tokens[i]=="and" and (total or part>=100) and i+1<len(tokens) and tokens[i+1] in NUMBER_WORDS)):
            w=tokens[i];i+=1
            if w=="and":continue
            if w=="point":point=True;continue
            if point:
                if w in SMALL:dec.append(str(SMALL[w]))
                else:break
            elif w in SMALL:part+=SMALL[w]
            elif w=="hundred":part=max(1,part)*100
            elif w in ("thousand","million"):total+=max(1,part)*(1000 if w=="thousand" else 1000000);part=0
        out.append(str(total+part)+("."+''.join(dec) if point and dec else ""))
    return " ".join(out)

def details(payload):
    text = str(payload.get("text") or "").strip()[:1200]
    seg = [x for x in payload.get("segments") or [] if isinstance(x, dict) and str(x.get("text") or "").strip()]
    def metric(x,k,d):
        try:
            z=float(x.get(k,d));return z if math.isfinite(z) else d
        except (TypeError,ValueError):return d
    if not text:return {"text":"","quality":"silence","score":-5,"no_speech":1}
    if not seg:return {"text":text,"quality":"unknown","score":-.7,"no_speech":.2}
    weights=[max(.15,metric(x,"end",1)-metric(x,"start",0)) for x in seg]
    avg=lambda k,d:sum(metric(x,k,d)*w for x,w in zip(seg,weights))/sum(weights)
    score=avg("avg_logprob",-.7);no=avg("no_speech_prob",.2)
    quality="clear"
    if no>=.75 and score<-.6:quality="silence"
    elif score<-1 or any(metric(x,"compression_ratio",0)>2.5 for x in seg) or (no>.55 and score<-.55):quality="unclear"
    return {"text":text,"quality":quality,"score":score,"no_speech":no}

def duration(sound,kind):
    if kind!="audio/wav":return None
    try:
        with wave.open(io.BytesIO(sound),"rb") as w:return w.getnframes()/w.getframerate()
    except (wave.Error,EOFError,ZeroDivisionError):return None

def cred(c):
    return c and c["quality"] in ("clear","unknown") and c["text"]

def strong(c):
    return cred(c) and c["quality"]=="clear" and c["score"]>=-.65 and c["no_speech"]<.45

def critical(a,b):
    # Both models need to agree about explicit contradictory actions.
    # Transcripts with an extra negative or price must not silently become a command.
    nums=lambda s: set(n.lower().replace(",","") for n in NUMBERS.findall(s))
    ac=lambda s: set(ACTION.findall(s.lower()))
    aa,bb=ac(a),ac(b)
    if bool(NEGATIVE.search(a))!=bool(NEGATIVE.search(b)):return True
    if nums(a)!=nums(b):return True
    for left,right in (("bullish","bearish"),("support","resistance"),("supply","demand"),("above","below"),("high","low"),("in","out"),("left","right"),("increase","decrease"),("show","hide"),("add","remove")):
        has=lambda phrase,term:bool(re.search(r"\b"+term+r"s?\b",phrase))
        if (has(a,left) and has(b,right) and not has(b,left)) or (has(a,right) and has(b,left) and not has(b,right)):return True
    if aa and bb and aa.isdisjoint(bb):return True
    if any((x in aa)!=(x in bb) for x in ("buy","sell","long","short","close","cancel","stop","clear","remove","delete","place")) and aa and bb:return True
    return False

def select(primary,secondary):
    p,s=primary,secondary
    if not p and not s:return {"ok":False,"why":"broken"}
    def result(c,reason):
        return {"ok":True,"text":c["text"],"recogniser":c["model"],"agreement":reason}
    def discard(c,status):
        return {"ok":True,"text":"","discarded":status,"recogniser":c["model"] if c else PRIMARY}
    if not p:return result(s,"fallback") if cred(s) else discard(s,s["quality"] if s["quality"] in ("silence","unclear") else "unclear")
    if not s:return result(p,"primary") if cred(p) else discard(p,p["quality"] if p["quality"] in ("silence","unclear") else "unclear")
    a,b=normal(p["text"]),normal(s["text"])
    if p["quality"]=="silence" and s["quality"]=="silence":return discard(p,"silence")
    if not cred(p):
        # A second strong actual decode can recover missed quiet speech.
        if strong(s) and (p["quality"]!="silence" or s["no_speech"]<.15):return result(s,"recovered")
        # A chart request that was heard fairly well but scored low is still passed on: the page only runs words it
        # fully understands, so a wrong guess does nothing, while dropping it left the person talking to silence.
        if p["quality"]=="unclear" and p["text"] and p["no_speech"]<.5 and p["score"]>=-1.2 and DOMAIN.search(p["text"]):return result(p,"low_confidence")
        return discard(p,"unclear")
    if not cred(s):return result(p,"primary")
    if a==b:return result(p,"agreed")
    if critical(a,b):return discard(p,"unclear")
    similarity=difflib.SequenceMatcher(None,a,b).ratio()
    if similarity>.84:return result(p,"near_agreement")
    # Context selects between two actual recogniser outputs, never rewrites
    # an unrelated phrase into a made-up action. Secondary is unprompted.
    domain_p,domain_s=bool(DOMAIN.search(a)),bool(DOMAIN.search(b))
    if strong(s) and domain_s and not domain_p and s["score"]>=p["score"]-.16:return result(s,"context_recovered")
    if strong(p) and domain_p and not domain_s and p["score"]>=s["score"]-.16:return result(p,"context_primary")
    if strong(s) and s["score"]>p["score"]+.25:return result(s,"stronger_decode")
    if strong(p) and p["score"]>s["score"]+.20:return result(p,"stronger_decode")
    if similarity>.65:return result(p,"similar")
    if domain_p and not domain_s:return result(p,"primary_domain")
    return discard(p,"unclear")

async def recognise(asker, sound, kind, token, suffix, prompt):
    """At most two requests per clip. Short phrases get an independent second
    read in parallel; longer ones use the second only if the first is weak.
    Timeouts are bounded, model cooldowns are independent."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(10,connect=5)) as client:
        async def one(model,context):
            if asker.rest.get(model,0)>time.time():return None,"full"
            try:
                data={"model":model,"language":"en","temperature":"0","response_format":"verbose_json"}
                if context:data["prompt"]=context
                response=await client.post(asker.ears,headers={"Authorization":"Bearer "+token},files={"file":("q."+suffix,sound,kind)},data=data,timeout=httpx.Timeout(10 if model==PRIMARY else 4,connect=4))
            except httpx.HTTPError:return None,"broken"
            if response.status_code==429:
                try:delay=float(response.headers.get("retry-after",60))
                except ValueError:delay=60
                asker.rest[model]=time.time()+min(3600,max(5,delay));return None,"full"
            if response.status_code in (401,403):return None,"key"
            if response.status_code!=200:return None,"broken"
            try:return {**details(response.json()),"model":model},None
            except (ValueError,TypeError,AttributeError):return None,"broken"
        # One request when the first read is clear (most clips). The free plan counts every request, so the second
        # independent read is only spent when the first one is weak.
        p,e=await one(PRIMARY,prompt)
        if e=="key":return {"ok":False,"why":"key"}
        # Skip the second read only for a very confident read that is already about the chart: a confident wrong
        # transcript ("See you in trial") has no chart words, so it still gets the independent check.
        sure=bool(p) and strong(p) and p["score"]>=-.35 and p["no_speech"]<.25 and bool(DOMAIN.search(p["text"]))
        if not sure:s,f=await one(SECONDARY,"")
        else:s,f=None,None
        if not p and not s:
            if "key" in (e,f):return {"ok":False,"why":"key"}
            if e==f=="full":
                # Say how long until a model is free again, so the page waits that long and not a fixed minute.
                free=min([asker.rest.get(m,0) for m in (PRIMARY,SECONDARY)])
                return {"ok":False,"why":"full","wait":int(max(3,min(60,free-time.time())))}
            return {"ok":False,"why":"broken"}
        return select(p,s)
