import jwt

from app.config import settings
from app.security import ISSUER
from tests.conftest import GOOD_PASSWORD


async def test_health(client):
    r = await client.get("/api/v1/auth/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service": "auth"}


async def test_register_ok_returns_no_password(client, email):
    r = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": GOOD_PASSWORD}
    )
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == email
    assert "id" in body
    assert "password" not in r.text
    assert "hash" not in r.text


async def test_register_duplicate_is_400(client, email):
    payload = {"email": email, "password": GOOD_PASSWORD}
    assert (await client.post("/api/v1/auth/register", json=payload)).status_code == 201
    r = await client.post("/api/v1/auth/register", json=payload)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "registration_failed"


async def test_register_short_password_is_400(client, email):
    r = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "court"}
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "validation_error"


async def test_validation_error_does_not_echo_input(client):
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": "pas-un-email", "password": "SecretAFuite-123"},
    )
    assert r.status_code == 400
    assert "SecretAFuite-123" not in r.text


async def test_login_ok_returns_valid_jwt(client, email):
    created = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": GOOD_PASSWORD}
    )
    r = await client.post(
        "/api/v1/auth/token", json={"email": email, "password": GOOD_PASSWORD}
    )
    assert r.status_code == 200
    data = r.json()
    assert data["token_type"] == "bearer"
    claims = jwt.decode(
        data["access_token"], settings.jwt_secret, algorithms=["HS256"], issuer=ISSUER
    )
    assert claims["sub"] == created.json()["id"]


async def test_login_email_is_case_insensitive(client, email):
    await client.post(
        "/api/v1/auth/register", json={"email": email, "password": GOOD_PASSWORD}
    )
    r = await client.post(
        "/api/v1/auth/token",
        json={"email": email.upper(), "password": GOOD_PASSWORD},
    )
    assert r.status_code == 200


async def test_wrong_password_and_unknown_email_give_same_401(client, email):
    await client.post(
        "/api/v1/auth/register", json={"email": email, "password": GOOD_PASSWORD}
    )
    wrong = await client.post(
        "/api/v1/auth/token", json={"email": email, "password": "mauvais-mot-de-passe"}
    )
    unknown = await client.post(
        "/api/v1/auth/token",
        json={"email": "pytest-inconnu@example.com", "password": "mauvais-mot-de-passe"},
    )
    assert wrong.status_code == 401
    assert unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_account_locked_after_five_failures(client, email):
    await client.post(
        "/api/v1/auth/register", json={"email": email, "password": GOOD_PASSWORD}
    )
    for _ in range(settings.max_failed_attempts):
        r = await client.post(
            "/api/v1/auth/token", json={"email": email, "password": "mauvais-mot-de-passe"}
        )
        assert r.status_code == 401
    locked = await client.post(
        "/api/v1/auth/token", json={"email": email, "password": GOOD_PASSWORD}
    )
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) > 0
    assert locked.json()["error"]["code"] == "account_locked"
