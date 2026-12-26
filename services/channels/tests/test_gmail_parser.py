import base64

from app.gmail_parser import MAX_BODY_CHARS, parse_message


def part(mime, text, filename=""):
    data = base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")
    return {"mimeType": mime, "filename": filename, "body": {"data": data}}


def message(*parts, headers=()):
    return {
        "id": "m1",
        "threadId": "t1",
        "payload": {
            "mimeType": "multipart/mixed",
            "headers": [{"name": k, "value": v} for k, v in headers],
            "body": {},
            "parts": list(parts),
        },
    }


def test_headers_and_plain_text():
    result = parse_message(
        message(
            part("text/plain", "Bonjour\r\nMerci"),
            headers=[("From", "a@b.com"), ("Subject", "Devis"), ("Message-ID", "<1@x>")],
        )
    )
    assert result["sender"] == "a@b.com"
    assert result["subject"] == "Devis"
    assert result["message_id_header"] == "<1@x>"
    assert result["body"] == "Bonjour\nMerci"


def test_html_fallback():
    result = parse_message(message(part("text/html", "<style>x{}</style><p>Salut &amp; merci</p>")))
    assert result["body"] == "Salut & merci"


def test_attachment_is_ignored():
    result = parse_message(
        message(part("text/plain", "secret", filename="a.txt"), part("text/plain", "corps"))
    )
    assert result["body"] == "corps"


def test_body_is_truncated():
    result = parse_message(message(part("text/plain", "a" * (MAX_BODY_CHARS + 5))))
    assert len(result["body"]) == MAX_BODY_CHARS


def test_attachment_names_without_content():
    logo = part("image/png", "x", "logo.png")
    logo["headers"] = [{"name": "Content-Disposition", "value": "inline"}]
    result = parse_message(
        message(part("text/plain", "Voici mon CV"), part("application/pdf", "secret", "CV.pdf"), logo)
    )
    assert result["attachments"] == ["CV.pdf"]
    assert result["body"] == "Voici mon CV"
