"""Database abstraction and SQLite persistence for transactions."""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Self

from .models import Transaction, TransactionType

_CENTS_MULTIPLIER = Decimal("100")


class TransactionRepository(ABC):
    """Abstract repository defining persistence operations for transactions."""

    @abstractmethod
    def add(self, transaction: Transaction) -> Transaction:
        """Persist a new transaction and return it with its assigned ID."""

    @abstractmethod
    def get_by_id(self, transaction_id: int) -> Transaction | None:
        """Return a transaction by ID, or ``None`` if not found."""

    @abstractmethod
    def list_all(
        self,
        transaction_type: TransactionType | None = None,
        category: str | None = None,
    ) -> list[Transaction]:
        """Return persisted transactions ordered from newest to oldest."""

    @abstractmethod
    def list_categories(
        self,
        transaction_type: TransactionType | None = None,
    ) -> list[str]:
        """Return distinct category names stored in the repository."""

    @abstractmethod
    def delete(self, transaction_id: int) -> bool:
        """Delete a transaction by ID. Returns ``True`` if a row was removed."""

    @abstractmethod
    def close(self) -> None:
        """Release any underlying database resources."""


class SQLiteTransactionRepository(TransactionRepository):
    """SQLite-backed implementation of :class:`TransactionRepository`."""

    _CREATE_TABLE_SQL = """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_type TEXT NOT NULL CHECK (transaction_type IN ('income', 'expense')),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            category TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            occurred_at TEXT NOT NULL
        );
    """

    _CREATE_INDEXES_SQL = (
        "CREATE INDEX IF NOT EXISTS idx_transactions_type ON transactions (transaction_type);",
        "CREATE INDEX IF NOT EXISTS idx_transactions_category ON transactions (category);",
        "CREATE INDEX IF NOT EXISTS idx_transactions_occurred_at ON transactions (occurred_at);",
    )

    def __init__(self, db_path: str | Path = "expenses.db") -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self._db_path)
        self._connection.row_factory = sqlite3.Row
        self._initialize_schema()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.close()

    def _initialize_schema(self) -> None:
        with self._connection:
            self._connection.execute(self._CREATE_TABLE_SQL)
            for statement in self._CREATE_INDEXES_SQL:
                self._connection.execute(statement)

    def add(self, transaction: Transaction) -> Transaction:
        amount_cents = self._to_cents(transaction.amount)
        with self._connection:
            cursor = self._connection.execute(
                """
                INSERT INTO transactions (
                    transaction_type,
                    amount_cents,
                    category,
                    description,
                    occurred_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    transaction.transaction_type.value,
                    amount_cents,
                    transaction.category,
                    transaction.description,
                    transaction.occurred_at.isoformat(),
                ),
            )
        return Transaction(
            id=cursor.lastrowid,
            transaction_type=transaction.transaction_type,
            amount=transaction.amount,
            category=transaction.category,
            description=transaction.description,
            occurred_at=transaction.occurred_at,
        )

    def get_by_id(self, transaction_id: int) -> Transaction | None:
        row = self._connection.execute(
            """
            SELECT id, transaction_type, amount_cents, category, description, occurred_at
            FROM transactions
            WHERE id = ?
            """,
            (transaction_id,),
        ).fetchone()
        return self._row_to_transaction(row) if row is not None else None

    def list_all(
        self,
        transaction_type: TransactionType | None = None,
        category: str | None = None,
    ) -> list[Transaction]:
        query = (
            "SELECT id, transaction_type, amount_cents, category, description, occurred_at "
            "FROM transactions"
        )
        clauses: list[str] = []
        params: list[object] = []

        if transaction_type is not None:
            clauses.append("transaction_type = ?")
            params.append(transaction_type.value)
        if category is not None:
            clauses.append("LOWER(category) = LOWER(?)")
            params.append(category.strip())

        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY occurred_at DESC, id DESC"

        rows = self._connection.execute(query, params).fetchall()
        return [self._row_to_transaction(row) for row in rows]

    def list_categories(
        self,
        transaction_type: TransactionType | None = None,
    ) -> list[str]:
        query = "SELECT DISTINCT category FROM transactions"
        params: list[object] = []
        if transaction_type is not None:
            query += " WHERE transaction_type = ?"
            params.append(transaction_type.value)
        query += " ORDER BY category ASC"

        rows = self._connection.execute(query, params).fetchall()
        return [str(row["category"]) for row in rows]

    def delete(self, transaction_id: int) -> bool:
        with self._connection:
            cursor = self._connection.execute(
                "DELETE FROM transactions WHERE id = ?",
                (transaction_id,),
            )
        return cursor.rowcount > 0

    def close(self) -> None:
        self._connection.close()

    @staticmethod
    def _to_cents(amount: Decimal) -> int:
        return int((amount * _CENTS_MULTIPLIER).to_integral_exact())

    @staticmethod
    def _from_cents(amount_cents: int) -> Decimal:
        return (Decimal(amount_cents) / _CENTS_MULTIPLIER).quantize(Decimal("0.01"))

    @classmethod
    def _row_to_transaction(cls, row: sqlite3.Row) -> Transaction:
        return Transaction(
            id=int(row["id"]),
            transaction_type=TransactionType(row["transaction_type"]),
            amount=cls._from_cents(int(row["amount_cents"])),
            category=str(row["category"]),
            description=str(row["description"]),
            occurred_at=datetime.fromisoformat(str(row["occurred_at"])),
        )
