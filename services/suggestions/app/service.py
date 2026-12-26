"""Regles metier : enregistrement, decision unique, statistiques."""

import uuid

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ApiError
from app.events import Event
from app.models import Proposal, now

DECISION_ROUTING_KEY = "decision.made"


async def store_proposal(session: AsyncSession, event: dict) -> bool:
    """False si l'evenement est deja connu ou inexploitable."""
    p = event.get("payload") or {}
    try:
        proposal = Proposal(
            id=uuid.UUID(str(event["id"])),
            user_id=uuid.UUID(str(p["user_id"])),
            account_id=uuid.UUID(str(p["account_id"])),
            channel=str(p["channel"]),
            external_id=str(p["external_id"]),
            thread_id=p.get("thread_id"),
            message_id_header=p.get("message_id_header"),
            sender=str(p.get("sender") or ""),
            subject=str(p.get("subject") or ""),
            body=str(p.get("body") or ""),
            attachments=[str(n)[:200] for n in (p.get("attachments") or [])][:10],
            category=str(p["category"]),
            urgency=str(p["urgency"]),
            needs_reply=bool(p["needs_reply"]),
            suspicious=bool(p.get("suspicious")),
            uncertain=bool(p.get("uncertain")),
            proposed_reply=p.get("proposed_reply"),
            model=p.get("model"),
            status="pending" if p["needs_reply"] else "ignored",
            correlation_id=str(event.get("correlation_id") or "")[:64],
        )
    except (KeyError, ValueError):
        return False
    session.add(proposal)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return False
    return True


async def get_owned(session: AsyncSession, user_id: uuid.UUID, proposal_id: uuid.UUID) -> Proposal:
    proposal = await session.scalar(
        select(Proposal).where(Proposal.id == proposal_id, Proposal.user_id == user_id)
    )
    if proposal is None:
        # Meme reponse pour "inexistante" et "a quelqu'un d'autre".
        raise ApiError(404, "not_found", "Proposition introuvable")
    return proposal


async def decide(
    session: AsyncSession,
    user_id: uuid.UUID,
    proposal_id: uuid.UUID,
    action: str,  # "accepted" | "edited" | "rejected"
    text: str | None = None,
    attachment_name: str | None = None,
) -> Proposal:
    proposal = await get_owned(session, user_id, proposal_id)
    if action == "accepted":
        if proposal.status == "pending" and not proposal.proposed_reply:
            raise ApiError(409, "no_reply", "Aucune reponse proposee : utilisez la modification")
        text = proposal.proposed_reply
    elif action == "rejected":
        text = None
    # Mise a jour conditionnelle : deux clics simultanes ne donnent qu'une decision.
    result = await session.execute(
        update(Proposal)
        .where(Proposal.id == proposal_id, Proposal.status == "pending")
        .values(
            status=action, final_text=text, reply_attachment=attachment_name, decided_at=now()
        )
    )
    if result.rowcount != 1:
        await session.rollback()
        raise ApiError(409, "already_processed", "Proposition deja traitee")
    await session.commit()
    await session.refresh(proposal)
    return proposal


async def cancel_decision(session: AsyncSession, proposal_id: uuid.UUID) -> None:
    await session.execute(
        update(Proposal)
        .where(Proposal.id == proposal_id)
        .values(status="pending", final_text=None, reply_attachment=None, decided_at=None)
    )
    await session.commit()


def decision_event(proposal: Proposal, attachment: dict | None = None) -> Event:
    extra = {"attachment": attachment} if attachment else {}
    return Event(
        id=uuid.uuid5(proposal.id, DECISION_ROUTING_KEY),
        type=DECISION_ROUTING_KEY,
        correlation_id=proposal.correlation_id,
        payload={
            "proposal_id": str(proposal.id),
            "user_id": str(proposal.user_id),
            "account_id": str(proposal.account_id),
            "channel": proposal.channel,
            "external_id": proposal.external_id,
            "thread_id": proposal.thread_id,
            "message_id_header": proposal.message_id_header,
            "to": proposal.sender,
            "subject": proposal.subject,
            "decision": proposal.status,
            "text": proposal.final_text,
            **extra,
        },
    )


async def mark_sent(session: AsyncSession, event: dict) -> bool:
    try:
        proposal_id = uuid.UUID(str((event.get("payload") or {})["proposal_id"]))
    except (KeyError, ValueError):
        return False
    result = await session.execute(
        update(Proposal)
        .where(Proposal.id == proposal_id, Proposal.status.in_(("accepted", "edited")))
        .values(status="sent", sent_at=now())
    )
    await session.commit()
    return result.rowcount == 1


async def statistics(session: AsyncSession, user_id: uuid.UUID) -> dict:
    rows = await session.execute(
        select(Proposal.status, Proposal.final_text, Proposal.proposed_reply, Proposal.channel)
        .where(Proposal.user_id == user_id)
    )
    accepted = edited = rejected = pending = total = 0
    channels: dict[str, int] = {}
    for status, final_text, proposed, channel in rows:
        total += 1
        channels[channel] = channels.get(channel, 0) + 1
        if status == "pending":
            pending += 1
        elif status == "rejected":
            rejected += 1
        elif status in ("accepted", "edited", "sent"):
            if final_text == proposed:
                accepted += 1
            else:
                edited += 1
    decided = accepted + edited + rejected
    times = await session.execute(
        select(Proposal.created_at, Proposal.decided_at)
        .where(Proposal.user_id == user_id, Proposal.decided_at.is_not(None))
    )
    delays = [(done - created).total_seconds() for created, done in times]
    return {
        "total": total,
        "pending": pending,
        "accepted": accepted,
        "edited": edited,
        "rejected": rejected,
        "acceptance_rate": round(accepted / decided, 3) if decided else None,
        "mean_decision_seconds": round(sum(delays) / len(delays), 1) if delays else None,
        "by_channel": channels,
    }


async def mark_failed(session: AsyncSession, event: dict) -> bool:
    """L'envoi a echoue sans rien envoyer : la proposition redevient validable."""
    try:
        proposal_id = uuid.UUID(str((event.get("payload") or {})["proposal_id"]))
    except (KeyError, ValueError):
        return False
    result = await session.execute(
        update(Proposal)
        .where(Proposal.id == proposal_id, Proposal.status.in_(("accepted", "edited")))
        .values(status="pending", final_text=None, reply_attachment=None, decided_at=None)
    )
    await session.commit()
    return result.rowcount == 1
