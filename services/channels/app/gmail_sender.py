"""Envoi d'une reponse validee, dans le fil d'origine."""

import base64
import json
import mimetypes
import uuid
from email.message import EmailMessage
from email.utils import parseaddr

import httpx

SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
UPLOAD_URL = (
    "https://www.googleapis.com/upload/gmail/v1/users/me/messages/send?uploadType=multipart"
)


def _one_line(value: str | None) -> str:
    return " ".join((value or "").split())


def build_reply(
    to: str, subject: str, text: str, message_id_header: str | None,
    attachment: dict | None = None,
) -> str:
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
    if attachment:
        name = _one_line(str(attachment["name"]))
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        maintype, subtype = mime.split("/", 1)
        if maintype not in ("application", "image", "audio", "video"):
            maintype, subtype = "application", "octet-stream"
        message.add_attachment(
            base64.b64decode(attachment["content"], validate=True),
            maintype=maintype,
            subtype=subtype,
            filename=name,
        )
    return base64.urlsafe_b64encode(message.as_bytes()).decode()


async def send(client: httpx.AsyncClient, token: str, raw: str, thread_id: str | None) -> None:
    body = {"raw": raw}
    if thread_id:
        body["threadId"] = thread_id
    response = await client.post(
        SEND_URL, json=body, headers={"Authorization": f"Bearer {token}"}
    )
    response.raise_for_status()


async def send_with_file(
    client: httpx.AsyncClient, token: str, raw: str, thread_id: str | None
) -> None:
    """Envoi par le point d'entree "upload" de Gmail, prevu pour les messages volumineux."""
    boundary = uuid.uuid4().hex
    metadata = json.dumps({"threadId": thread_id} if thread_id else {})
    content = (
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{metadata}\r\n"
        f"--{boundary}\r\nContent-Type: message/rfc822\r\n\r\n"
    ).encode() + base64.urlsafe_b64decode(raw) + f"\r\n--{boundary}--".encode()
    response = await client.post(
        UPLOAD_URL,
        content=content,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/related; boundary={boundary}",
        },
    )
    response.raise_for_status()
