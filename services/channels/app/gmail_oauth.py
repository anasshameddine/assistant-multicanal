import time
import uuid
from urllib.parse import urlencode

import httpx
import jwt

from app.config import settings
from app.errors import ApiError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
PROFILE_URL = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]

# Issuer different de celui du service Auth : un state ne peut pas servir de jeton d'acces.
STATE_ISSUER = "assistant-multicanal-channels"
STATE_PURPOSE = "gmail_oauth"
STATE_TTL_SECONDS = 600


def build_state(user_id: uuid.UUID) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": str(user_id),
            "iss": STATE_ISSUER,
            "purpose": STATE_PURPOSE,
            "iat": now,
            "exp": now + STATE_TTL_SECONDS,
        },
        settings.jwt_secret,
        algorithm="HS256",
    )


def read_state(state: str) -> uuid.UUID:
    try:
        claims = jwt.decode(
            state,
            settings.jwt_secret,
            algorithms=["HS256"],
            issuer=STATE_ISSUER,
            options={"require": ["exp", "sub", "iss"]},
        )
        if claims.get("purpose") != STATE_PURPOSE:
            raise ValueError("mauvais usage du state")
        return uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError):
        raise ApiError(400, "invalid_state", "Etat de connexion invalide ou expire")


def build_authorization_url(user_id: uuid.UUID) -> str:
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": build_state(user_id),
    }
    return f"{AUTH_URL}?{urlencode(params)}"


async def exchange_code(code: str) -> dict:
    data = {
        "code": code,
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret,
        "redirect_uri": settings.google_redirect_uri,
        "grant_type": "authorization_code",
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(TOKEN_URL, data=data)
    except httpx.HTTPError:
        raise ApiError(502, "google_unreachable", "Google est injoignable")
    if response.status_code != 200:
        raise ApiError(400, "oauth_exchange_failed", "Google a refuse l'echange du code")
    return response.json()


async def fetch_email(access_token: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(
                PROFILE_URL, headers={"Authorization": f"Bearer {access_token}"}
            )
    except httpx.HTTPError:
        raise ApiError(502, "google_unreachable", "Google est injoignable")
    if response.status_code != 200:
        raise ApiError(502, "gmail_profile_failed", "Lecture du profil Gmail impossible")
    return response.json()["emailAddress"]
