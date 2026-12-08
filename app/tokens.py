"""Single-token SQLite store with 0600 permissions. Never render or log tokens."""
import os
import sqlite3
import time
from pathlib import Path


class TokenStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS token (id INTEGER PRIMARY KEY CHECK (id = 1),"
            " access_token TEXT NOT NULL, username TEXT, user_id TEXT,"
            " expires_at REAL, created_at REAL NOT NULL)"
        )
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        return conn

    def save(self, access_token: str, username: str | None = None,
             user_id: str | None = None, expires_in: float | None = None) -> None:
        now = time.time()
        expires = now + expires_in if expires_in else None
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO token VALUES (1, ?, ?, ?, ?, ?)",
                (access_token, username, user_id, expires, now),
            )

    def load(self) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT access_token, username, user_id, expires_at FROM token WHERE id = 1"
            ).fetchone()
        if not row:
            return None
        return {"access_token": row[0], "username": row[1], "user_id": row[2],
                "expires_at": row[3]}

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM token")

    def exists(self) -> bool:
        return self.load() is not None
