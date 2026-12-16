"""Domain models and value objects for the Personal Expense Tracker."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import Enum

_CENT = Decimal("0.01")


class TransactionType(str, Enum):
    """Supported financial transaction types."""

    INCOME = "income"
    EXPENSE = "expense"

    @classmethod
    def from_value(cls, value: str | TransactionType) -> TransactionType:
        """Parse a string or enum value into a ``TransactionType``."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Invalid transaction type: {value!r}")
        normalized = value.strip().lower()
        try:
            return cls(normalized)
        except ValueError as exc:
            raise ValueError(
                f"Transaction type must be 'income' or 'expense', got {value!r}."
            ) from exc


def parse_amount(value: Decimal | int | float | str) -> Decimal:
    """Parse and validate a positive monetary amount quantized to two decimal places."""
    if isinstance(value, bool):
        raise ValueError("Amount must be a positive number, not a boolean.")
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid monetary amount: {value!r}") from exc

    if not amount.is_finite():
        raise ValueError(f"Amount must be finite, got {value!r}.")

    quantized = amount.quantize(_CENT, rounding=ROUND_HALF_UP)
    if quantized <= Decimal("0.00"):
        raise ValueError("Amount must be greater than zero.")
    return quantized


def normalize_category(category: str) -> str:
    """Validate and normalize a transaction category label."""
    if not isinstance(category, str):
        raise ValueError("Category must be a string.")
    cleaned = " ".join(category.strip().split())
    if not cleaned:
        raise ValueError("Category cannot be empty.")
    return cleaned.title()


@dataclass(slots=True)
class Transaction:
    """Represents a single income or expense entry."""

    transaction_type: TransactionType
    amount: Decimal
    category: str
    description: str = ""
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    id: int | None = None

    def __post_init__(self) -> None:
        self.transaction_type = TransactionType.from_value(self.transaction_type)
        self.amount = parse_amount(self.amount)
        self.category = normalize_category(self.category)
        self.description = self.description.strip()
        if self.occurred_at.tzinfo is None:
            self.occurred_at = self.occurred_at.replace(tzinfo=timezone.utc)

    @property
    def is_income(self) -> bool:
        """Return ``True`` when the transaction represents income."""
        return self.transaction_type == TransactionType.INCOME

    @property
    def is_expense(self) -> bool:
        """Return ``True`` when the transaction represents an expense."""
        return self.transaction_type == TransactionType.EXPENSE


@dataclass(frozen=True, slots=True)
class FinancialSummary:
    """Aggregated totals, remaining balance, and category breakdowns."""

    total_income: Decimal
    total_expenses: Decimal
    balance: Decimal
    transaction_count: int
    income_by_category: dict[str, Decimal]
    expenses_by_category: dict[str, Decimal]
