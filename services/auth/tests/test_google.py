import time

import jwt
import pytest

from app import google
from app.config import settings
from app.errors import ApiError


def _token(**changes):
    claims = {
        "iss": "https://accounts.google.com",
        "aud": "client-test",
        "exp": time.time() + 60,
        "email": "Prof@Example.com",
        "email_verified": True,
        "sub": "123",
    }
    claims.update(changes)
    return jwt.encode(claims, "x" * 40, algorithm="HS256")


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", "client-test")


def test_valid_id_token():
    assert google.email_from_id_token(_token()) == ("prof@example.com", "123")


@pytest.mark.parametrize(
    "changes",
    [{"aud": "autre"}, {"iss": "https://pirate.example"}, {"exp": 1}, {"email_verified": False}],
)
def test_bad_id_token_is_refused(changes):
    with pytest.raises(ApiError):
        google.email_from_id_token(_token(**changes))


def test_state_is_bound_to_the_browser():
    state = google.build_state("nonce-du-navigateur")
    google.check_state(state, "nonce-du-navigateur")
    for cookie in (None, "autre-navigateur"):
        with pytest.raises(ApiError):
            google.check_state(state, cookie)
