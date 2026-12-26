import base64
import os

# Valeurs factices : les tests ne se connectent a rien.
for name in ("RABBITMQ_DEFAULT_USER", "RABBITMQ_DEFAULT_PASS", "CHANNELS_DB_PASSWORD",
             "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"):
    os.environ.setdefault(name, "test")
os.environ.setdefault("JWT_SECRET", "x" * 40)
os.environ.setdefault("TOKEN_ENCRYPTION_KEY", base64.urlsafe_b64encode(b"0" * 32).decode())
