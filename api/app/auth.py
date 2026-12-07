"""Verify Supabase Auth access tokens.

Supabase signs user tokens with an asymmetric key and publishes the public half
at /auth/v1/.well-known/jwks.json, so the API needs no shared secret.
"""

from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings

_bearer = HTTPBearer(auto_error=False)


@dataclass
class User:
    id: str
    email: str | None


@lru_cache(maxsize=1)
def _jwks_client() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(get_settings().jwks_url, cache_keys=True, lifespan=3600)


def verify_token(token: str) -> User:
    settings = get_settings()
    try:
        key = _jwks_client().get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["ES256", "RS256"],
            audience="authenticated",
            issuer=settings.jwt_issuer,
        )
    except jwt.PyJWTError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired token") from e
    return User(id=claims["sub"], email=claims.get("email"))


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> User:
    # Sync dependency: FastAPI runs it in a threadpool, so the (cached) JWKS fetch never blocks the event loop.
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    return verify_token(creds.credentials)
