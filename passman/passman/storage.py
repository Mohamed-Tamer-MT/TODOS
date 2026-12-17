"""SQLite persistence. Only ever sees ciphertext for secrets."""
import os
import sqlite3
from pathlib import Path

from .domain import EncryptedRecord

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    salt BLOB NOT NULL,
    verifier BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS credentials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    website TEXT NOT NULL,
    blob BLOB NOT NULL
);
"""


class SQLiteRepository:
    def __init__(self, path: Path):
        # Create the file as owner-only before SQLite opens it (POSIX).
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        self._db = sqlite3.connect(path)
        self._db.execute("PRAGMA secure_delete = ON")
        self._db.executescript(SCHEMA)

    def load_meta(self) -> tuple[bytes, bytes] | None:
        return self._db.execute("SELECT salt, verifier FROM meta").fetchone()

    def save_meta(self, salt: bytes, verifier: bytes) -> None:
        with self._db:
            self._db.execute("INSERT INTO meta VALUES (1, ?, ?)", (salt, verifier))

    def add(self, website: str, blob: bytes) -> int:
        with self._db:
            cur = self._db.execute(
                "INSERT INTO credentials (website, blob) VALUES (?, ?)", (website, blob)
            )
        return cur.lastrowid

    def search(self, term: str) -> list[EncryptedRecord]:
        rows = self._db.execute(
            "SELECT id, website, blob FROM credentials "
            "WHERE instr(lower(website), lower(?)) > 0 ORDER BY website, id",
            (term,),
        )
        return [EncryptedRecord(*row) for row in rows]

    def delete(self, record_id: int) -> bool:
        with self._db:
            cur = self._db.execute("DELETE FROM credentials WHERE id = ?", (record_id,))
        return cur.rowcount > 0

    def close(self) -> None:
        self._db.close()
