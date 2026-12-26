import os

# Valeurs factices : les tests ne se connectent a rien.
os.environ.setdefault("RABBITMQ_DEFAULT_USER", "test")
os.environ.setdefault("RABBITMQ_DEFAULT_PASS", "test")
os.environ.setdefault("AI_DB_PASSWORD", "test")
os.environ.setdefault("JWT_SECRET", "x" * 40)
