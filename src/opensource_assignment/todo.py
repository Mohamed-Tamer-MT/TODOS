"""To-Do List application core logic.

Tasks are stored as dictionaries in a JSON file. Each task looks like::

    {
        "id": 1,
        "title": "Buy groceries",
        "completed": False,
        "created_at": "2026-12-15T06:15:00+00:00"
    }
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

# Name of the JSON file used to persist tasks.
TASKS_FILE = "tasks.json"


def load_tasks() -> list[dict[str, Any]]:
    """Load tasks from the JSON file.

    Returns an empty list if the file is missing, unreadable, or contains
    invalid JSON, so the application can always start from a clean state.
    """
    if not os.path.exists(TASKS_FILE):
        return []
    try:
        with open(TASKS_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError) as exc:
        print(f"Warning: could not load tasks ({exc}). Starting with an empty list.")
        return []
    if not isinstance(data, list):
        print("Warning: tasks file did not contain a list. Starting with an empty list.")
        return []
    return data


def save_tasks(tasks: list[dict[str, Any]]) -> None:
    """Persist the task list to the JSON file.

    Raises:
        OSError: if the file cannot be written.
    """
    with open(TASKS_FILE, "w", encoding="utf-8") as handle:
        json.dump(tasks, handle, indent=2, ensure_ascii=False)


def next_task_id(tasks: list[dict[str, Any]]) -> int:
    """Return the next available (unused) task ID."""
    if not tasks:
        return 1
    return max((int(task.get("id", 0)) for task in tasks), default=0) + 1


def add_task(tasks: list[dict[str, Any]], title: str) -> dict[str, Any]:
    """Append a new pending task to the list and return it."""
    task: dict[str, Any] = {
        "id": next_task_id(tasks),
        "title": title.strip(),
        "completed": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    tasks.append(task)
    return task


def find_task(tasks: list[dict[str, Any]], task_id: int) -> dict[str, Any] | None:
    """Return the task with the given ID, or ``None`` if not found."""
    for task in tasks:
        if int(task.get("id", -1)) == task_id:
            return task
    return None


def mark_completed(tasks: list[dict[str, Any]], task_id: int) -> bool:
    """Mark the task with the given ID as completed.

    Returns ``True`` if a task was found and updated, ``False`` otherwise.
    """
    task = find_task(tasks, task_id)
    if task is None:
        return False
    task["completed"] = True
    return True


def delete_task(tasks: list[dict[str, Any]], task_id: int) -> bool:
    """Remove the task with the given ID from the list.

    Returns ``True`` if a task was removed, ``False`` otherwise.
    """
    for index, task in enumerate(tasks):
        if int(task.get("id", -1)) == task_id:
            tasks.pop(index)
            return True
    return False


def list_tasks(tasks: list[dict[str, Any]]) -> None:
    """Print all tasks to the console."""
    if not tasks:
        print("No tasks found.")
        return
    print("\nTo-Do List:")
    print("-" * 40)
    for task in tasks:
        task_id = task.get("id", "?")
        title = task.get("title", "(no title)")
        completed = task.get("completed", False)
        status = "[✓]" if completed else "[ ]"
        created = task.get("created_at", "")
        print(f"  {task_id}. {status} {title}")
        if created:
            print(f"      Created: {created}")
    print("-" * 40)
    pending = sum(1 for task in tasks if not task.get("completed"))
    print(f"{len(tasks)} task(s) total, {pending} pending.\n")
