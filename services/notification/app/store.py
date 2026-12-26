"""Liaisons compte <-> conversation du bot, dans un petit fichier SQLite.

Aucun contenu de message n'est conserve ici : seulement des identifiants.
"""
import hashlib
import secrets
import sqlite3
import time

CODE_SECONDS = 600


class Store:
    def __init__(self, path: str) -> None:
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS codes (hash TEXT PRIMARY KEY, user_id TEXT, expires REAL);"
            "CREATE TABLE IF NOT EXISTS links (user_id TEXT PRIMARY KEY, chat_id INTEGER UNIQUE);"
            "CREATE TABLE IF NOT EXISTS sent (proposal_id TEXT PRIMARY KEY, chat_id INTEGER);"
            "CREATE TABLE IF NOT EXISTS edits (chat_id INTEGER PRIMARY KEY, proposal_id TEXT);"
        )

    def _one(self, query: str, *values):
        row = self.db.execute(query, values).fetchone()
        return row[0] if row else None

    def new_code(self, user_id: str) -> str:
        code = secrets.token_urlsafe(16)
        self.db.execute("DELETE FROM codes WHERE user_id = ? OR expires < ?", (user_id, time.time()))
        self.db.execute(
            "INSERT INTO codes VALUES (?, ?, ?)", (_hash(code), user_id, time.time() + CODE_SECONDS)
        )
        return code

    def link(self, code: str, chat_id: int) -> bool:
        """Code a usage unique, valable dix minutes."""
        user_id = self._one(
            "SELECT user_id FROM codes WHERE hash = ? AND expires >= ?", _hash(code), time.time()
        )
        if user_id is None:
            return False
        self.db.execute("DELETE FROM codes WHERE hash = ?", (_hash(code),))
        self.db.execute("DELETE FROM links WHERE chat_id = ? OR user_id = ?", (chat_id, user_id))
        self.db.execute("INSERT INTO links VALUES (?, ?)", (user_id, chat_id))
        return True

    def unlink(self, user_id: str) -> None:
        self.db.execute("DELETE FROM links WHERE user_id = ?", (user_id,))

    def chat_of(self, user_id: str) -> int | None:
        return self._one("SELECT chat_id FROM links WHERE user_id = ?", user_id)

    def user_of(self, chat_id: int) -> str | None:
        return self._one("SELECT user_id FROM links WHERE chat_id = ?", chat_id)

    def already_sent(self, proposal_id: str) -> bool:
        return self._one("SELECT 1 FROM sent WHERE proposal_id = ?", proposal_id) is not None

    def mark_sent(self, proposal_id: str, chat_id: int) -> None:
        self.db.execute("INSERT OR IGNORE INTO sent VALUES (?, ?)", (proposal_id, chat_id))

    def was_sent_to(self, proposal_id: str, chat_id: int) -> bool:
        return self._one("SELECT chat_id FROM sent WHERE proposal_id = ?", proposal_id) == chat_id

    def start_edit(self, chat_id: int, proposal_id: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO edits VALUES (?, ?)", (chat_id, proposal_id))

    def take_edit(self, chat_id: int) -> str | None:
        proposal_id = self._one("SELECT proposal_id FROM edits WHERE chat_id = ?", chat_id)
        self.db.execute("DELETE FROM edits WHERE chat_id = ?", (chat_id,))
        return proposal_id


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()
