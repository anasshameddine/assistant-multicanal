import asyncio
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from telethon.tl.types import User

from app import telegram, telegram_poller
from app.db import Base
from app.models import ProcessedMessage, TelegramChat


def user(i, **k):
    return User(id=i, first_name=k.pop("first_name", "Ali"), **k)


def test_only_real_people_are_allowed():
    assert telegram.is_person(user(5))
    assert not telegram.is_person(user(6, bot=True))
    assert not telegram.is_person(user(777000))
    assert not telegram.is_person(user(7, is_self=True))
    assert not telegram.is_person(SimpleNamespace(id=8, title="Groupe"))
    assert telegram.display_name(user(9, first_name="<a@b>")) == "ab"
    assert [len(p) for p in telegram.split_text("x" * 4500)] == [4000, 500]


def test_only_new_incoming_messages_are_published(monkeypatch):
    def message(i, out=False):
        return SimpleNamespace(id=i, out=out, action=None, message=f"Bonjour {i}", photo=None,
                               document=None, date=datetime.now(timezone.utc))

    class Client:
        async def get_messages(self, entity, limit, min_id=0, max_id=0, reverse=False):
            if max_id:  # historique, du plus recent au plus ancien
                return [message(i) for i in (9, 8) if i < max_id]
            return [m for m in (message(10), message(11, out=True), message(12)) if m.id > min_id]

    async def person(client, chat_id):
        return user(chat_id)

    published = []

    async def publish(exchange, key, event):
        published.append(event.payload)

    monkeypatch.setattr(telegram, "person", person)
    monkeypatch.setattr(telegram_poller.broker, "publish", publish)

    async def main():
        engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool,
                                     execution_options={"schema_translate_map": {"channels": None}})
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all, tables=[
                TelegramChat.__table__, ProcessedMessage.__table__])
        account = SimpleNamespace(id=uuid.uuid4(), user_id=uuid.uuid4())
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            chat = TelegramChat(account_id=account.id, chat_id=42, last_id=9)
            session.add(chat)
            await session.commit()
            assert await telegram_poller.poll_chat(Client(), None, session, account, chat) == 2
            assert await telegram_poller.poll_chat(Client(), None, session, account, chat) == 0
            assert chat.last_id == 12
        await engine.dispose()

    asyncio.run(main())
    assert [p["external_id"] for p in published] == ["42-10", "42-12"]
    assert [h["text"] for h in published[0]["history"]] == ["Bonjour 8", "Bonjour 9"]
    assert published[0]["channel"] == "telegram" and published[0]["sender"] == "Ali"
