"""Liste a ignorer : le message reste dans l'historique, aucune reponse n'est preparee."""

import logging
import uuid
from dataclasses import replace

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal, get_session
from app.models import IgnoreList
from app.security import get_current_user_id
from app.triage_rules import CATEGORIES, Triage

router = APIRouter(prefix="/api/v1/ai", tags=["ignore"])
logger = logging.getLogger("ai.ignore")


class IgnoreBody(BaseModel):
    contacts: list[str] = Field(default_factory=list, max_length=200)
    categories: list[str] = Field(default_factory=list, max_length=len(CATEGORIES))

    @field_validator("contacts")
    @classmethod
    def clean_contacts(cls, value: list[str]) -> list[str]:
        # Au moins 3 caracteres : "a" ignorerait presque tout le monde.
        cleaned = (v.strip().lower()[:200] for v in value)
        return list(dict.fromkeys(v for v in cleaned if len(v) >= 3))

    @field_validator("categories")
    @classmethod
    def known_categories(cls, value: list[str]) -> list[str]:
        return [v for v in dict.fromkeys(value) if v in CATEGORIES]


def apply_ignore(result: Triage, sender: str, rules: dict) -> Triage:
    sender = sender.lower()
    ignored = result.category in rules.get("categories", []) or any(
        contact in sender for contact in rules.get("contacts", [])
    )
    return replace(result, needs_reply=False, urgency="low") if ignored else result


@router.get("/ignore", response_model=IgnoreBody)
async def read_ignore(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> IgnoreBody:
    row = await session.get(IgnoreList, user_id)
    return IgnoreBody(**(row.data if row else {}))


@router.put("/ignore", response_model=IgnoreBody)
async def write_ignore(
    data: IgnoreBody,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> IgnoreBody:
    row = await session.get(IgnoreList, user_id)
    if row is None:
        row = IgnoreList(user_id=user_id)
        session.add(row)
    row.data = data.model_dump()
    await session.commit()
    return data


async def load_ignore(user_id: str | None) -> dict:
    """Une panne de base ne bloque pas le traitement : on ne filtre rien."""
    try:
        async with SessionLocal() as session:
            row = await session.get(IgnoreList, uuid.UUID(str(user_id)))
    except Exception as exc:  # noqa: BLE001
        logger.warning("liste a ignorer illisible cause=%s", type(exc).__name__)
        return {}
    return row.data if row else {}
