import os

# Valeurs factices : les tests ne se connectent a rien.
os.environ.setdefault("RABBITMQ_DEFAULT_USER", "test")
os.environ.setdefault("RABBITMQ_DEFAULT_PASS", "test")
