"""Demande d'accord automatique : un seul message par personne, rien n'est lu par l'IA avant son OUI.

La reponse est reconnue ici, par simple comparaison de texte, sans IA.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from telethon import errors

from app import telegram
from app.models import ProcessedMessage, TelegramChat, TelegramConsentSettings, TelegramRequest

DAILY_LIMIT = 20
DEFAULT_MESSAGE = (
    "Bonjour, merci pour votre message. Pour vous répondre plus vite, j'utilise un assistant IA "
    "qui me propose des brouillons, que je relis avant de les envoyer. Acceptez-vous qu'il lise "
    "nos messages, y compris nos derniers échanges ?\n"
    "Répondez OUI ou NON. Vous pourrez écrire STOP à tout moment."
)
ACCEPTED = "Merci, c'est noté. Écrivez STOP si vous changez d'avis."
DECLINED = "C'est noté, l'assistant ne lira pas vos messages. Je vous réponds moi-même."
YES = {"oui", "oui merci", "oui d'accord", "oui je suis d'accord", "oui j'accepte", "yes", "نعم"}
NO = {"non", "non merci", "no", "لا", "stop"}

log = logging.getLogger("channels.telegram_consent")


def answer(text: str) -> str:
    return " ".join((text or "").replace("’", "'").lower().strip(" .!,\n\t").split())


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def say(client, entity, text: str) -> None:
    await client.send_message(entity, text, parse_mode=None, link_preview=False)


async def mark(session, account_id, chat_id: int, status: str) -> None:
    """Retient la decision : la personne ne sera plus sollicitee."""
    request = await session.get(TelegramRequest, (account_id, chat_id))
    if request is None:
        request = TelegramRequest(account_id=account_id, chat_id=chat_id, first_id=0)
        session.add(request)
    request.status = status


async def ask(client, session, account, settings, dialog) -> None:
    since = aware(settings.since)
    recent = await client.get_messages(dialog.entity, limit=10)
    incoming = [m.id for m in recent if not m.out and not m.action and m.date > since]
    if not incoming:
        return
    day_ago = datetime.now(timezone.utc) - timedelta(days=1)
    sent_today = await session.scalar(select(func.count()).select_from(TelegramRequest).where(
        TelegramRequest.account_id == account.id, TelegramRequest.first_id > 0,
        TelegramRequest.asked_at > day_ago))
    if sent_today >= DAILY_LIMIT:
        return
    # Enregistre AVANT l'envoi : en cas de doute, on ne renvoie jamais la demande.
    session.add(TelegramRequest(account_id=account.id, chat_id=dialog.entity.id,
                                first_id=min(incoming), status="pending"))
    await session.commit()
    await say(client, dialog.entity, settings.message)


async def read_answer(client, session, account, request: TelegramRequest, dialog) -> None:
    found = await client.get_messages(dialog.entity, min_id=request.first_id, limit=20, reverse=True)
    for message in found:
        if message.out:
            continue
        reply = answer(message.message)
        if reply in YES:
            request.status = "accepted"
            # Les messages envoyes avant le OUI seront traites, pas le OUI lui-meme.
            session.add(TelegramChat(account_id=account.id, chat_id=request.chat_id,
                                     last_id=request.first_id - 1))
            session.add(ProcessedMessage(account_id=account.id,
                                         external_id=f"{request.chat_id}-{message.id}"))
            await session.commit()
            await say(client, dialog.entity, ACCEPTED)
            return
        if reply in NO:
            request.status = "declined"
            await session.commit()
            await say(client, dialog.entity, DECLINED)
            return


async def process(client, session, account) -> None:
    settings = await session.get(TelegramConsentSettings, account.id)
    if settings is None or not settings.auto:
        return
    enabled = set(await session.scalars(
        select(TelegramChat.chat_id).where(TelegramChat.account_id == account.id)))
    for dialog in await client.get_dialogs(limit=30):
        if not telegram.is_person(dialog.entity) or dialog.entity.id in enabled:
            continue
        last = dialog.message
        if last is None or last.out or last.date <= aware(settings.since):
            continue
        request = await session.get(TelegramRequest, (account.id, dialog.entity.id))
        try:
            if request is None:
                await ask(client, session, account, settings, dialog)
            elif request.status == "pending":
                await read_answer(client, session, account, request, dialog)
        except errors.FloodWaitError:
            raise
        except (errors.RPCError, ConnectionError, TimeoutError) as exc:
            log.warning("demande d'accord en echec account_id=%s erreur=%s", account.id, type(exc).__name__)
