import os

# Valeurs factices : les tests utilisent SQLite en memoire.
os.environ.setdefault("RABBITMQ_DEFAULT_USER", "test")
os.environ.setdefault("RABBITMQ_DEFAULT_PASS", "test")
os.environ.setdefault("SUGGESTIONS_DB_PASSWORD", "test")
os.environ.setdefault("JWT_SECRET", "x" * 40)
