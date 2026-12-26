import asyncio
import uuid

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import service
from app.db import Base
from app.errors import ApiError

USER_A, USER_B = uuid.uuid4(), uuid.uuid4()


def make_event(needs_reply=True, reply="Bonjour"):
    return {
        "id": str(uuid.uuid4()),
        "type": "proposal.created",
        "correlation_id": "abc",
        "payload": {
            "user_id": str(USER_A),
            "account_id": str(uuid.uuid4()),
            "channel": "gmail",
            "external_id": uuid.uuid4().hex,
            "sender": "client@example.com",
            "category": "support_cours",
            "urgency": "normal",
            "needs_reply": needs_reply,
            "proposed_reply": reply,
        },
    }


def run(scenario):
    async def main():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            poolclass=StaticPool,
            execution_options={"schema_translate_map": {"suggestions": None}},
        )
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            await scenario(session)
        await engine.dispose()

    asyncio.run(main())


def test_same_event_is_stored_once():
    async def scenario(session):
        event = make_event()
        assert await service.store_proposal(session, event) is True
        assert await service.store_proposal(session, event) is False

    run(scenario)


def test_second_decision_gets_409():
    async def scenario(session):
        event = make_event()
        await service.store_proposal(session, event)
        pid = uuid.UUID(event["id"])
        done = await service.decide(session, USER_A, pid, "accepted")
        assert done.final_text == "Bonjour"
        with pytest.raises(ApiError) as error:
            await service.decide(session, USER_A, pid, "rejected")
        assert error.value.status_code == 409

    run(scenario)


def test_other_user_gets_404():
    async def scenario(session):
        event = make_event()
        await service.store_proposal(session, event)
        with pytest.raises(ApiError) as error:
            await service.decide(session, USER_B, uuid.UUID(event["id"]), "accepted")
        assert error.value.status_code == 404

    run(scenario)


def test_stats_and_sent_status():
    async def scenario(session):
        event = make_event()
        await service.store_proposal(session, event)
        await service.store_proposal(session, make_event(needs_reply=False, reply=None))
        pid = uuid.UUID(event["id"])
        await service.decide(session, USER_A, pid, "edited", "Autre texte")
        assert await service.mark_sent(session, {"payload": {"proposal_id": str(pid)}})
        stats = await service.statistics(session, USER_A)
        assert (stats["total"], stats["edited"], stats["pending"]) == (2, 1, 0)

    run(scenario)


def test_file_name_is_kept_but_not_its_content():
    async def scenario(session):
        event = make_event()
        await service.store_proposal(session, event)
        pid = uuid.UUID(event["id"])
        proposal = await service.decide(session, USER_A, pid, "accepted", attachment_name="CV.pdf")
        assert proposal.reply_attachment == "CV.pdf"
        sent = service.decision_event(proposal, {"name": "CV.pdf", "content": "eA=="})
        assert sent.payload["attachment"]["content"] == "eA=="
        assert await service.mark_failed(session, {"payload": {"proposal_id": str(pid)}})
        await session.refresh(proposal)
        assert proposal.reply_attachment is None

    run(scenario)
