"""Connexion du compte Telegram, conversations privees et accord par personne."""

import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Path, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from telethon import errors

from app import telegram, telegram_consent
from app.crypto import encrypt_json
from app.db import get_session
from app.errors import ApiError
from app.models import ConnectedAccount, TelegramChat, TelegramConsentSettings, TelegramRequest
from app.security import get_current_user_id

router = APIRouter(prefix="/api/v1/channels/telegram", tags=["telegram"])

LOGIN_SECONDS = 300
MAX_TRIES = 5
_pending: dict[uuid.UUID, dict] = {}
ChatId = Path(ge=1, le=2**62)


class PhoneIn(BaseModel):
    phone: str = Field(pattern=r"^\+[0-9]{8,15}$")


class CodeIn(BaseModel):
    code: str = Field(pattern=r"^[0-9]{4,8}$")


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


class ConsentIn(BaseModel):
    consent: bool


class AutoConsentIn(BaseModel):
    auto: bool
    message: str = Field(min_length=20, max_length=1000)


async def _abandon(user_id: uuid.UUID) -> None:
    pending = _pending.pop(user_id, None)
    if pending:
        await pending["client"].disconnect()


async def _attempt(user_id: uuid.UUID) -> dict:
    pending = _pending.get(user_id)
    if pending is None or time.monotonic() > pending["until"] or pending["tries"] >= MAX_TRIES:
        await _abandon(user_id)
        raise ApiError(409, "login_expired", "Demande expirée : recommencez avec votre numéro")
    pending["tries"] += 1
    return pending


async def _finish(session: AsyncSession, user_id: uuid.UUID, client) -> dict:
    me = await client.get_me()
    account = await session.scalar(select(ConnectedAccount).where(
        ConnectedAccount.user_id == user_id, ConnectedAccount.channel == "telegram",
        ConnectedAccount.external_id == str(me.id)))
    if account is None:
        account = ConnectedAccount(user_id=user_id, channel="telegram", external_id=str(me.id))
        session.add(account)
    account.label = telegram.display_name(me)  # jamais le numero de telephone
    account.credentials_encrypted = encrypt_json({"session": client.session.save()})
    account.status = "active"
    await session.commit()
    _pending.pop(user_id, None)
    await client.disconnect()
    return {"status": "connected"}


@router.get("/status")
async def status(user_id: uuid.UUID = Depends(get_current_user_id)) -> dict:
    return {"configured": telegram.configured()}


@router.post("/login/start")
async def start(data: PhoneIn, user_id: uuid.UUID = Depends(get_current_user_id)) -> dict:
    if not telegram.configured():
        raise ApiError(503, "telegram_not_configured", "Telegram n'est pas configuré sur le serveur")
    await _abandon(user_id)
    client = telegram.new_client()
    try:
        await client.connect()
        sent = await client.send_code_request(data.phone)
    except errors.PhoneNumberInvalidError:
        await client.disconnect()
        raise ApiError(400, "bad_phone", "Numéro refusé par Telegram")
    except errors.FloodWaitError as exc:
        await client.disconnect()
        raise ApiError(429, "flood", f"Telegram demande d'attendre {exc.seconds} secondes")
    except Exception:  # noqa: BLE001
        await client.disconnect()
        raise ApiError(502, "telegram_unreachable", "Telegram n'a pas répondu (vérifiez api_id et api_hash)")
    _pending[user_id] = {"client": client, "phone": data.phone, "hash": sent.phone_code_hash,
                         "until": time.monotonic() + LOGIN_SECONDS, "tries": 0}
    return {"status": "code_sent"}


@router.post("/login/code")
async def code(data: CodeIn, user_id: uuid.UUID = Depends(get_current_user_id),
               session: AsyncSession = Depends(get_session)) -> dict:
    pending = await _attempt(user_id)
    client = pending["client"]
    try:
        await client.sign_in(pending["phone"], data.code, phone_code_hash=pending["hash"])
    except errors.SessionPasswordNeededError:
        pending["tries"] = 0
        return {"status": "password_needed"}
    except (errors.PhoneCodeInvalidError, errors.PhoneCodeExpiredError):
        raise ApiError(400, "bad_code", "Code incorrect ou expiré")
    except Exception:  # noqa: BLE001
        raise ApiError(502, "telegram_error", "Connexion refusée par Telegram")
    return await _finish(session, user_id, client)


@router.post("/login/password")
async def password(data: PasswordIn, user_id: uuid.UUID = Depends(get_current_user_id),
                   session: AsyncSession = Depends(get_session)) -> dict:
    pending = await _attempt(user_id)
    try:
        await pending["client"].sign_in(password=data.password)
    except errors.PasswordHashInvalidError:
        raise ApiError(400, "bad_password", "Mot de passe incorrect")
    except Exception:  # noqa: BLE001
        raise ApiError(502, "telegram_error", "Connexion refusée par Telegram")
    return await _finish(session, user_id, pending["client"])


async def current_account(user_id: uuid.UUID = Depends(get_current_user_id),
                          session: AsyncSession = Depends(get_session)) -> ConnectedAccount:
    account = await session.scalar(select(ConnectedAccount).where(
        ConnectedAccount.user_id == user_id, ConnectedAccount.channel == "telegram",
        ConnectedAccount.status == "active"))
    if account is None:
        raise ApiError(404, "not_connected", "Aucun compte Telegram connecté")
    return account


async def _telegram(account: ConnectedAccount, action):
    """Execute une action sur le compte et traduit les erreurs."""
    try:
        return await action(await telegram.client_for(account))
    except telegram.NotAllowed:
        raise ApiError(404, "not_found", "Conversation introuvable")
    except (telegram.SessionLost, *telegram.REVOKED):
        raise ApiError(409, "reconnect_needed", "Reconnectez Telegram dans « Mes comptes »")
    except errors.FloodWaitError as exc:
        raise ApiError(429, "flood", f"Telegram demande d'attendre {exc.seconds} secondes")
    except (errors.RPCError, ConnectionError, TimeoutError):
        raise ApiError(502, "telegram_error", "Telegram n'a pas répondu")


@router.get("/chats")
async def chats(account: ConnectedAccount = Depends(current_account),
                session: AsyncSession = Depends(get_session)) -> list[dict]:
    enabled = set(await session.scalars(
        select(TelegramChat.chat_id).where(TelegramChat.account_id == account.id)))
    found = await _telegram(account, telegram.private_chats)
    requests = await session.execute(select(TelegramRequest.chat_id, TelegramRequest.status).where(
        TelegramRequest.account_id == account.id))
    states = dict(requests.all())
    return [{**chat, "enabled": chat["chat_id"] in enabled, "consent": states.get(chat["chat_id"])}
            for chat in found]


@router.get("/consent-settings")
async def consent_settings(account: ConnectedAccount = Depends(current_account),
                           session: AsyncSession = Depends(get_session)) -> dict:
    saved = await session.get(TelegramConsentSettings, account.id)
    if saved is None:
        return {"auto": False, "message": telegram_consent.DEFAULT_MESSAGE}
    return {"auto": saved.auto, "message": saved.message}


@router.put("/consent-settings", status_code=204)
async def save_consent_settings(data: AutoConsentIn,
                                account: ConnectedAccount = Depends(current_account),
                                session: AsyncSession = Depends(get_session)) -> Response:
    if "OUI" not in data.message:
        raise ApiError(400, "no_question", "Le message doit demander de répondre OUI ou NON")
    saved = await session.get(TelegramConsentSettings, account.id)
    now = datetime.now(timezone.utc)
    if saved is None:
        session.add(TelegramConsentSettings(account_id=account.id, auto=data.auto,
                                            message=data.message, since=now))
    else:
        # Seuls les messages recus apres l'activation declenchent une demande.
        if data.auto and not saved.auto:
            saved.since = now
        saved.auto, saved.message = data.auto, data.message
    await session.commit()
    return Response(status_code=204)


@router.get("/chats/{chat_id}/messages")
async def messages(chat_id: int = ChatId,
                   account: ConnectedAccount = Depends(current_account)) -> list[dict]:
    return await _telegram(account, lambda client: telegram.history(client, chat_id))


@router.post("/chats/{chat_id}/send", status_code=204)
async def send(data: TextIn, chat_id: int = ChatId,
               account: ConnectedAccount = Depends(current_account)) -> Response:
    await _telegram(account, lambda client: telegram.send(client, chat_id, data.text))
    return Response(status_code=204)


@router.put("/chats/{chat_id}/suggestions", status_code=204)
async def enable(data: ConsentIn, chat_id: int = ChatId,
                 account: ConnectedAccount = Depends(current_account),
                 session: AsyncSession = Depends(get_session)) -> Response:
    if not data.consent:
        raise ApiError(400, "consent_required", "L'accord de la personne est obligatoire")

    async def latest(client):
        entity = await telegram.person(client, chat_id)
        found = await client.get_messages(entity, limit=1)
        return found[0].id if found else 0

    # Seuls les messages recus APRES l'activation seront traites.
    last_id = await _telegram(account, latest)
    if await session.get(TelegramChat, (account.id, chat_id)) is None:
        session.add(TelegramChat(account_id=account.id, chat_id=chat_id, last_id=last_id))
        await telegram_consent.mark(session, account.id, chat_id, "accepted")
        await session.commit()
    return Response(status_code=204)


@router.delete("/chats/{chat_id}/suggestions", status_code=204)
async def disable(chat_id: int = ChatId,
                  account: ConnectedAccount = Depends(current_account),
                  session: AsyncSession = Depends(get_session)) -> Response:
    chat = await session.get(TelegramChat, (account.id, chat_id))
    if chat:
        await session.delete(chat)
        await telegram_consent.mark(session, account.id, chat_id, "declined")
        await session.commit()
    return Response(status_code=204)
