"""Command-line interface for the Personal Expense Tracker."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

from .models import FinancialSummary, Transaction, TransactionType, parse_amount
from .repository import SQLiteTransactionRepository
from .tracker import ExpenseTracker

DEFAULT_DB_PATH = Path("expenses.db")


def format_currency(amount: Decimal) -> str:
    """Format a monetary Decimal value with sign and thousands separators."""
    if amount < Decimal("0.00"):
        return f"-${abs(amount):,.2f}"
    return f"${amount:,.2f}"


class ExpenseTrackerCLI:
    """Interactive terminal interface backed by :class:`ExpenseTracker`."""

    def __init__(
        self,
        tracker: ExpenseTracker,
        input_func: Callable[[str], str] = input,
        output_func: Callable[[str], None] = print,
    ) -> None:
        self._tracker = tracker
        self._input = input_func
        self._output = output_func

    def run(self) -> None:
        """Run the interactive menu loop until the user exits."""
        self._output("Welcome to the Personal Expense Tracker!")
        try:
            while True:
                self._print_menu()
                choice = self._input("Choose an option (1-6): ").strip()
                if choice == "1":
                    self._handle_add_transaction(TransactionType.INCOME)
                elif choice == "2":
                    self._handle_add_transaction(TransactionType.EXPENSE)
                elif choice == "3":
                    self._handle_view_history()
                elif choice == "4":
                    self._handle_view_summary()
                elif choice == "5":
                    self._handle_delete_transaction()
                elif choice == "6":
                    self._output("Goodbye!")
                    break
                else:
                    self._output("Invalid option. Please enter a number between 1 and 6.")
        except KeyboardInterrupt:
            self._output("\nInterrupted by user. Exiting...")
        except EOFError:
            self._output("\nGoodbye!")

    def _print_menu(self) -> None:
        self._output("\n=== Personal Expense Tracker ===")
        self._output("1. Add income")
        self._output("2. Add expense")
        self._output("3. View transaction history")
        self._output("4. View summary (income, expenses, balance)")
        self._output("5. Delete transaction")
        self._output("6. Exit")

    def _handle_add_transaction(self, transaction_type: TransactionType) -> None:
        label = transaction_type.value
        amount = self._prompt_amount(f"Enter {label} amount: ")
        if amount is None:
            self._output("Action cancelled.")
            return

        category = self._prompt_category(transaction_type)
        if category is None:
            self._output("Action cancelled.")
            return

        description = self._input("Enter description (optional): ").strip()
        try:
            tx = self._tracker.add_transaction(
                transaction_type=transaction_type,
                amount=amount,
                category=category,
                description=description,
            )
        except ValueError as exc:
            self._output(f"Error: {exc}")
            return

        self._output(
            f"Recorded {tx.transaction_type.value} #{tx.id}: "
            f"{format_currency(tx.amount)} [{tx.category}]"
        )

    def _handle_view_history(self) -> None:
        self._output("\nFilter history by:")
        self._output("1. All transactions")
        self._output("2. Income only")
        self._output("3. Expenses only")
        self._output("4. Specific category")
        filter_choice = self._input("Choose filter (1-4, default 1): ").strip() or "1"

        transaction_type: TransactionType | None = None
        category: str | None = None

        if filter_choice == "2":
            transaction_type = TransactionType.INCOME
        elif filter_choice == "3":
            transaction_type = TransactionType.EXPENSE
        elif filter_choice == "4":
            category_input = self._input("Enter category name: ").strip()
            if not category_input:
                self._output("Category cannot be empty.")
                return
            category = category_input
        elif filter_choice != "1":
            self._output("Invalid filter option.")
            return

        try:
            transactions = self._tracker.get_transactions(
                transaction_type=transaction_type,
                category=category,
            )
        except ValueError as exc:
            self._output(f"Error: {exc}")
            return

        self._render_transactions(transactions)

    def _handle_view_summary(self) -> None:
        summary = self._tracker.get_summary()
        self._render_summary(summary)

    def _handle_delete_transaction(self) -> None:
        transactions = self._tracker.get_transactions()
        if not transactions:
            self._output("No transactions available to delete.")
            return

        self._render_transactions(transactions)
        raw_id = self._input("Enter transaction ID to delete (blank to cancel): ").strip()
        if not raw_id:
            self._output("Action cancelled.")
            return

        try:
            transaction_id = int(raw_id)
        except ValueError:
            self._output("Please enter a valid integer transaction ID.")
            return

        if self._tracker.delete_transaction(transaction_id):
            self._output(f"Transaction #{transaction_id} deleted.")
        else:
            self._output(f"No transaction found with ID #{transaction_id}.")

    def _prompt_amount(self, prompt: str) -> Decimal | None:
        while True:
            raw = self._input(prompt).strip()
            if not raw:
                return None
            try:
                return parse_amount(raw)
            except ValueError as exc:
                self._output(f"Invalid amount: {exc} (leave blank to cancel).")

    def _prompt_category(self, transaction_type: TransactionType) -> str | None:
        categories = self._tracker.get_available_categories(transaction_type)
        self._output(f"\nAvailable {transaction_type.value} categories:")
        for index, name in enumerate(categories, start=1):
            self._output(f"  {index}. {name}")
        self._output("Enter a number from the list or type a custom category name.")

        while True:
            raw = self._input("Category (blank to cancel): ").strip()
            if not raw:
                return None
            if raw.isdigit():
                idx = int(raw)
                if 1 <= idx <= len(categories):
                    return categories[idx - 1]
                self._output(f"Please choose a number between 1 and {len(categories)}.")
                continue
            return raw

    def _render_transactions(self, transactions: list[Transaction]) -> None:
        if not transactions:
            self._output("\nNo transactions found.")
            return

        self._output("\nTransaction History:")
        self._output("-" * 76)
        self._output(
            f"{'ID':<4} {'Date (UTC)':<19} {'Type':<8} {'Category':<16} {'Amount':>12}  Description"
        )
        self._output("-" * 76)
        for tx in transactions:
            timestamp = tx.occurred_at.strftime("%Y-%m-%d %H:%M:%S")
            signed_amount = (
                f"+{format_currency(tx.amount)}"
                if tx.is_income
                else f"-{format_currency(tx.amount)}"
            )
            tx_id = str(tx.id or "-")
            self._output(
                f"{tx_id:<4} {timestamp:<19} {tx.transaction_type.value:<8} "
                f"{tx.category:<16} {signed_amount:>12}  {tx.description}"
            )
        self._output("-" * 76)
        total_income = self._tracker.calculate_total_income(transactions)
        total_expenses = self._tracker.calculate_total_expenses(transactions)
        balance = self._tracker.calculate_balance(transactions)
        self._output(
            f"Shown: {len(transactions)} | Income: {format_currency(total_income)} | "
            f"Expenses: {format_currency(total_expenses)} | Net: {format_currency(balance)}"
        )

    def _render_summary(self, summary: FinancialSummary) -> None:
        self._output("\n=== Financial Summary ===")
        self._output(f"Transactions : {summary.transaction_count}")
        self._output(f"Total Income : {format_currency(summary.total_income)}")
        self._output(f"Total Expense: {format_currency(summary.total_expenses)}")
        self._output(f"Balance      : {format_currency(summary.balance)}")

        if summary.income_by_category:
            self._output("\nIncome by Category:")
            for category, total in summary.income_by_category.items():
                self._output(f"  - {category:<18} {format_currency(total)}")

        if summary.expenses_by_category:
            self._output("\nExpenses by Category:")
            for category, total in summary.expenses_by_category.items():
                self._output(f"  - {category:<18} {format_currency(total)}")


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the expense tracker CLI."""
    parser = argparse.ArgumentParser(description="Personal Expense Tracker CLI")
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Path to the SQLite database file (default: {DEFAULT_DB_PATH}).",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    """CLI entry point for the Personal Expense Tracker."""
    args = build_arg_parser().parse_args(argv)
    with SQLiteTransactionRepository(args.db) as repository:
        tracker = ExpenseTracker(repository)
        cli = ExpenseTrackerCLI(tracker)
        cli.run()
