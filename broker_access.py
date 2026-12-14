"""Private chart session tokens; no broker credentials stored in browser."""
import hmac
import hashlib
import secrets

TTL=43200

def issue_session(password,now):
    if len(password)<16:
        raise ValueError("chart password not configured")
    payload=f"{int(now)+TTL}.{secrets.token_hex(16)}"
    sig=hmac.new(password.encode(),payload.encode(),hashlib.sha256).hexdigest()
    return payload+"."+sig

def valid_session(password,token,now):
    if len(password)<16 or not token or len(token)>200:
        return False
    try:
        expiry,nonce,sig=token.split(".")
        expiry_int=int(expiry)
        if not now<expiry_int<=now+TTL or len(nonce)!=32:
            return False
        expected=hmac.new(password.encode(),(expiry+"."+nonce).encode(),hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig,expected)
    except (TypeError,ValueError):
        return False
