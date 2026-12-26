"""Connexion avec Google (OpenID Connect), limitee aux adresses autorisees."""

import hashlib
import hmac
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Cookie, Depends
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.errors import ApiError
from app.models import User
from app.schemas import TokenOut
from app.security import create_access_token

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
STATE_ISSUER = "assistant-multicanal-google-login"
COOKIE = "google_login"
COOKIE_PATH = "/api/v1/auth/google"
CODE_SECONDS = 60

router = APIRouter(prefix="/api/v1/auth/google", tags=["auth"])
logger = logging.getLogger("auth.google")


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _require_config() -> None:
    if not settings.google_client_id or not settings.google_client_secret:
        raise ApiError(503, "google_not_configured", "Connexion Google non configuree")


def allowed_emails() -> set[str]:
    return {e.strip().lower() for e in settings.google_allowed_emails.split(",") if e.strip()}


def build_state(nonce: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {"iss": STATE_ISSUER, "nonce": nonce, "iat": now, "exp": now + 600},
        settings.jwt_secret,
        algorithm="HS256",
    )


def check_state(state: str, cookie_nonce: str | None) -> None:
    """Le state doit venir de nous ET du meme navigateur (protection CSRF)."""
    try:
        claims = jwt.decode(
            state,
            settings.jwt_secret,
            algorithms=["HS256"],
            issuer=STATE_ISSUER,
            options={"require": ["exp", "iss"]},
        )
    except jwt.PyJWTError:
        raise ApiError(400, "invalid_state", "Connexion expiree, recommencez")
    if not cookie_nonce or not hmac.compare_digest(str(claims.get("nonce")), cookie_nonce):
        raise ApiError(400, "invalid_state", "Connexion expiree, recommencez")


def email_from_id_token(id_token: str) -> tuple[str, str]:
    """Retourne (email, sub). Le jeton vient directement de Google par HTTPS :
    OpenID Connect permet alors de controler ses champs sans verifier la signature."""
    try:
        claims = jwt.decode(id_token, options={"verify_signature": False})
        valid = (
            claims["iss"] in ISSUERS
            and claims["aud"] == settings.google_client_id
            and claims["exp"] > time.time()
            and claims.get("email_verified") is True
        )
        email, sub = str(claims["email"]).lower(), str(claims["sub"])
    except (jwt.PyJWTError, KeyError, TypeError):
        valid = False
    if not valid:
        raise ApiError(400, "invalid_id_token", "Reponse Google invalide")
    return email, sub


async def find_or_create_user(session: AsyncSession, email: str, sub: str) -> User:
    if email not in allowed_emails():
        raise ApiError(403, "not_allowed", "Cette adresse n'est pas autorisee")
    user = await session.scalar(select(User).where(User.google_sub == sub))
    if user is None:
        user = await session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, google_sub=sub)
            session.add(user)
        else:
            # Compte cree avec un mot de passe sans preuve de l'adresse : on le retire,
            # pour qu'un tiers ne garde pas l'acces au compte du vrai proprietaire.
            user.google_sub = sub
            user.password_hash = None
    if user.is_active is False:
        raise ApiError(403, "disabled", "Compte desactive")
    return user


@router.get("/login")
async def login() -> RedirectResponse:
    _require_config()
    nonce = secrets.token_urlsafe(24)
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": "openid email",
        "prompt": "select_account",
        "state": build_state(nonce),
    }
    response = RedirectResponse(f"{AUTH_URL}?{urlencode(params)}", status_code=302)
    response.set_cookie(COOKIE, nonce, max_age=600, path=COOKIE_PATH, httponly=True, samesite="lax")
    return response


@router.get("/callback")
async def callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    google_login: str | None = Cookie(default=None),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    _require_config()
    if error or not code or not state:
        raise ApiError(400, "oauth_denied", "Autorisation Google refusee ou incomplete")
    check_state(state, google_login)
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            answer = await client.post(
                TOKEN_URL,
                data={
                    "code": code,
                    "client_id": settings.google_client_id,
                    "client_secret": settings.google_client_secret,
                    "redirect_uri": settings.google_redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
    except httpx.HTTPError:
        raise ApiError(502, "google_unreachable", "Google est injoignable")
    if answer.status_code != 200:
        raise ApiError(400, "oauth_exchange_failed", "Google a refuse l'echange du code")

    email, sub = email_from_id_token(answer.json().get("id_token", ""))
    user = await find_or_create_user(session, email, sub)
    one_time = secrets.token_urlsafe(32)
    user.login_code_hash = _digest(one_time)
    user.login_code_expires_at = datetime.now(timezone.utc) + timedelta(seconds=CODE_SECONDS)
    await session.commit()
    logger.info("connexion google user_id=%s", user.id)

    # Jamais le jeton d'acces dans l'URL : un code a usage unique, valable 60 secondes.
    response = RedirectResponse(f"{settings.ui_url}/?code={one_time}", status_code=302)
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
    return response


class CodeIn(BaseModel):
    code: str = Field(min_length=20, max_length=100)


@router.post("/exchange", response_model=TokenOut)
async def exchange(body: CodeIn, session: AsyncSession = Depends(get_session)) -> TokenOut:
    # UPDATE ... RETURNING : le code est consomme en une seule operation.
    result = await session.execute(
        update(User)
        .where(
            User.login_code_hash == _digest(body.code),
            User.login_code_expires_at > datetime.now(timezone.utc),
            User.is_active.is_(True),
        )
        .values(login_code_hash=None, login_code_expires_at=None)
        .returning(User.id)
    )
    user_id = result.scalar_one_or_none()
    await session.commit()
    if user_id is None:
        raise ApiError(401, "invalid_code", "Code de connexion invalide ou expire")
    return TokenOut(
        access_token=create_access_token(str(user_id)),
        expires_in=settings.jwt_expire_minutes * 60,
    )
