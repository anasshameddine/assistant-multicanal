"""Construit l'evenement proposal.created a partir d'un evenement message.received."""

import logging
import uuid

from app.events import Event
from app.llm import LLMError, generate_reply, prompt_version
from app.triage_rules import Triage

ROUTING_KEY = "proposal.created"
_COPIED = (
    "channel",
    "account_id",
    "user_id",
    "external_id",
    "thread_id",
    "message_id_header",
    "sender",
    "subject",
    "body",
    "attachments",
)

logger = logging.getLogger("ai.proposals")


async def build_proposal(
    source: dict, result: Triage, generator=generate_reply, profile: str = "",
    triage_version: str = "regles", rules: list[str] | None = None,
) -> Event:
    payload = source.get("payload") or {}
    reply, model, status = None, None, "no_reply_needed"
    if result.needs_reply:
        names = [str(n) for n in payload.get("attachments") or []]
        history = [h for h in payload.get("history") or [] if isinstance(h, dict)]
        extra = ({"attachments": names} if names else {}) | ({"history": history} if history else {})
        extra |= {"rules": rules} if rules else {}
        try:
            reply, model = await generator(
                str(payload.get("sender", "")),
                str(payload.get("subject", "")),
                str(payload.get("body", "")),
                result.category,
                profile,
                **extra,
            )
            status = "generated"
        except LLMError as exc:
            status = "generation_failed"
            logger.warning("generation impossible id=%s cause=%s", source.get("id"), exc)

    data = {key: payload[key] for key in _COPIED if key in payload}
    data.update(
        {
            "needs_reply": result.needs_reply,
            "urgency": result.urgency,
            "category": result.category,
            "suspicious": result.suspicious,
            "uncertain": result.uncertain,
            "proposed_reply": reply,
            "model": model,
            # Version du tri qui a classe ce message : "regles" ou "vN".
            "triage_version": triage_version,
            # Version de la consigne du LLM : permet de comparer les notes.
            "prompt_version": prompt_version(rules or ()) if reply else None,
            "generation_status": status,
        }
    )
    return Event(
        # Meme message recu deux fois => meme identifiant de proposition.
        id=uuid.uuid5(uuid.NAMESPACE_URL, f"{ROUTING_KEY}:{source.get('id')}"),
        type=ROUTING_KEY,
        correlation_id=str(source.get("correlation_id") or uuid.uuid4().hex),
        payload=data,
    )
