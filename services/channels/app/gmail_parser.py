"""Transforme un message de l'API Gmail en champs simples (sans reseau ni configuration)."""
import base64
import html
import re

MAX_BODY_CHARS = 10_000


def _decode(data: str) -> str:
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")


def _find_part(part: dict, mime_type: str) -> str:
    """Cherche recursivement la premiere partie texte du type demande (hors pieces jointes)."""
    data = part.get("body", {}).get("data")
    if part.get("mimeType") == mime_type and data and not part.get("filename"):
        return _decode(data)
    for child in part.get("parts", []):
        found = _find_part(child, mime_type)
        if found:
            return found
    return ""


def _html_to_text(source: str) -> str:
    source = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", source)
    source = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", source)
    return html.unescape(re.sub(r"<[^>]+>", " ", source))


def attachment_parts(part: dict) -> list[tuple[str, dict]]:
    """(nom, partie MIME) des fichiers joints ; les images integrees sont ignorees."""
    headers = {h["name"].lower(): h["value"] for h in part.get("headers", [])}
    name = " ".join(str(part.get("filename") or "").split())[:200]
    inline_image = str(part.get("mimeType", "")).startswith("image/") and headers.get(
        "content-disposition", ""
    ).lower().startswith("inline")
    found = [(name, part)] if name and not inline_image else []
    for child in part.get("parts", []):
        found += attachment_parts(child)
    return found


def parse_message(message: dict) -> dict:
    payload = message.get("payload", {})
    headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}

    body = _find_part(payload, "text/plain")
    if not body:
        body = _html_to_text(_find_part(payload, "text/html"))
    body = re.sub(r"[ \t]+", " ", body.replace("\r\n", "\n")).strip()

    return {
        "external_id": message["id"],
        "thread_id": message.get("threadId", ""),
        "message_id_header": headers.get("message-id", ""),
        "sender": headers.get("from", ""),
        "subject": headers.get("subject", ""),
        "body": body[:MAX_BODY_CHARS],
        "attachments": [name for name, _ in attachment_parts(payload)[:10]],
    }


def thread_history(messages: list[dict], current_id: str, limit: int = 6) -> list[dict]:
    """Echanges precedents du fil, du plus ancien au plus recent, sans les citations."""
    history = []
    for message in messages:
        if message.get("id") == current_id:
            break
        lines = parse_message(message)["body"].split("\n")
        text = "\n".join(line for line in lines if not line.lstrip().startswith(">")).strip()
        if text:
            history.append({"mine": "SENT" in message.get("labelIds", []), "text": text[:500]})
    return history[-limit:]
