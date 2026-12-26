import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from telethon.tl.types import User

from app import telegram_consent
from app.db import Base
from app.models import (ProcessedMessage, TelegramChat, TelegramConsentSettings,
                        TelegramRequest)

NOW = datetime.now(timezone.utc)


def message(i, text, out=False):
    return SimpleNamespace(id=i, out=out, action=None, message=text, date=NOW + timedelta(seconds=i))


class Client:
    def __init__(self, messages):
        self.messages, self.sent = messages, []

    async def get_dialogs(self, limit):
        return [SimpleNamespace(entity=User(id=42, first_name="Ali"), message=self.messages[-1])]

    async def get_messages(self, entity, limit, min_id=0, reverse=False):
        found = [m for m in self.messages if m.id > min_id]
        return found if reverse else found[::-1]

    async def send_message(self, entity, text, **kwargs):
        self.sent.append(text)
        self.messages.append(message(self.messages[-1].id + 1, text, out=True))


def run(replies):
    async def main():
        engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool,
                                     execution_options={"schema_translate_map": {"channels": None}})
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all, tables=[
                TelegramChat.__table__, ProcessedMessage.__table__,
                TelegramConsentSettings.__table__, TelegramRequest.__table__])
        account = SimpleNamespace(id=uuid.uuid4())
        client = Client([message(10, "Je veux un devis")])
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            session.add(TelegramConsentSettings(account_id=account.id, auto=True,
                                                message="Répondez OUI ou NON", since=NOW))
            await session.commit()
            await telegram_consent.process(client, session, account)
            await telegram_consent.process(client, session, account)
            for reply in replies:
                client.messages.append(message(client.messages[-1].id + 1, reply))
                await telegram_consent.process(client, session, account)
            chat = await session.scalar(select(TelegramChat))
            request = await session.scalar(select(TelegramRequest))
        await engine.dispose()
        return client.sent, chat, request

    return asyncio.run(main())


def test_one_request_and_nothing_enabled_without_answer():
    sent, chat, request = run(["peut-être", "ouais on verra"])
    assert sent == ["Répondez OUI ou NON"]
    assert chat is None and request.status == "pending"


def test_yes_enables_from_the_first_message():
    sent, chat, request = run(["Oui !"])
    assert sent[-1] == telegram_consent.ACCEPTED
    assert chat.last_id == 9 and request.status == "accepted"


def test_no_is_final():
    sent, chat, request = run(["NON", "oui"])
    assert sent == ["Répondez OUI ou NON", telegram_consent.DECLINED]
    assert chat is None and request.status == "declined"
