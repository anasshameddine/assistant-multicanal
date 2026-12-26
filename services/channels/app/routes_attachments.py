"""Telechargement d'une piece jointe a la demande : elle transite, elle n'est pas stockee."""
import uuid
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import gmail_reader, telegram
from app.crypto import decrypt_json
from app.db import get_session
from app.errors import ApiError
from app.models import ConnectedAccount, ProcessedMessage
from app.security import get_current_user_id

router = APIRouter(prefix="/api/v1/channels", tags=["attachments"])


@router.get("/accounts/{account_id}/messages/{external_id}/attachments/{index}")
async def download_attachment(
    account_id: uuid.UUID,
    external_id: str = Path(pattern=r"^[A-Za-z0-9_-]{1,64}$"),
    index: int = Path(ge=0, le=9),
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> Response:
    # Compte de l'utilisateur ET message deja releve : pas d'acces au reste de la boite.
    account = await session.scalar(
        select(ConnectedAccount)
        .join(ProcessedMessage, ProcessedMessage.account_id == ConnectedAccount.id)
        .where(
            ConnectedAccount.id == account_id,
            ConnectedAccount.user_id == user_id,
            ProcessedMessage.external_id == external_id,
        )
    )
    if account is None:
        raise ApiError(404, "not_found", "Piece jointe introuvable")
    if account.channel == "telegram":
        return _file_response(await _telegram_file(account, external_id, index))
    refresh_token = decrypt_json(account.credentials_encrypted)["refresh_token"]
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            token = await gmail_reader.refresh_access_token(client, refresh_token)
            found = await gmail_reader.get_attachment(client, token, external_id, index)
    except gmail_reader.AccessRevoked:
        raise ApiError(409, "reconnect_needed", "Reconnectez la boite Gmail")
    except gmail_reader.AttachmentTooLarge:
        raise ApiError(413, "too_large", "Fichier trop gros : ouvrez-le dans Gmail")
    except httpx.HTTPError:
        raise ApiError(502, "google_unreachable", "Gmail n'a pas fourni le fichier")
    if found is None:
        raise ApiError(404, "not_found", "Piece jointe introuvable")
    return _file_response(found)


async def _telegram_file(account, external_id: str, index: int) -> tuple[str, bytes]:
    try:
        chat_id, message_id = (int(x) for x in external_id.split("-"))
        client = await telegram.client_for(account)
        found = await telegram.download(client, chat_id, message_id) if index == 0 else None
    except OverflowError:
        raise ApiError(413, "too_large", "Fichier trop gros : ouvrez-le dans Telegram")
    except Exception:  # noqa: BLE001
        raise ApiError(502, "telegram_error", "Telegram n'a pas fourni le fichier")
    if found is None:
        raise ApiError(404, "not_found", "Piece jointe introuvable")
    return found


def _file_response(found: tuple[str, bytes]) -> Response:
    name, content = found
    return Response(
        content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
