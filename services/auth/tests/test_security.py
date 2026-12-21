import time

import jwt

from app.config import settings
from app.security import (
    DUMMY_HASH,
    ISSUER,
    create_access_token,
    hash_password,
    verify_password,
)


async def test_hash_is_argon2id_and_not_plaintext():
    hashed = await hash_password("MotDePasse-Solide-123")
    assert hashed.startswith("$argon2id$")
    assert "MotDePasse" not in hashed


async def test_verify_password_good_and_bad():
    hashed = await hash_password("MotDePasse-Solide-123")
    assert await verify_password(hashed, "MotDePasse-Solide-123") is True
    assert await verify_password(hashed, "autre-mot-de-passe") is False


async def test_verify_password_invalid_hash_returns_false():
    assert await verify_password("pas-un-hash", "x") is False


async def test_dummy_hash_never_matches():
    assert await verify_password(DUMMY_HASH, "MotDePasse-Solide-123") is False


def test_access_token_claims():
    token = create_access_token("user-123")
    claims = jwt.decode(
        token, settings.jwt_secret, algorithms=["HS256"], issuer=ISSUER
    )
    assert claims["sub"] == "user-123"
    assert claims["exp"] > time.time()
    assert claims["exp"] - claims["iat"] == settings.jwt_expire_minutes * 60
