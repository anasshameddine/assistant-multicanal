"""Appels a l'API Gmail pour la lecture."""
import httpx

from app.config import settings
from app.gmail_oauth import TOKEN_URL

API = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
MAX_PAGES = 5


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
