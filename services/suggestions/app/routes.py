import logging
import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import broker, service
from app.db import get_session
from app.errors import ApiError
from app.models import Proposal
from app.schemas import AcceptIn, AttachmentIn, CategoryIn, EditIn, FeedbackIn, ProposalOut
from app.security import get_current_user_id

router = APIRouter(prefix="/api/v1", tags=["suggestions"])
logger = logging.getLogger("suggestions.routes")


async def _list(session, user_id, status: str | None, channel: str | None, limit: int):
    query = select(Proposal).where(Proposal.user_id == user_id)
    if status:
        query = query.where(Proposal.status == status)
    if channel:
        query = query.where(Proposal.channel == channel)
    result = await session.execute(query.order_by(Proposal.created_at.desc()).limit(limit))
    return list(result.scalars().all())


@router.get("/messages", response_model=list[ProposalOut])
async def list_messages(
    status: str | None = None,
    channel: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    return await _list(session, user_id, status, channel, limit)


@router.get("/suggestions", response_model=list[ProposalOut])
async def list_suggestions(
    status: str = "pending",
    limit: int = Query(50, ge=1, le=200),
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    return await _list(session, user_id, status, None, limit)


async def _decide(
    request: Request, session, user_id, proposal_id, action, text=None,
    attachment: AttachmentIn | None = None,
):
    proposal = await service.decide(
        session, user_id, proposal_id, action, text, attachment.name if attachment else None
    )
    event = service.decision_event(proposal, attachment.model_dump() if attachment else None)
    try:
        await broker.publish(request.app.state.exchange, event.type, event)
    except Exception as exc:  # noqa: BLE001
        await service.cancel_decision(session, proposal_id)
        logger.error("publication impossible id=%s cause=%s", event.id, type(exc).__name__)
        raise ApiError(502, "publish_failed", "Envoi impossible, reessayez")
    logger.info("decision id=%s proposal_id=%s decision=%s", event.id, proposal_id, action)
    return proposal


@router.post("/suggestions/{proposal_id}/accept", response_model=ProposalOut)
async def accept(
    proposal_id: uuid.UUID,
    request: Request,
    data: AcceptIn | None = None,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    attachment = data.attachment if data else None
    return await _decide(
        request, session, user_id, proposal_id, "accepted", attachment=attachment
    )


@router.post("/suggestions/{proposal_id}/edit", response_model=ProposalOut)
async def edit(
    proposal_id: uuid.UUID,
    data: EditIn,
    request: Request,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    return await _decide(request, session, user_id, proposal_id, "edited", data.text, data.attachment)


@router.post("/suggestions/{proposal_id}/reject", response_model=ProposalOut)
async def reject(
    proposal_id: uuid.UUID,
    request: Request,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    return await _decide(request, session, user_id, proposal_id, "rejected")


@router.post("/suggestions/{proposal_id}/category", response_model=ProposalOut)
async def correct_category(
    proposal_id: uuid.UUID,
    data: CategoryIn,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    return await service.correct_category(session, user_id, proposal_id, data.category)


@router.put("/suggestions/{proposal_id}/feedback", response_model=ProposalOut)
async def give_feedback(
    proposal_id: uuid.UUID,
    data: FeedbackIn,
    request: Request,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    proposal = await service.rate(
        session, user_id, proposal_id, data.rating, data.tags, data.comment
    )
    event = await service.feedback_event(session, proposal)
    try:
        await broker.publish(request.app.state.exchange, event.type, event)
    except Exception as exc:  # noqa: BLE001
        # La note est gardee ; les consignes seront recalculees a la note suivante.
        logger.warning("consignes non publiees cause=%s", type(exc).__name__)
    return proposal


@router.get("/stats/training-data")
async def training_data(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    return await service.training_data(session, user_id)


@router.get("/stats")
async def stats(
    channel: str | None = None,
    category: str | None = None,
    days: int | None = Query(None, ge=1, le=366),
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await service.statistics(session, user_id, channel, days, category)
