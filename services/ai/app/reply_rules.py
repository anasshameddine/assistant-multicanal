"""Consignes ajoutees au LLM d'apres les notes de l'utilisateur.

suggestions publie "feedback.updated" avec les criteres souvent coches ; ici chaque
critere devient une phrase fixe. Le commentaire libre n'est jamais envoye au modele.
"""

import logging
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal, get_session
from app.models import ReplyRules
from app.security import get_current_user_id

SHORT = "Reponds en 3 phrases au maximum ; cette limite remplace la longueur indiquee plus haut."
RULES = {
    "too_long": SHORT,
    "slow": SHORT,
    "too_short": "Reponds en 5 a 8 phrases et traite chaque point du message.",
    "tone": "Soigne le ton : chaleureux, respectueux, sans familiarite ni froideur.",
    "invented": "N'ecris aucune information (date, prix, lieu, nom) absente du message et du profil.",
    "off_topic": "Commence par repondre directement a la question posee.",
    "language": "Ecris dans une seule langue, celle du message, et verifie l'orthographe.",
}

router = APIRouter(prefix="/api/v1/ai", tags=["reply-rules"])
logger = logging.getLogger("ai.reply_rules")


def instructions(tags: list[str]) -> list[str]:
    """Phrases sans doublon ; "trop longue" et "trop courte" ensemble s'annulent."""
    known = [t for t in RULES if t in tags]
    if "too_short" in known and ("too_long" in known or "slow" in known):
        known = [t for t in known if t not in ("too_long", "too_short", "slow")]
    return list(dict.fromkeys(RULES[t] for t in known))


async def store_rules(session: AsyncSession, payload: dict) -> bool:
    try:
        key = (uuid.UUID(str(payload["user_id"])), str(payload["channel"])[:20])
        tags = [t for t in payload["tags"] if t in RULES]
    except (KeyError, TypeError, ValueError):
        return False
    row = await session.get(ReplyRules, key)
    if row is None:
        row = ReplyRules(user_id=key[0], channel=key[1])
        session.add(row)
    row.tags = tags
    await session.commit()
    return True


async def load_rules(user_id: str | None, channel: str | None) -> list[str]:
    """Une panne de base ne bloque pas la generation."""
    try:
        key = (uuid.UUID(str(user_id)), str(channel))
        async with SessionLocal() as session:
            row = await session.get(ReplyRules, key)
    except Exception as exc:  # noqa: BLE001
        logger.warning("consignes illisibles cause=%s", type(exc).__name__)
        return []
    return instructions(row.tags) if row else []


@router.get("/reply-rules")
async def read_rules(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> dict[str, list[str]]:
    rows = await session.scalars(select(ReplyRules).where(ReplyRules.user_id == user_id))
    return {row.channel: found for row in rows if (found := instructions(row.tags))}
