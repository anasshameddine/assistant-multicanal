"""Appels a l'API Gmail pour la lecture."""
import base64

import httpx

from app.config import settings
from app.gmail_oauth import TOKEN_URL
from app.gmail_parser import attachment_parts

API = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
MAX_PAGES = 5
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024


class AccessRevoked(Exception):
    """Google refuse le refresh token : il faut reconnecter le compte."""


async def refresh_access_token(client: httpx.AsyncClient, refresh_token: str) -> str:
    response = await client.post(
        TOKEN_URL,
        data={
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    if response.status_code == 400 and response.json().get("error") == "invalid_grant":
        raise AccessRevoked
    response.raise_for_status()
    return response.json()["access_token"]


async def list_message_ids(client: httpx.AsyncClient, token: str, after: int) -> list[str]:
    """Identifiants des messages recus depuis la connexion du compte, du plus ancien au plus recent."""
    params = {"q": f"in:inbox -from:me after:{after}", "maxResults": 100}
    ids: list[str] = []
    for _ in range(MAX_PAGES):
        response = await client.get(
            API, params=params, headers={"Authorization": f"Bearer {token}"}
        )
        response.raise_for_status()
        data = response.json()
        ids += [m["id"] for m in data.get("messages", [])]
        if "nextPageToken" not in data:
            break
        params["pageToken"] = data["nextPageToken"]
    return ids[::-1]


async def get_message(client: httpx.AsyncClient, token: str, message_id: str) -> dict:
    response = await client.get(
        f"{API}/{message_id}",
        params={"format": "full"},
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    return response.json()


async def get_thread(client: httpx.AsyncClient, token: str, thread_id: str) -> list[dict]:
    response = await client.get(
        f"{API.rsplit('/', 1)[0]}/threads/{thread_id}",
        params={"format": "full"},
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    return response.json().get("messages", [])


class AttachmentTooLarge(Exception):
    """Fichier trop gros pour passer par l'application."""


async def get_attachment(
    client: httpx.AsyncClient, token: str, message_id: str, index: int
) -> tuple[str, bytes] | None:
    """(nom, contenu) lu chez Google a la demande ; rien n'est conserve."""
    message = await get_message(client, token, message_id)
    parts = attachment_parts(message.get("payload", {}))[:10]
    if not 0 <= index < len(parts):
        return None
    name, part = parts[index]
    body = part.get("body", {})
    if body.get("size", 0) > MAX_ATTACHMENT_BYTES:
        raise AttachmentTooLarge
    data = body.get("data")
    if data is None and body.get("attachmentId"):
        response = await client.get(
            f"{API}/{message_id}/attachments/{body['attachmentId']}",
            headers={"Authorization": f"Bearer {token}"},
        )
        response.raise_for_status()
        data = response.json().get("data")
    content = base64.urlsafe_b64decode((data or "") + "=" * (-len(data or "") % 4))
    return name, content
