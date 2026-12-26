import asyncio

import pytest

from app import routes
from app.config import settings
from app.errors import ApiError
from app.schemas import RegisterIn


def test_unknown_address_cannot_register(monkeypatch):
    monkeypatch.setattr(settings, "google_allowed_emails", "moi@example.com")
    body = RegisterIn(email="intrus@example.com", password="MotDePasse-Solide-123")
    with pytest.raises(ApiError) as error:
        asyncio.run(routes.register(body, session=None))
    assert error.value.status_code == 400
