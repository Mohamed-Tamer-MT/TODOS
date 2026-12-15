"""To-Do List application entry point."""

from __future__ import annotations

from .todo import (
    TASKS_FILE,
    add_task,
    delete_task,
    list_tasks,
    load_tasks,
    mark_completed,
    save_tasks,
)

__all__ = ["main", "TASKS_FILE"]


def print_menu() -> None:
    """Display the main menu options."""
    print("\n--- To-Do List Menu ---")
    print("1. Add a new task")
    print("2. Display all tasks")
    print("3. Mark a task as completed")
    print("4. Delete a task")
    print("5. Exit")


def get_non_empty_input(prompt: str) -> str:
    """Prompt the user until a non-empty string is entered."""
    while True:
        value = input(prompt).strip()
        if value:
            return value
        print("Input cannot be empty. Please try again.")


def get_task_id_input(prompt: str) -> int | None:
    """Prompt for a task ID. Returns ``None`` if the input is blank."""
    while True:
        raw = input(prompt).strip()
        if not raw:
            return None
        try:
            return int(raw)
        except ValueError:
            print("Please enter a valid integer ID.")


def main() -> None:
    """Run the To-Do List command-line interface."""
    tasks = load_tasks()
    print("Welcome to the To-Do List application!")

    try:
        while True:
            print_menu()
            choice = input("Choose an option (1-5): ").strip()

            if choice == "1":
                title = get_non_empty_input("Enter task title: ")
                task = add_task(tasks, title)
                try:
                    save_tasks(tasks)
                except OSError as exc:
                    # Persistence failed: roll back the in-memory task so
                    # memory and disk stay in sync.
                    tasks.remove(task)
                    print(f"Error: could not save task ({exc}).")
                    continue
                print(f'Task "{task["title"]}" added (ID: {task["id"]}).')

            elif choice == "2":
                list_tasks(tasks)

            elif choice == "3":
                list_tasks(tasks)
                task_id = get_task_id_input("Enter task ID to mark as completed: ")
                if task_id is None:
                    continue
                if mark_completed(tasks, task_id):
                    try:
                        save_tasks(tasks)
                    except OSError as exc:
                        print(f"Error: could not save changes ({exc}).")
                        continue
                    print(f"Task {task_id} marked as completed.")
                else:
                    print(f"No task found with ID {task_id}.")

            elif choice == "4":
                list_tasks(tasks)
                task_id = get_task_id_input("Enter task ID to delete: ")
                if task_id is None:
                    continue
                if delete_task(tasks, task_id):
                    try:
                        save_tasks(tasks)
                    except OSError as exc:
                        print(f"Error: could not save changes ({exc}).")
                        continue
                    print(f"Task {task_id} deleted.")
                else:
                    print(f"No task found with ID {task_id}.")

            elif choice == "5":
                print("Goodbye!")
                break

            else:
                print("Invalid option. Please choose a number between 1 and 5.")

    except KeyboardInterrupt:
        print("\n\nInterrupted by user. Exiting...")
    except EOFError:
        print("\nGoodbye!")


if __name__ == "__main__":
    main()

