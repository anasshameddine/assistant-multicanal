"""Releve les seules conversations activees par l'utilisateur et publie message.received."""

import asyncio
import logging
import uuid

from sqlalchemy import select

from app import broker, telegram, telegram_consent
from app.config import settings
from app.db import SessionLocal
from app.events import Event
from app.models import ConnectedAccount, ProcessedMessage, TelegramChat

ROUTING_KEY = "message.received"
HISTORY = 10

log = logging.getLogger("channels.telegram_poller")


async def previous_messages(client, entity, message_id: int) -> list[dict]:
    """Derniers echanges avant ce message : contexte pour l'IA, non enregistre."""
    found = await client.get_messages(entity, max_id=message_id, limit=HISTORY)
    return [{"mine": bool(m.out), "text": m.message[:500]} for m in reversed(found) if m.message]


def build_payload(account, entity, message) -> dict:
    text = message.message or ""
    first_line = text.strip().splitlines()[0] if text.strip() else "Fichier reçu"
    return {
        "channel": "telegram",
        "account_id": str(account.id),
        "user_id": str(account.user_id),
        "external_id": f"{entity.id}-{message.id}",
        "thread_id": str(entity.id),
        "message_id_header": str(message.id),
        "sender": telegram.display_name(entity),
        "subject": first_line[:60],
        "body": text[:10000],
        "attachments": telegram.file_names(message),
    }


async def poll_chat(client, exchange, session, account, chat: TelegramChat) -> int:
    entity = await telegram.person(client, chat.chat_id)
    found = await client.get_messages(entity, min_id=chat.last_id, limit=20, reverse=True)
    published = 0
    for message in found:
        external_id = f"{entity.id}-{message.id}"
        if not message.out and telegram_consent.answer(message.message) == "stop":
            # La personne retire son accord : plus rien n'est lu.
            await telegram_consent.mark(session, account.id, chat.chat_id, "declined")
            await session.delete(chat)
            await session.commit()
            await telegram_consent.say(client, entity, telegram_consent.DECLINED)
            break
        if not message.out and not message.action:
            if await session.get(ProcessedMessage, (account.id, external_id)) is None:
                event = Event(id=uuid.uuid5(account.id, external_id), type=ROUTING_KEY,
                              payload=build_payload(account, entity, message))
                event.payload["history"] = await previous_messages(client, entity, message.id)
                await broker.publish(exchange, ROUTING_KEY, event)
                session.add(ProcessedMessage(account_id=account.id, external_id=external_id))
                published += 1
                log.info("message publie event_id=%s account_id=%s", event.id, account.id)
        chat.last_id = max(chat.last_id, message.id)
        await session.commit()
    return published


async def poll_account(exchange, account: ConnectedAccount) -> None:
    async with SessionLocal() as session:
        client = await telegram.client_for(account)
        await telegram_consent.process(client, session, account)
        chats = list(await session.scalars(
            select(TelegramChat).where(TelegramChat.account_id == account.id)))
        for chat in chats:
            try:
                await poll_chat(client, exchange, session, account, chat)
            except telegram.NotAllowed:
                log.warning("conversation ignoree account_id=%s", account.id)


async def poll_once(exchange) -> None:
    async with SessionLocal() as session:
        accounts = list(await session.scalars(select(ConnectedAccount).where(
            ConnectedAccount.channel == "telegram", ConnectedAccount.status == "active")))
    for account in accounts:
        try:
            await poll_account(exchange, account)
        except (telegram.SessionLost, *telegram.REVOKED):
            async with SessionLocal() as session:
                stored = await session.get(ConnectedAccount, account.id)
                stored.status = "revoked"
                await session.commit()
            log.warning("session perdue account_id=%s", account.id)
        except Exception as exc:  # noqa: BLE001
            log.warning("releve en echec account_id=%s erreur=%s", account.id, type(exc).__name__)


async def run(exchange) -> None:
    if not telegram.configured():
        log.info("Telegram non configure : releve inactive")
        return
    while True:
        try:
            await poll_once(exchange)
        except Exception as exc:  # noqa: BLE001
            log.warning("cycle Telegram en echec erreur=%s", type(exc).__name__)
        await asyncio.sleep(settings.telegram_poll_seconds)
