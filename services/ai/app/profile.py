"""Profil du proprietaire : lecture et modification par lui seul."""

import logging
import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal, get_session
from app.models import Profile
from app.security import get_current_user_id

MAX_PROFILE_CHARS = 1500
GENERAL = "general"
Platform = Literal["general", "gmail", "telegram", "discord"]

router = APIRouter(prefix="/api/v1/ai", tags=["profile"])
logger = logging.getLogger("ai.profile")


class ProfileBody(BaseModel):
    content: str = Field(max_length=MAX_PROFILE_CHARS)


@router.get("/profile", response_model=ProfileBody)
async def read_profile(
    channel: Platform = GENERAL,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> ProfileBody:
    profile = await session.get(Profile, (user_id, channel))
    return ProfileBody(content=profile.content if profile else "")


@router.put("/profile", response_model=ProfileBody)
async def write_profile(
    data: ProfileBody,
    channel: Platform = GENERAL,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> ProfileBody:
    profile = await session.get(Profile, (user_id, channel))
    if profile is None:
        profile = Profile(user_id=user_id, channel=channel)
        session.add(profile)
    profile.content = data.content.strip()
    await session.commit()
    return ProfileBody(content=profile.content)


async def load_profile(user_id: str | None, channel: str | None = None) -> str:
    """Profil de la plateforme, sinon le general ; une panne de base ne bloque pas la generation."""
    try:
        key = uuid.UUID(str(user_id))
    except ValueError:
        return ""
    try:
        async with SessionLocal() as session:
            specific = await session.get(Profile, (key, str(channel or GENERAL)))
            if specific and specific.content:
                return specific.content
            general = await session.get(Profile, (key, GENERAL))
    except Exception as exc:  # noqa: BLE001
        logger.warning("profil illisible cause=%s", type(exc).__name__)
        return ""
    return general.content if general else ""
