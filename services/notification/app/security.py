import time
import uuid

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings
from app.errors import ApiError

ISSUER = "assistant-multicanal-auth"

_bearer = HTTPBearer(auto_error=False)


def get_current_user_id(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> uuid.UUID:
    headers = {"WWW-Authenticate": "Bearer"}
    if credentials is None:
        raise ApiError(401, "not_authenticated", "Authentification requise", headers)
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.jwt_secret,
            algorithms=["HS256"],
            issuer=ISSUER,
            options={"require": ["exp", "sub", "iss"]},
        )
        return uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError):
        raise ApiError(401, "invalid_token", "Jeton invalide ou expire", headers)


def service_token(user_id: str) -> str:
    """Jeton d'une minute pour agir au nom de la personne qui a appuye sur un bouton."""
    now = int(time.time())
    claims = {"sub": user_id, "iss": ISSUER, "iat": now, "exp": now + 60}
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")
