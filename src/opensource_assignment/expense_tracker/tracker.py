"""Business logic layer for the Personal Expense Tracker."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal

from .models import (
    FinancialSummary,
    Transaction,
    TransactionType,
    normalize_category,
    parse_amount,
)
from .repository import TransactionRepository

_ZERO = Decimal("0.00")


class ExpenseTracker:
    """Coordinates financial rules, categorization, and summary calculations.

    All persistence is delegated to an injected :class:`TransactionRepository`,
    keeping business logic decoupled from database details.
    """

    DEFAULT_INCOME_CATEGORIES: tuple[str, ...] = (
        "Salary",
        "Freelance",
        "Investments",
        "Gift",
        "Other",
    )
    DEFAULT_EXPENSE_CATEGORIES: tuple[str, ...] = (
        "Food",
        "Housing",
        "Utilities",
        "Transportation",
        "Healthcare",
        "Entertainment",
        "Shopping",
        "Other",
    )

    def __init__(self, repository: TransactionRepository) -> None:
        self._repository = repository

    def add_income(
        self,
        amount: Decimal | int | float | str,
        category: str,
        description: str = "",
        occurred_at: datetime | None = None,
    ) -> Transaction:
        """Record a new income transaction."""
        return self.add_transaction(
            transaction_type=TransactionType.INCOME,
            amount=amount,
            category=category,
            description=description,
            occurred_at=occurred_at,
        )

    def add_expense(
        self,
        amount: Decimal | int | float | str,
        category: str,
        description: str = "",
        occurred_at: datetime | None = None,
    ) -> Transaction:
        """Record a new expense transaction."""
        return self.add_transaction(
            transaction_type=TransactionType.EXPENSE,
            amount=amount,
            category=category,
            description=description,
            occurred_at=occurred_at,
        )

    def add_transaction(
        self,
        transaction_type: TransactionType | str,
        amount: Decimal | int | float | str,
        category: str,
        description: str = "",
        occurred_at: datetime | None = None,
    ) -> Transaction:
        """Validate and persist an income or expense transaction."""
        parsed_type = TransactionType.from_value(transaction_type)
        parsed_amount = parse_amount(amount)
        cleaned_category = normalize_category(category)
        timestamp = occurred_at or datetime.now(timezone.utc)

        transaction = Transaction(
            transaction_type=parsed_type,
            amount=parsed_amount,
            category=cleaned_category,
            description=description,
            occurred_at=timestamp,
        )
        return self._repository.add(transaction)

    def get_transaction(self, transaction_id: int) -> Transaction | None:
        """Fetch a single transaction by its ID."""
        if transaction_id <= 0:
            return None
        return self._repository.get_by_id(transaction_id)

    def get_transactions(
        self,
        transaction_type: TransactionType | str | None = None,
        category: str | None = None,
    ) -> list[Transaction]:
        """Return transaction history, optionally filtered by type and/or category."""
        parsed_type = (
            TransactionType.from_value(transaction_type)
            if transaction_type is not None
            else None
        )
        cleaned_category = normalize_category(category) if category is not None else None
        return self._repository.list_all(
            transaction_type=parsed_type,
            category=cleaned_category,
        )

    def get_available_categories(
        self,
        transaction_type: TransactionType | str,
    ) -> list[str]:
        """Return default categories merged with any custom categories used so far."""
        parsed_type = TransactionType.from_value(transaction_type)
        defaults = (
            self.DEFAULT_INCOME_CATEGORIES
            if parsed_type == TransactionType.INCOME
            else self.DEFAULT_EXPENSE_CATEGORIES
        )
        persisted = self._repository.list_categories(parsed_type)
        merged = {category for category in defaults}
        merged.update(persisted)
        return sorted(merged)

    def delete_transaction(self, transaction_id: int) -> bool:
        """Delete a transaction by ID. Returns ``True`` if it existed."""
        if transaction_id <= 0:
            return False
        return self._repository.delete(transaction_id)

    def calculate_total_income(
        self,
        transactions: Sequence[Transaction] | None = None,
    ) -> Decimal:
        """Calculate total income across the given or persisted transactions."""
        items = self._resolve_transactions(transactions)
        return self._sum_by_type(items, TransactionType.INCOME)

    def calculate_total_expenses(
        self,
        transactions: Sequence[Transaction] | None = None,
    ) -> Decimal:
        """Calculate total expenses across the given or persisted transactions."""
        items = self._resolve_transactions(transactions)
        return self._sum_by_type(items, TransactionType.EXPENSE)

    def calculate_balance(
        self,
        transactions: Sequence[Transaction] | None = None,
    ) -> Decimal:
        """Calculate remaining balance (total income minus total expenses)."""
        items = self._resolve_transactions(transactions)
        total_income = self._sum_by_type(items, TransactionType.INCOME)
        total_expenses = self._sum_by_type(items, TransactionType.EXPENSE)
        return total_income - total_expenses

    def get_category_breakdown(
        self,
        transaction_type: TransactionType | str,
        transactions: Sequence[Transaction] | None = None,
    ) -> dict[str, Decimal]:
        """Return category totals sorted from highest amount to lowest."""
        parsed_type = TransactionType.from_value(transaction_type)
        items = self._resolve_transactions(transactions)
        return self._group_by_category(items, parsed_type)

    def get_summary(self) -> FinancialSummary:
        """Compute total income, total expenses, remaining balance, and breakdowns."""
        transactions = self._repository.list_all()
        total_income = self._sum_by_type(transactions, TransactionType.INCOME)
        total_expenses = self._sum_by_type(transactions, TransactionType.EXPENSE)
        return FinancialSummary(
            total_income=total_income,
            total_expenses=total_expenses,
            balance=total_income - total_expenses,
            transaction_count=len(transactions),
            income_by_category=self._group_by_category(
                transactions, TransactionType.INCOME
            ),
            expenses_by_category=self._group_by_category(
                transactions, TransactionType.EXPENSE
            ),
        )

    def _resolve_transactions(
        self,
        transactions: Sequence[Transaction] | None,
    ) -> Sequence[Transaction]:
        if transactions is not None:
            return transactions
        return self._repository.list_all()

    @staticmethod
    def _sum_by_type(
        transactions: Sequence[Transaction],
        transaction_type: TransactionType,
    ) -> Decimal:
        total = sum(
            (tx.amount for tx in transactions if tx.transaction_type == transaction_type),
            start=_ZERO,
        )
        return total.quantize(_ZERO)

    @staticmethod
    def _group_by_category(
        transactions: Sequence[Transaction],
        transaction_type: TransactionType,
    ) -> dict[str, Decimal]:
        totals: dict[str, Decimal] = defaultdict(lambda: _ZERO)
        for tx in transactions:
            if tx.transaction_type == transaction_type:
                totals[tx.category] += tx.amount
        return dict(
            sorted(
                ((category, amount.quantize(_ZERO)) for category, amount in totals.items()),
                key=lambda item: (-item[1], item[0]),
            )
        )
