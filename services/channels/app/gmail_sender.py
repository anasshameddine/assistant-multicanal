"""Envoi d'une reponse validee, dans le fil d'origine."""

import base64
from email.message import EmailMessage
from email.utils import parseaddr

import httpx

SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


def _one_line(value: str | None) -> str:
    return " ".join((value or "").split())


def build_reply(to: str, subject: str, text: str, message_id_header: str | None) -> str:
    """Message MIME encode en base64url. Leve ValueError si le destinataire est inutilisable."""
    address = parseaddr(_one_line(to))[1]
    if "@" not in address:
        raise ValueError("destinataire invalide")
    message = EmailMessage()
    message["To"] = address
    subject = _one_line(subject)
    message["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    reference = _one_line(message_id_header)
    if reference:
        message["In-Reply-To"] = reference
        message["References"] = reference
    message.set_content(text)
    return base64.urlsafe_b64encode(message.as_bytes()).decode()


async def send(client: httpx.AsyncClient, token: str, raw: str, thread_id: str | None) -> None:
    body = {"raw": raw}
    if thread_id:
        body["threadId"] = thread_id
    response = await client.post(
        SEND_URL, json=body, headers={"Authorization": f"Bearer {token}"}
    )
    response.raise_for_status()
