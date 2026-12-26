"""Clerk access-token verification for the hosted, stateless Crust MCP.

Only the registered resource is accepted. No credentials are forwarded to tool
handlers. PyJWT verifies the signature before claims are used; Clerk issues
JWT access tokens (at+jwt) for this instance. Opaque tokens are not supported.
"""
from __future__ import annotations

import math
import threading
import time
from urllib.parse import urlsplit

RESOURCE = "https://crust.trade/mcp"
ISSUER = "https://clerk.crust.trade"
JWKS_URI = ISSUER + "/.well-known/jwks.json"
RESOURCE_HOST = urlsplit(RESOURCE).netloc
METADATA_PATH = "/.well-known/oauth-protected-resource" + urlsplit(RESOURCE).path
METADATA_URL = "https://" + RESOURCE_HOST + METADATA_PATH

# One bounded key cache, not an MCP session. Do not let token contents choose
# the issuer, key endpoint, or accepted algorithms.
_LOCK = threading.Lock()
_KEYS = None


class InvalidToken(ValueError):
    pass


def metadata() -> dict:
    return {"resource": RESOURCE, "authorization_servers": [ISSUER],
            "bearer_methods_supported": ["header"]}


def challenge(invalid=False) -> str:
    value = f'Bearer resource_metadata="{METADATA_URL}"'
    return value + ', error="invalid_token"' if invalid else value


def canonical_host(host: str | None) -> bool:
    return (host or "").lower() in (RESOURCE_HOST, RESOURCE_HOST + ":443")


def _key_for(token):
    import jwt
    global _KEYS
    with _LOCK:
        if _KEYS is None:
            _KEYS = jwt.PyJWKClient(JWKS_URI, cache_jwk_set=True, lifespan=300, timeout=5)
        return _KEYS.get_signing_key_from_jwt(token).key


def verify(token: str) -> dict:
    """Return verified claims, or fail closed. No token or claims are logged."""
    import jwt
    if not isinstance(token, str) or len(token) > 16384 or token.count(".") != 2:
        raise InvalidToken("A Clerk OAuth JWT access token is required.")
    try:
        header = jwt.get_unverified_header(token)
        # The header is only an early rejection filter. It grants no trust.
        if header.get("typ") != "at+jwt" or header.get("alg") != "RS256":
            raise InvalidToken("A Clerk OAuth JWT access token is required.")
        if not isinstance(header.get("kid"), str) or not header["kid"]:
            raise InvalidToken("Invalid access token.")
        claims = jwt.decode(token, _key_for(token), algorithms=["RS256"],
                            issuer=ISSUER, audience=RESOURCE,
                            options={"require": ["iss", "aud", "exp", "sub"]})
        # PyJWT accepts audience membership; this resource requires exact binding.
        if claims["aud"] not in (RESOURCE, [RESOURCE]):
            raise InvalidToken("Invalid access token audience.")
        if type(claims["exp"]) not in (int, float) or not math.isfinite(claims["exp"]) or not claims["exp"] > time.time():
            raise InvalidToken("Expired access token.")
        if not isinstance(claims["sub"], str) or not claims["sub"]:
            raise InvalidToken("Invalid access token subject.")
        return claims
    except (jwt.PyJWTError, ValueError, TypeError, OSError, OverflowError) as exc:
        raise InvalidToken("Invalid or expired Clerk OAuth access token.") from exc
