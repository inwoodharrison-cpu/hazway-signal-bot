"""Private chart session tokens; no broker credentials stored in browser."""
import hmac
import hashlib
import secrets

TTL=90*86400          # a signed-in device stays signed in for 90 days; changing the chart password signs every device out
FORM_TTL=43200

def issue_session(password,now,ttl=TTL):
    if len(password)<16:
        raise ValueError("chart password not configured")
    payload=f"{int(now)+ttl}.{secrets.token_hex(16)}"
    sig=hmac.new(password.encode(),payload.encode(),hashlib.sha256).hexdigest()
    return payload+"."+sig

def valid_session(password,token,now,ttl=TTL):
    if len(password)<16 or not token or len(token)>200:
        return False
    try:
        expiry,nonce,sig=token.split(".")
        expiry_int=int(expiry)
        if not now<expiry_int<=now+ttl or len(nonce)!=32:
            return False
        expected=hmac.new(password.encode(),(expiry+"."+nonce).encode(),hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig,expected)
    except (TypeError,ValueError):
        return False


PUBLIC_ORIGIN="https://hazway-signal-bot-production.up.railway.app"

def valid_origin(origin):
    # Match the known external origin, not proxy-supplied host headers.
    return origin==PUBLIC_ORIGIN

def form_token(password,now):
    return issue_session("hazway-login-form:"+password,now,FORM_TTL)

def valid_form_token(password,token,now):
    return len(password)>=16 and valid_session("hazway-login-form:"+password,token,now,FORM_TTL)

def same_site_request(origin,fetch_site):
    # Standalone Safari may omit Origin; authenticated JSON requests are
    # separately protected by SameSite cookies and a non-simple content type.
    if origin and origin!="null":
        return valid_origin(origin)
    return fetch_site=="same-origin"
