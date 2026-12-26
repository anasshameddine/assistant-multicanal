"""Releve periodiquement les boites Gmail connectees et publie message.received."""
import asyncio
import logging
import uuid

import httpx
from sqlalchemy import select

from app import broker, gmail_reader
from app.config import settings
from app.crypto import decrypt_json
from app.db import SessionLocal
from app.events import Event
from app.gmail_parser import parse_message, thread_history
from app.models import ConnectedAccount, ProcessedMessage

ROUTING_KEY = "message.received"
MAX_PER_CYCLE = 50

log = logging.getLogger("channels.poller")


async def poll_account(client, exchange, session, account: ConnectedAccount) -> int:
    refresh_token = decrypt_json(account.credentials_encrypted)["refresh_token"]
    token = await gmail_reader.refresh_access_token(client, refresh_token)
    ids = await gmail_reader.list_message_ids(
        client, token, int(account.created_at.timestamp())
    )
    if not ids:
        return 0

    result = await session.execute(
        select(ProcessedMessage.external_id).where(
            ProcessedMessage.account_id == account.id,
            ProcessedMessage.external_id.in_(ids),
        )
    )
    seen = set(result.scalars().all())
    new_ids = [i for i in ids if i not in seen][:MAX_PER_CYCLE]

    for message_id in new_ids:
        message = parse_message(await gmail_reader.get_message(client, token, message_id))
        # Le contexte du fil aide la reponse ; son absence ne bloque rien.
        try:
            thread = await gmail_reader.get_thread(client, token, message["thread_id"])
            message["history"] = thread_history(thread, message_id)
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            log.warning("fil illisible account_id=%s erreur=%s", account.id, type(exc).__name__)
        # Identifiant deterministe : une republication garde le meme id (idempotence).
        event = Event(
            id=uuid.uuid5(account.id, message_id),
            type=ROUTING_KEY,
            payload={
                "channel": "gmail",
                "account_id": str(account.id),
                "user_id": str(account.user_id),
                **message,
            },
        )
        await broker.publish(exchange, ROUTING_KEY, event)
        session.add(ProcessedMessage(account_id=account.id, external_id=message_id))
        await session.commit()
        log.info("message publie event_id=%s account_id=%s", event.id, account.id)
    return len(new_ids)


async def poll_once(exchange) -> None:
    async with SessionLocal() as session:
        result = await session.execute(
            select(ConnectedAccount).where(
                ConnectedAccount.channel == "gmail",
                ConnectedAccount.status == "active",
            )
        )
        accounts = list(result.scalars().all())

    async with httpx.AsyncClient(timeout=15) as client:
        for account in accounts:
            # Une session par compte : l'echec d'un compte ne bloque pas les autres.
            async with SessionLocal() as session:
                try:
                    await poll_account(client, exchange, session, account)
                except gmail_reader.AccessRevoked:
                    stored = await session.get(ConnectedAccount, account.id)
                    stored.status = "revoked"
                    await session.commit()
                    log.warning("acces revoque account_id=%s", account.id)
                except Exception as exc:  # noqa: BLE001
                    # Type de l'erreur seulement : pas de contenu ni de jeton dans les logs.
                    log.warning(
                        "releve en echec account_id=%s erreur=%s",
                        account.id,
                        type(exc).__name__,
                    )


async def run(exchange) -> None:
    log.info("releve Gmail toutes les %s s", settings.gmail_poll_seconds)
    while True:
        try:
            await poll_once(exchange)
        except Exception as exc:  # noqa: BLE001
            log.warning("cycle de releve en echec erreur=%s", type(exc).__name__)
        await asyncio.sleep(settings.gmail_poll_seconds)
