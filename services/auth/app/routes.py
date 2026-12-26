from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.errors import ApiError
from app.google import allowed_emails
from app.models import User
from app.schemas import LoginIn, RegisterIn, TokenOut, UserOut
from app.security import (
    DUMMY_HASH,
    create_access_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _bad_credentials() -> ApiError:
    return ApiError(401, "invalid_credentials", "Email ou mot de passe incorrect")


@router.post("/register", response_model=UserOut, status_code=201)
async def register(
    body: RegisterIn, session: AsyncSession = Depends(get_session)
) -> User:
    # Avec une liste d'adresses autorisees, elle vaut aussi pour l'inscription par mot de passe.
    # Meme reponse qu'une adresse deja prise : rien ne revele qui a un compte.
    if allowed_emails() and body.email not in allowed_emails():
        raise ApiError(
            400, "registration_failed", "Inscription impossible avec ces informations"
        )
    user = User(email=body.email, password_hash=await hash_password(body.password))
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ApiError(
            400, "registration_failed", "Inscription impossible avec ces informations"
        )
    return user


@router.post("/token", response_model=TokenOut)
async def token(
    body: LoginIn, session: AsyncSession = Depends(get_session)
) -> TokenOut:
    now = datetime.now(timezone.utc)
    result = await session.execute(
        select(User).where(User.email == body.email).with_for_update()
    )
    user = result.scalar_one_or_none()

    if user is None:
        await verify_password(DUMMY_HASH, body.password)
        raise _bad_credentials()

    if user.locked_until is not None and user.locked_until > now:
        retry_after = int((user.locked_until - now).total_seconds()) + 1
        raise ApiError(
            429,
            "account_locked",
            "Trop de tentatives, reessayez plus tard",
            {"Retry-After": str(retry_after)},
        )

    # Un compte Google n'a pas de mot de passe : on verifie le faux hachage.
    password_ok = await verify_password(user.password_hash or DUMMY_HASH, body.password)
    password_ok = password_ok and user.password_hash is not None
    if not (password_ok and user.is_active):
        user.failed_attempts += 1
        if user.failed_attempts >= settings.max_failed_attempts:
            user.locked_until = now + timedelta(minutes=settings.lock_minutes)
            user.failed_attempts = 0
        await session.commit()
        raise _bad_credentials()

    if user.failed_attempts or user.locked_until is not None:
        user.failed_attempts = 0
        user.locked_until = None
        await session.commit()

    return TokenOut(
        access_token=create_access_token(str(user.id)),
        expires_in=settings.jwt_expire_minutes * 60,
    )
