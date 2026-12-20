import base64
import hashlib
import hmac

from fastapi import Header, HTTPException, Request

from .config import get_settings


def _check(candidate: str) -> bool:
    expected = get_settings().api_key_sha256
    if not expected or not candidate:
        return False
    digest = hashlib.sha256(candidate.encode()).hexdigest()
    return hmac.compare_digest(digest, expected.lower())


async def require_key(request: Request, x_api_key: str | None = Header(default=None)):
    """Accepts X-API-Key (scripts) or HTTP Basic with the key as password (Excel Power Query)."""
    if x_api_key and _check(x_api_key):
        return
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("basic "):
        try:
            _, _, pw = base64.b64decode(auth[6:]).decode().partition(":")
            if _check(pw):
                return
        except Exception:
            pass
    raise HTTPException(401, "Invalid or missing API key", headers={"WWW-Authenticate": "Basic"})
