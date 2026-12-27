"""Contrats d'evenements : ce qu'un service publie doit etre compris par le suivant.

Chaque service a son propre paquet "app" : on le charge a la demande.
Usage, depuis la racine : python -m pytest tests -q
"""
import asyncio
import base64
import importlib
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

for name in ("RABBITMQ_DEFAULT_USER", "RABBITMQ_DEFAULT_PASS", "AI_DB_PASSWORD",
             "SUGGESTIONS_DB_PASSWORD", "CHANNELS_DB_PASSWORD",
             "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"):
    os.environ.setdefault(name, "test")
os.environ.setdefault("JWT_SECRET", "x" * 40)
os.environ.setdefault("TOKEN_ENCRYPTION_KEY", base64.urlsafe_b64encode(b"0" * 32).decode())


def load(service: str, module: str):
    for loaded in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[loaded]
    sys.path.insert(0, str(ROOT / "services" / service))
    try:
        return importlib.import_module(f"app.{module}")
    finally:
        sys.path.pop(0)


def received() -> dict:
    """message.received, tel que le publie channels."""
    parser = load("channels", "gmail_parser")
    data = base64.urlsafe_b64encode(b"Bonjour, quel est votre tarif ?").decode()
    message = parser.parse_message({
        "id": "m1", "threadId": "t1",
        "payload": {"mimeType": "text/plain", "body": {"data": data}, "headers": [
            {"name": "From", "value": "Sara <sara@example.com>"},
            {"name": "Subject", "value": "Devis"}]},
    })
    events = load("channels", "events")
    return events.Event(type="message.received", payload={
        "channel": "gmail", "account_id": str(uuid.uuid4()), "user_id": str(uuid.uuid4()), **message,
    }).model_dump(mode="json")


def proposed(source: dict) -> dict:
    """proposal.created, tel que le publie ai."""

    async def generator(*args, **kwargs):
        return "Bonjour", "modele"

    payload = source["payload"]
    result = load("ai", "triage_rules").triage(payload["sender"], payload["subject"], payload["body"])
    proposals = load("ai", "proposals")
    return asyncio.run(proposals.build_proposal(source, result, generator=generator)).model_dump(mode="json")


def test_proposal_is_understood_by_suggestions_and_notification():
    source = received()
    event = proposed(source)
    assert event["type"] == "proposal.created"
    assert event["correlation_id"] == source["correlation_id"]
    needed = {"user_id", "account_id", "channel", "external_id", "thread_id", "sender",
              "subject", "body", "category", "urgency", "needs_reply", "proposed_reply"}
    assert needed <= set(event["payload"])
    assert event["payload"]["triage_version"] == "regles"
    # Ce que lit le bot de notification.
    assert {"suspicious", "needs_reply", "proposed_reply", "user_id"} <= set(event["payload"])


def test_decision_is_understood_by_channels():
    service = load("suggestions", "service")
    models = sys.modules["app.models"]
    proposal = models.Proposal(
        id=uuid.uuid4(), user_id=uuid.uuid4(), account_id=uuid.uuid4(), channel="gmail",
        external_id="m1", thread_id="t1", message_id_header="<a@b>", sender="sara@example.com",
        subject="Devis", status="accepted", final_text="Bonjour", correlation_id="c1",
    )
    event = service.decision_event(proposal)
    assert event.type == "decision.made"
    needed = {"proposal_id", "user_id", "account_id", "channel", "thread_id",
              "message_id_header", "to", "subject", "decision", "text"}
    assert needed <= set(event.payload)


def test_services_share_the_same_categories():
    ai = load("ai", "triage_rules").CATEGORIES
    suggestions = load("suggestions", "schemas").CATEGORIES
    assert set(ai) == set(suggestions)
