import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import service
from app.db import Base
from app.errors import ApiError
from app.models import Proposal
from app.schemas import FeedbackIn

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


def test_statistics_can_be_filtered():
    async def scenario(session):
        gmail, telegram = make_event(), make_event()
        telegram["payload"].update(channel="telegram", category="demande_devis", urgency="high")
        for event in (gmail, telegram):
            await service.store_proposal(session, event)
        await service.decide(session, USER_A, uuid.UUID(gmail["id"]), "accepted")

        everything = await service.statistics(session, USER_A, days=7)
        assert everything["total"] == 2 and everything["previous_total"] == 0
        assert everything["by_channel"] == {"gmail": 1, "telegram": 1}
        assert everything["channels"]["gmail"]["acceptance_rate"] == 1.0
        assert everything["per_day"][0]["counts"] == {"gmail": 1, "telegram": 1}

        only = await service.statistics(session, USER_A, channel="telegram")
        assert (only["total"], only["pending"], only["urgent_pending"]) == (1, 1, 1)
        assert only["previous_total"] is None
        assert (await service.statistics(session, USER_A, category="demande_devis"))["total"] == 1
        assert (await service.statistics(session, USER_B))["total"] == 0

    run(scenario)


def test_category_correction_feeds_training_data_of_its_owner_only():
    async def scenario(session):
        event = make_event()
        await service.store_proposal(session, event)
        proposal_id = uuid.UUID(event["id"])
        with pytest.raises(ApiError):
            await service.correct_category(session, USER_B, proposal_id, "examen")
        await service.correct_category(session, USER_A, proposal_id, "examen")
        data = await service.training_data(session, USER_A)
        assert [d["category"] for d in data] == ["examen"]
        assert await service.training_data(session, USER_B) == []

    run(scenario)


def test_drift_alert_when_recent_acceptance_drops():
    async def scenario(session):
        old = service.now() - timedelta(days=30)
        for i in range(30):
            event = make_event()
            await service.store_proposal(session, event)
            proposal = await session.get(Proposal, uuid.UUID(event["id"]))
            recent = i < 10
            proposal.status = "rejected" if recent else "sent"
            proposal.final_text = None if recent else proposal.proposed_reply
            proposal.decided_at = service.now() if recent else old
        await session.commit()
        result = await service.drift(session, USER_A)
        assert result["alert"] is True and result["recent"] == 0
        assert (await service.drift(session, USER_B))["alert"] is False

    run(scenario)


def test_rating_is_saved_counted_and_owned():
    async def scenario(session):
        event = make_event()
        event["payload"]["prompt_version"] = "abc12345"
        await service.store_proposal(session, event)
        proposal_id = uuid.UUID(event["id"])

        with pytest.raises(ApiError) as other:
            await service.rate(session, USER_B, proposal_id, 5, [], "")
        assert other.value.status_code == 404

        await service.rate(session, USER_A, proposal_id, 2, ["too_long"], " bof ")
        await service.rate(session, USER_A, proposal_id, 4, ["tone"], "")
        feedback = (await service.statistics(session, USER_A))["feedback"]
        assert feedback == {
            "count": 1, "mean": 4.0, "tags": {"tone": 1},
            "by_prompt": {"abc12345": {"count": 1, "mean": 4.0}},
        }

    run(scenario)


def test_nothing_to_rate_without_a_proposed_reply():
    async def scenario(session):
        event = make_event(reply=None)
        await service.store_proposal(session, event)
        with pytest.raises(ApiError) as error:
            await service.rate(session, USER_A, uuid.UUID(event["id"]), 3, [], "")
        assert error.value.status_code == 409

    run(scenario)


@pytest.mark.parametrize("data", [{"rating": 0}, {"rating": 6}, {"rating": 3, "tags": ["autre"]}])
def test_invalid_rating_is_refused(data):
    with pytest.raises(ValueError):
        FeedbackIn(**data)


def test_a_tag_checked_twice_becomes_a_rule():
    async def scenario(session):
        ids = []
        for _ in range(2):
            event = make_event()
            await service.store_proposal(session, event)
            ids.append(uuid.UUID(event["id"]))
        first = await service.rate(session, USER_A, ids[0], 2, ["too_long", "tone"], "")
        assert (await service.feedback_event(session, first)).payload["tags"] == []
        second = await service.rate(session, USER_A, ids[1], 3, ["too_long"], "secret")
        event = await service.feedback_event(session, second)
        assert event.type == "feedback.updated"
        assert event.payload == {"user_id": str(USER_A), "channel": "gmail", "tags": ["too_long"]}

    run(scenario)
