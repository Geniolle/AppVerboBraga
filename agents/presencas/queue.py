"""Fila offline em SQLite; payloads cifrados com Fernet (a chave nunca vai para o ficheiro)."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from cryptography.fernet import Fernet


class OutboxQueue:
    def __init__(self, path: Path, key: bytes):
        self._fernet = Fernet(key)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, payload BLOB NOT NULL)"
        )
        self._db.commit()

    def put(self, kind: str, payload: bytes) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO outbox (kind, payload) VALUES (?, ?)", (kind, self._fernet.encrypt(payload)))

    def peek(self, limit: int) -> list[tuple[int, str, bytes]]:
        with self._lock:
            rows = self._db.execute("SELECT id, kind, payload FROM outbox ORDER BY id LIMIT ?", (limit,)).fetchall()
        return [(i, k, self._fernet.decrypt(p)) for i, k, p in rows]

    def ack(self, ids: list[int]) -> None:
        with self._lock, self._db:
            self._db.executemany("DELETE FROM outbox WHERE id = ?", [(i,) for i in ids])

    def close(self) -> None:
        self._db.close()
