import asyncio
import base64
import os

import httpx

# Valeurs factices : le module de lecture charge la configuration a l'import.
for name in (
    "RABBITMQ_DEFAULT_USER", "RABBITMQ_DEFAULT_PASS", "CHANNELS_DB_PASSWORD", "JWT_SECRET",
    "TOKEN_ENCRYPTION_KEY", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
):
    os.environ.setdefault(name, "x" * 44)

from app import gmail_reader  # noqa: E402


def test_attachment_is_fetched_on_demand():
    encoded = base64.urlsafe_b64encode(b"%PDF contenu").decode().rstrip("=")
    message = {
        "payload": {
            "parts": [
                {"filename": "CV.pdf", "mimeType": "application/pdf", "body": {"attachmentId": "a1"}}
            ]
        }
    }

    def handler(request):
        if request.url.path.endswith("/attachments/a1"):
            return httpx.Response(200, json={"data": encoded})
        return httpx.Response(200, json=message)

    async def scenario(index):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await gmail_reader.get_attachment(client, "jeton", "m1", index)

    assert asyncio.run(scenario(0)) == ("CV.pdf", b"%PDF contenu")
    assert asyncio.run(scenario(1)) is None
