import asyncio
import uuid

import jwt
import pytest

from app.bot import Bot
from app.config import settings
from app.security import ISSUER
from app.store import Store

USER, CHAT, STRANGER = str(uuid.uuid4()), 100, 200


@pytest.fixture
def world():
    store, sent, decisions = Store(":memory:"), [], []

    async def telegram(method, **params):
        sent.append((method, params))

    async def suggestions(path, token, body):
        claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"], issuer=ISSUER)
        decisions.append((path, claims["sub"], body))
        return 200

    bot = Bot(store, telegram, suggestions)
    run(bot.handle(message(f"/start {store.new_code(USER)}")))
    return bot, store, sent, decisions


def run(coroutine):
    return asyncio.run(coroutine)


def message(text, chat=CHAT, kind="private"):
    return {"message": {"chat": {"id": chat, "type": kind}, "text": text}}


def press(data, chat=CHAT):
    return {"callback_query": {"id": "1", "data": data, "message": {"chat": {"id": chat}}}}


def proposal(**extra):
    return {"id": str(uuid.uuid4()), "payload": {
        "user_id": USER, "needs_reply": True, "channel": "gmail",
        "sender": "a@b.com", "subject": "Devis", "body": "Bonjour", "proposed_reply": "Oui", **extra}}


def buttons(sent):
    return [b["text"] for b in sent[-1][1]["reply_markup"]["inline_keyboard"][0]]


def test_notification_once_with_three_buttons(world):
    bot, _, sent, _ = world
    event = proposal()
    assert run(bot.notify(event)) is True
    assert buttons(sent) == ["Accepter", "Modifier", "Refuser"]
    assert run(bot.notify(event)) is False


def test_suspicious_message_cannot_be_accepted_in_one_tap(world):
    bot, _, sent, _ = world
    run(bot.notify(proposal(suspicious=True)))
    assert buttons(sent) == ["Modifier", "Refuser"]


def test_accept_and_edit_act_as_the_linked_user(world):
    bot, _, _, decisions = world
    event = proposal()
    run(bot.notify(event))
    run(bot.handle(press(f"a:{event['id']}")))
    run(bot.handle(press(f"e:{event['id']}")))
    run(bot.handle(message("Ma version")))
    assert decisions == [
        (f"/suggestions/{event['id']}/accept", USER, {}),
        (f"/suggestions/{event['id']}/edit", USER, {"text": "Ma version"}),
    ]


def test_stranger_cannot_decide(world):
    bot, _, _, decisions = world
    event = proposal()
    run(bot.notify(event))
    run(bot.handle(press(f"a:{event['id']}", STRANGER)))
    run(bot.handle(message("envoie", STRANGER)))
    run(bot.handle(press("a:pas-un-identifiant")))
    assert decisions == []


def test_link_code_is_single_use(world):
    _, store, _, _ = world
    code = store.new_code(USER)
    assert store.link(code, CHAT) is True
    assert store.link(code, STRANGER) is False
    assert store.link("inconnu", STRANGER) is False
