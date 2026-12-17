"""Unit and integration tests for the Personal Expense Tracker."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from opensource_assignment.expense_tracker import (
    ExpenseTracker,
    ExpenseTrackerCLI,
    SQLiteTransactionRepository,
    Transaction,
    TransactionRepository,
    TransactionType,
)


class InMemoryTransactionRepository(TransactionRepository):
    """Lightweight in-memory repository used to test business logic without SQLite."""

    def __init__(self) -> None:
        self._items: list[Transaction] = []
        self._next_id = 1

    def add(self, transaction: Transaction) -> Transaction:
        saved = Transaction(
            id=self._next_id,
            transaction_type=transaction.transaction_type,
            amount=transaction.amount,
            category=transaction.category,
            description=transaction.description,
            occurred_at=transaction.occurred_at,
        )
        self._next_id += 1
        self._items.append(saved)
        return saved

    def get_by_id(self, transaction_id: int) -> Transaction | None:
        return next((item for item in self._items if item.id == transaction_id), None)

    def list_all(
        self,
        transaction_type: TransactionType | None = None,
        category: str | None = None,
    ) -> list[Transaction]:
        results = list(self._items)
        if transaction_type is not None:
            results = [item for item in results if item.transaction_type == transaction_type]
        if category is not None:
            target = category.strip().lower()
            results = [item for item in results if item.category.lower() == target]
        return sorted(results, key=lambda tx: (tx.occurred_at, tx.id or 0), reverse=True)

    def list_categories(
        self,
        transaction_type: TransactionType | None = None,
    ) -> list[str]:
        items = (
            self._items
            if transaction_type is None
            else [item for item in self._items if item.transaction_type == transaction_type]
        )
        return sorted({item.category for item in items})

    def delete(self, transaction_id: int) -> bool:
        for index, item in enumerate(self._items):
            if item.id == transaction_id:
                self._items.pop(index)
                return True
        return False

    def close(self) -> None:
        self._items.clear()


class ExpenseTrackerBusinessLogicTests(unittest.TestCase):
    """Tests for ExpenseTracker decoupled from SQLite."""

    def setUp(self) -> None:
        self.repository = InMemoryTransactionRepository()
        self.tracker = ExpenseTracker(self.repository)

    def test_add_income_and_expenses_and_calculate_summary(self) -> None:
        self.tracker.add_income("2500.00", "salary", "Monthly paycheck")
        self.tracker.add_income(450.5, "freelance", "Logo design")
        self.tracker.add_expense("800", "housing", "Rent")
        self.tracker.add_expense("125.75", "food", "Groceries")
        self.tracker.add_expense("24.25", "food", "Coffee and snacks")

        summary = self.tracker.get_summary()

        self.assertEqual(summary.transaction_count, 5)
        self.assertEqual(summary.total_income, Decimal("2950.50"))
        self.assertEqual(summary.total_expenses, Decimal("950.00"))
        self.assertEqual(summary.balance, Decimal("2000.50"))
        self.assertEqual(
            summary.income_by_category,
            {"Salary": Decimal("2500.00"), "Freelance": Decimal("450.50")},
        )
        self.assertEqual(
            summary.expenses_by_category,
            {"Housing": Decimal("800.00"), "Food": Decimal("150.00")},
        )

    def test_negative_balance_when_expenses_exceed_income(self) -> None:
        self.tracker.add_income("100.00", "Gift")
        self.tracker.add_expense("175.40", "Shopping")

        self.assertEqual(self.tracker.calculate_total_income(), Decimal("100.00"))
        self.assertEqual(self.tracker.calculate_total_expenses(), Decimal("175.40"))
        self.assertEqual(self.tracker.calculate_balance(), Decimal("-75.40"))

    def test_custom_categories_are_normalized_and_listed(self) -> None:
        self.tracker.add_expense("42.00", "  pet   care  ", "Vet visit")
        categories = self.tracker.get_available_categories(TransactionType.EXPENSE)

        self.assertIn("Pet Care", categories)
        self.assertIn("Food", categories)

    def test_invalid_inputs_raise_value_error(self) -> None:
        invalid_amounts: list[object] = [0, -10, "-5.00", "abc", float("nan"), True]
        for bad_amount in invalid_amounts:
            with self.subTest(bad_amount=bad_amount):
                with self.assertRaises(ValueError):
                    self.tracker.add_expense(bad_amount, "Food")  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            self.tracker.add_income("100", "   ")

        with self.assertRaises(ValueError):
            self.tracker.add_transaction("transfer", "50", "Other")

    def test_delete_transaction_updates_totals(self) -> None:
        income = self.tracker.add_income("500", "Salary")
        expense = self.tracker.add_expense("120", "Food")

        assert income.id is not None
        assert expense.id is not None
        self.assertTrue(self.tracker.delete_transaction(expense.id))
        self.assertFalse(self.tracker.delete_transaction(expense.id))
        self.assertEqual(self.tracker.calculate_balance(), Decimal("500.00"))


class SQLiteTransactionRepositoryTests(unittest.TestCase):
    """Tests for SQLite persistence and query filtering."""

    def test_sqlite_persists_across_connections_and_avoids_float_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "nested" / "expenses.db"
            t1 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
            t2 = t1 + timedelta(hours=2)

            with SQLiteTransactionRepository(db_path) as repo:
                tracker = ExpenseTracker(repo)
                tracker.add_income("0.10", "Other", "First dime", occurred_at=t1)
                tracker.add_income("0.20", "Other", "Second dime", occurred_at=t2)
                tracker.add_expense("0.05", "Food", "Candy", occurred_at=t2)

            # Re-open from disk to prove transaction history is persisted in SQLite.
            with SQLiteTransactionRepository(db_path) as reopened_repo:
                reopened_tracker = ExpenseTracker(reopened_repo)
                history = reopened_tracker.get_transactions()
                self.assertEqual(len(history), 3)
                self.assertEqual(reopened_tracker.calculate_total_income(), Decimal("0.30"))
                self.assertEqual(reopened_tracker.calculate_total_expenses(), Decimal("0.05"))
                self.assertEqual(reopened_tracker.calculate_balance(), Decimal("0.25"))

                food_only = reopened_tracker.get_transactions(category="food")
                self.assertEqual(len(food_only), 1)
                self.assertEqual(food_only[0].description, "Candy")

    def test_sqlite_filter_by_type_and_delete(self) -> None:
        with SQLiteTransactionRepository(":memory:") as repo:
            tracker = ExpenseTracker(repo)
            inc = tracker.add_income("1000", "Salary")
            exp = tracker.add_expense("250", "Utilities")

            incomes = tracker.get_transactions(transaction_type=TransactionType.INCOME)
            expenses = tracker.get_transactions(transaction_type=TransactionType.EXPENSE)
            self.assertEqual([tx.id for tx in incomes], [inc.id])
            self.assertEqual([tx.id for tx in expenses], [exp.id])

            assert exp.id is not None
            self.assertTrue(tracker.delete_transaction(exp.id))
            self.assertIsNone(tracker.get_transaction(exp.id))


class ExpenseTrackerCLITests(unittest.TestCase):
    """End-to-end tests for the interactive CLI menu."""

    def test_cli_add_transactions_view_summary_and_exit(self) -> None:
        scripted_inputs = iter(
            [
                "1",       # Add income
                "1200.00", # Amount
                "Salary",  # Category
                "Payday",  # Description
                "2",       # Add expense
                "300.50",  # Amount
                "Food",    # Category
                "Market",  # Description
                "4",       # View summary
                "3",       # View history
                "1",       # Filter: All
                "6",       # Exit
            ]
        )
        captured_output: list[str] = []

        with SQLiteTransactionRepository(":memory:") as repo:
            tracker = ExpenseTracker(repo)
            cli = ExpenseTrackerCLI(
                tracker=tracker,
                input_func=lambda _prompt: next(scripted_inputs),
                output_func=captured_output.append,
            )
            cli.run()

        rendered = "\n".join(captured_output)
        self.assertIn("Total Income : $1,200.00", rendered)
        self.assertIn("Total Expense: $300.50", rendered)
        self.assertIn("Balance      : $899.50", rendered)
        self.assertIn("Payday", rendered)
        self.assertIn("Market", rendered)
        self.assertIn("Goodbye!", rendered)


if __name__ == "__main__":
    unittest.main()
