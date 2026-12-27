"""Regles metier : enregistrement, decision unique, statistiques."""

import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ApiError
from app.events import Event
from app.models import Proposal, now

DECISION_ROUTING_KEY = "decision.made"
DRIFT_MIN_DECISIONS = 10
DRIFT_DROP = 0.15
FEEDBACK_ROUTING_KEY = "feedback.updated"
# Un critere devient une consigne s'il est coche au moins 2 fois dans les 10 dernieres notes.
RULE_WINDOW, RULE_MIN = 10, 2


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
            triage_version=str(p["triage_version"])[:20] if p.get("triage_version") else None,
            prompt_version=str(p["prompt_version"])[:16] if p.get("prompt_version") else None,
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


async def correct_category(
    session: AsyncSession, user_id: uuid.UUID, proposal_id: uuid.UUID, category: str
) -> Proposal:
    proposal = await get_owned(session, user_id, proposal_id)
    proposal.corrected_category = category
    await session.commit()
    return proposal


async def rate(
    session: AsyncSession, user_id: uuid.UUID, proposal_id: uuid.UUID,
    rating: int, tags: list[str], comment: str,
) -> Proposal:
    proposal = await get_owned(session, user_id, proposal_id)
    if not proposal.proposed_reply:
        raise ApiError(409, "no_reply", "Aucune reponse proposee a noter")
    proposal.rating = rating
    proposal.feedback_tags = tags
    proposal.feedback_comment = comment.strip() or None
    proposal.rated_at = now()
    await session.commit()
    return proposal


async def feedback_event(session: AsyncSession, proposal: Proposal) -> Event:
    """Criteres frequents de cette plateforme, pour le service ai (sans le commentaire)."""
    recent = await session.scalars(
        select(Proposal.feedback_tags)
        .where(Proposal.user_id == proposal.user_id, Proposal.channel == proposal.channel,
               Proposal.rating.is_not(None))
        .order_by(Proposal.rated_at.desc())
        .limit(RULE_WINDOW)
    )
    counts = Counter(tag for tags in recent for tag in tags or [])
    return Event(
        type=FEEDBACK_ROUTING_KEY,
        payload={
            "user_id": str(proposal.user_id),
            "channel": proposal.channel,
            "tags": sorted(tag for tag, n in counts.items() if n >= RULE_MIN),
        },
    )


async def training_data(session: AsyncSession, user_id: uuid.UUID) -> list[dict]:
    """Uniquement les messages dont l'utilisateur a corrige la categorie."""
    result = await session.scalars(
        select(Proposal)
        .where(Proposal.user_id == user_id, Proposal.corrected_category.is_not(None))
        .order_by(Proposal.created_at)
    )
    return [
        {"sender": p.sender, "subject": p.subject, "body": p.body, "category": p.corrected_category}
        for p in result
    ]


async def drift(session: AsyncSession, user_id: uuid.UUID) -> dict:
    """Taux d'acceptation des 7 derniers jours contre la moyenne generale."""
    rows = list(await session.execute(
        select(Proposal.status, Proposal.final_text, Proposal.proposed_reply,
               Proposal.created_at, Proposal.decided_at)
        .where(Proposal.user_id == user_id, Proposal.decided_at.is_not(None))
    ))
    week = now() - timedelta(days=7)
    recent = [r for r in rows if _aware(r.decided_at) >= week]
    overall_rate = _figures(rows)["acceptance_rate"]
    recent_rate = _figures(recent)["acceptance_rate"]
    # Au moins 10 decisions recentes : en dessous, l'ecart ne veut rien dire.
    alert = len(recent) >= DRIFT_MIN_DECISIONS and recent_rate <= overall_rate - DRIFT_DROP
    return {"recent": recent_rate, "overall": overall_rate, "recent_decisions": len(recent), "alert": alert}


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


async def statistics(
    session: AsyncSession, user_id: uuid.UUID, channel: str | None = None,
    days: int | None = None, category: str | None = None,
) -> dict:
    """Chiffres du tableau de bord. Les jours sont comptes en UTC (heure du Maroc)."""
    query = select(
        Proposal.status, Proposal.final_text, Proposal.proposed_reply, Proposal.channel,
        Proposal.category, Proposal.urgency, Proposal.uncertain, Proposal.suspicious,
        Proposal.sender, Proposal.created_at, Proposal.decided_at,
        Proposal.rating, Proposal.feedback_tags, Proposal.prompt_version,
    ).where(Proposal.user_id == user_id)
    if channel:
        query = query.where(Proposal.channel == channel)
    if category:
        query = query.where(Proposal.category == category)
    rows = list(await session.execute(query))

    previous = None
    if days:
        today = now().replace(hour=0, minute=0, second=0, microsecond=0)
        start = today - timedelta(days=days - 1)
        before = start - timedelta(days=days)
        previous = sum(1 for r in rows if before <= _aware(r.created_at) < start)
        rows = [r for r in rows if _aware(r.created_at) >= start]

    result = _figures(rows)
    result["drift"] = await drift(session, user_id)
    result["feedback"] = _feedback([r for r in rows if r.rating])
    result["previous_total"] = previous
    result["urgent_pending"] = sum(r.status == "pending" and r.urgency == "high" for r in rows)
    result["uncertain"] = sum(bool(r.uncertain) for r in rows)
    result["suspicious"] = sum(bool(r.suspicious) for r in rows)
    result["by_channel"] = dict(Counter(r.channel for r in rows))
    result["by_category"] = dict(Counter(r.category for r in rows))
    result["channels"] = {
        name: _figures([r for r in rows if r.channel == name]) for name in result["by_channel"]
    }
    per_day: dict[str, Counter] = {}
    for r in rows:
        per_day.setdefault(_aware(r.created_at).date().isoformat(), Counter())[r.channel] += 1
    result["per_day"] = [{"date": day, "counts": dict(per_day[day])} for day in sorted(per_day)]
    result["top_senders"] = [
        {"sender": sender, "count": count}
        for sender, count in Counter(r.sender for r in rows if r.sender).most_common(5)
    ]
    return result


def _feedback(rated: list) -> dict:
    """Moyenne des notes, criteres les plus coches, et moyenne par version de consigne."""
    def mean(values: list[int]) -> float | None:
        return round(sum(values) / len(values), 1) if values else None

    versions: dict[str, list[int]] = {}
    for r in rated:
        versions.setdefault(r.prompt_version or "inconnue", []).append(r.rating)
    return {
        "count": len(rated),
        "mean": mean([r.rating for r in rated]),
        "tags": dict(Counter(tag for r in rated for tag in r.feedback_tags or [])),
        "by_prompt": {v: {"count": len(n), "mean": mean(n)} for v, n in versions.items()},
    }


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _figures(rows: list) -> dict:
    accepted = edited = rejected = pending = ignored = sent = 0
    for r in rows:
        if r.status == "pending":
            pending += 1
        elif r.status == "rejected":
            rejected += 1
        elif r.status == "ignored":
            ignored += 1
        elif r.status in ("accepted", "edited", "sent"):
            sent += r.status == "sent"
            if r.final_text == r.proposed_reply:
                accepted += 1
            else:
                edited += 1
    decided = accepted + edited + rejected
    delays = [(_aware(r.decided_at) - _aware(r.created_at)).total_seconds() for r in rows if r.decided_at]
    return {
        "total": len(rows), "pending": pending, "accepted": accepted, "edited": edited,
        "rejected": rejected, "ignored": ignored, "sent": sent,
        "acceptance_rate": round(accepted / decided, 3) if decided else None,
        "mean_decision_seconds": round(sum(delays) / len(delays), 1) if delays else None,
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
