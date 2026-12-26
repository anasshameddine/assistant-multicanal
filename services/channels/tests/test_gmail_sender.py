import base64
from email import message_from_bytes

import pytest

from app.gmail_sender import build_reply


def decode(raw):
    return message_from_bytes(base64.urlsafe_b64decode(raw))


def test_reply_stays_in_thread():
    message = decode(build_reply("Client <client@example.com>", "Devis", "Bonjour", "<abc@x>"))
    assert message["To"] == "client@example.com"
    assert message["Subject"] == "Re: Devis"
    assert message["In-Reply-To"] == "<abc@x>"


def test_headers_cannot_be_injected():
    message = decode(build_reply("a@example.com", "Objet\r\nBcc: pirate@example.com", "x", None))
    assert message["Bcc"] is None


def test_invalid_recipient_is_refused():
    with pytest.raises(ValueError):
        build_reply("personne", "Objet", "x", None)
