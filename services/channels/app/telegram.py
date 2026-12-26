"""Client Telegram (compte utilisateur, Telethon).

Regles : discussions privees avec des personnes seulement ; jamais le compte de service
« Telegram » (il recoit les codes de connexion) ; aucun mot de passe ni code conserve.
"""

import asyncio
import io
import logging
import uuid

from telethon import TelegramClient, errors
from telethon.sessions import StringSession
from telethon.tl.types import User

from app.config import settings
from app.crypto import decrypt_json
from app.models import ConnectedAccount

SERVICE_IDS = {777000, 42777}  # comptes officiels de Telegram
MAX_MESSAGE = 4000
MAX_CAPTION = 1000
MAX_FILE_BYTES = 25 * 1024 * 1024
REVOKED = (errors.AuthKeyUnregisteredError, errors.SessionRevokedError,
           errors.UserDeactivatedError, errors.UserDeactivatedBanError)

log = logging.getLogger("channels.telegram")
logging.getLogger("telethon").setLevel(logging.WARNING)

_clients: dict[uuid.UUID, TelegramClient] = {}
_lock = asyncio.Lock()


class NotAllowed(Exception):
    """Conversation inexistante, groupe, canal, robot ou compte officiel."""


class SessionLost(Exception):
    """La session n'est plus valide : il faut reconnecter le compte."""


def configured() -> bool:
    return settings.telegram_api_id.strip().isdigit() and bool(settings.telegram_api_hash.strip())


def new_client(session: str = "") -> TelegramClient:
    return TelegramClient(
        StringSession(session), int(settings.telegram_api_id), settings.telegram_api_hash.strip(),
        receive_updates=False, device_model="Assistant multicanal",
    )


async def client_for(account: ConnectedAccount) -> TelegramClient:
    """Une seule connexion par compte, reutilisee."""
    async with _lock:
        client = _clients.get(account.id)
        if client is None:
            client = new_client(decrypt_json(account.credentials_encrypted)["session"])
            _clients[account.id] = client
        if not client.is_connected():
            await client.connect()
        if not await client.is_user_authorized():
            _clients.pop(account.id, None)
            await client.disconnect()
            raise SessionLost
    return client


async def forget(account: ConnectedAccount) -> None:
    """Deconnexion demandee : la session est aussi fermee chez Telegram."""
    try:
        client = await client_for(account)
        await client.log_out()
    except Exception as exc:  # noqa: BLE001
        log.warning("fermeture de session impossible cause=%s", type(exc).__name__)
    _clients.pop(account.id, None)


def is_person(entity) -> bool:
    return (isinstance(entity, User) and not entity.bot and not entity.is_self
            and not entity.deleted and not getattr(entity, "support", False)
            and entity.id not in SERVICE_IDS)


def display_name(entity) -> str:
    name = " ".join(p for p in (entity.first_name, entity.last_name) if p) or "Sans nom"
    # Le nom sert d'expediteur : pas de caracteres qui le feraient lire comme une adresse.
    return "".join(c for c in name if c not in '<>@"' and c.isprintable())[:100] or "Sans nom"


async def person(client, chat_id: int):
    try:
        entity = await client.get_entity(chat_id)
    except ValueError:
        # Apres un redemarrage, la liste des discussions recharge les identifiants.
        await client.get_dialogs(limit=200)
        try:
            entity = await client.get_entity(chat_id)
        except ValueError:
            raise NotAllowed from None
    if not is_person(entity):
        raise NotAllowed
    return entity


async def private_chats(client, limit: int = 100) -> list[dict]:
    return [
        {"chat_id": d.entity.id, "name": display_name(d.entity), "unread": d.unread_count}
        for d in await client.get_dialogs(limit=limit) if is_person(d.entity)
    ]


def file_names(message) -> list[str]:
    if message.photo:
        return ["photo.jpg"]
    if not message.document:
        return []
    if message.sticker:
        return []
    name = message.file.name
    if not name:
        name = ("message_vocal" if message.voice else "fichier") + (message.file.ext or "")
    return [name[:200]]


async def history(client, chat_id: int, limit: int = 20) -> list[dict]:
    entity = await person(client, chat_id)
    found = await client.get_messages(entity, limit=limit)
    return [
        {"id": m.id, "mine": bool(m.out), "text": m.message or "", "date": m.date.isoformat(),
         "files": file_names(m)}
        for m in reversed(found) if not m.action
    ]


def split_text(text: str) -> list[str]:
    return [text[i:i + MAX_MESSAGE] for i in range(0, len(text), MAX_MESSAGE)]


async def send(client, chat_id: int, text: str, attachment: tuple[str, bytes] | None = None) -> None:
    """Texte brut, sans mise en forme interpretee."""
    entity = await person(client, chat_id)
    caption = None
    if attachment and len(text) <= MAX_CAPTION:
        caption = text
    else:
        for part in split_text(text):
            await client.send_message(entity, part, parse_mode=None, link_preview=False)
    if attachment:
        name, content = attachment
        stream = io.BytesIO(content)
        stream.name = name
        await client.send_file(entity, stream, caption=caption, parse_mode=None, force_document=True)


async def download(client, chat_id: int, message_id: int) -> tuple[str, bytes] | None:
    entity = await person(client, chat_id)
    message = await client.get_messages(entity, ids=message_id)
    names = file_names(message) if message else []
    if not names:
        return None
    if (message.file.size or 0) > MAX_FILE_BYTES:
        raise OverflowError
    return names[0], await client.download_media(message, file=bytes)
