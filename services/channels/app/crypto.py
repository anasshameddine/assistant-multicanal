import json

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

# Une cle invalide fait echouer le demarrage du service (comportement voulu).
_fernet = Fernet(settings.token_encryption_key.encode())


def encrypt_json(data: dict) -> str:
    return _fernet.encrypt(json.dumps(data).encode()).decode()


def decrypt_json(token: str) -> dict:
    try:
        return json.loads(_fernet.decrypt(token.encode()))
    except InvalidToken as exc:
        raise ValueError("Identifiants chiffres illisibles") from exc
