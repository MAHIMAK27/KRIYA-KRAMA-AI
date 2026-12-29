"""Task, subtask, and progress CRUD operations backed by SQLite."""

from datetime import date, timedelta
from typing import Any

from database import get_connection, init_db

VALID_PRIORITIES = ("High", "Medium", "Low")
VALID_STATUSES = ("Pending", "In Progress", "Completed")

# Ensure schema is ready before any CRUD call.
init_db()


def create_task(
    title: str,
    description: str = "",
    priority: str = "Medium",
    deadline: str = "",
    status: str = "Pending",
    estimated_minutes: int = 30,
    ai_tip: str = "",
) -> int:
    """Insert a new task and return its ID."""
    clean_title = title.strip()
    if not clean_title:
        raise ValueError("Task title cannot be empty.")

    priority = priority if priority in VALID_PRIORITIES else "Medium"
    status = status if status in VALID_STATUSES else "Pending"
    estimated_minutes = max(1, int(estimated_minutes))

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO tasks (title, description, priority, deadline, status, estimated_minutes, ai_tip)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clean_title,
                description.strip(),
                priority,
                deadline.strip(),
                status,
                estimated_minutes,
                ai_tip.strip(),
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)


def edit_task(task_id: int, **fields: Any) -> bool:
    """Edit allowed fields on a task using parameterized SQL. Returns True if updated."""
    allowed = {"title", "description", "priority", "deadline", "status", "estimated_minutes", "ai_tip"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return False

    if "title" in updates:
        updates["title"] = str(updates["title"]).strip()
        if not updates["title"]:
            raise ValueError("Task title cannot be empty.")
    if "priority" in updates and updates["priority"] not in VALID_PRIORITIES:
        updates["priority"] = "Medium"
    if "status" in updates and updates["status"] not in VALID_STATUSES:
        updates["status"] = "Pending"
    if "estimated_minutes" in updates:
        updates["estimated_minutes"] = max(1, int(updates["estimated_minutes"]))

    set_clause = ", ".join(f"{col} = ?" for col in updates)
    params = list(updates.values()) + [task_id]

    with get_connection() as conn:
        cursor = conn.execute(f"UPDATE tasks SET {set_clause} WHERE id = ?", params)
        conn.commit()
        return cursor.rowcount > 0


update_task = edit_task


def get_progress() -> dict[str, Any]:
    """Return persisted anti-procrastination progress and streak stats."""
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM progress WHERE id = 1").fetchone()
    if row:
        return dict(row)
    return {
        "id": 1,
        "completed_count": 0,
        "current_streak": 0,
        "longest_streak": 0,
        "last_completed_date": "",
    }


def record_task_completion(today: date | None = None) -> dict[str, Any]:
    """Increment completed count and update daily streak in SQLite."""
    current_date = today or date.today()
    today_iso = current_date.isoformat()
    yesterday_iso = (current_date - timedelta(days=1)).isoformat()

    progress = get_progress()
    completed_count = int(progress["completed_count"]) + 1
    last_date = progress.get("last_completed_date") or ""
    current_streak = int(progress["current_streak"])

    if last_date == today_iso:
        new_streak = max(1, current_streak)
    elif last_date == yesterday_iso:
        new_streak = current_streak + 1
    else:
        new_streak = 1

    longest_streak = max(int(progress["longest_streak"]), new_streak)

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE progress
            SET completed_count = ?, current_streak = ?, longest_streak = ?, last_completed_date = ?
            WHERE id = 1
            """,
            (completed_count, new_streak, longest_streak, today_iso),
        )
        conn.commit()

    return {
        "completed_count": completed_count,
        "current_streak": new_streak,
        "longest_streak": longest_streak,
        "last_completed_date": today_iso,
    }


def complete_task(task_id: int) -> bool:
    """Mark a task as Completed and record progress/streak."""
    task = get_task(task_id)
    if not task:
        return False
    already_done = task["status"] == "Completed"
    updated = edit_task(task_id, status="Completed")
    if updated and not already_done:
        record_task_completion()
    return updated


def delete_task(task_id: int) -> bool:
    """Delete a task and its subtasks."""
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        conn.commit()
        return cursor.rowcount > 0


def list_tasks(status_filter: str | None = None) -> list[dict[str, Any]]:
    """Return all tasks (optionally filtered by status), ordered by priority and recency."""
    priority_order = "CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END"
    query = "SELECT * FROM tasks "
    params: tuple[Any, ...] = ()

    if status_filter and status_filter in VALID_STATUSES:
        query += "WHERE status = ? "
        params = (status_filter,)

    query += f"ORDER BY (status = 'Completed'), {priority_order}, id DESC"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def get_pending_tasks() -> list[dict[str, Any]]:
    """Return all non-completed tasks ordered by priority."""
    priority_order = "CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END"
    with get_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM tasks
            WHERE status IN ('Pending', 'In Progress')
            ORDER BY {priority_order},
                     CASE WHEN deadline = '' THEN 1 ELSE 0 END,
                     deadline ASC,
                     id ASC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_highest_priority_pending_task(exclude_ids: set[int] | None = None) -> dict[str, Any] | None:
    """Return the single highest-priority pending task, optionally skipping some IDs."""
    pending = get_pending_tasks()
    excluded = exclude_ids or set()
    for task in pending:
        if task["id"] not in excluded:
            return task
    return pending[0] if pending else None


def get_task(task_id: int) -> dict[str, Any] | None:
    """Fetch a single task by ID."""
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(row) if row else None


def add_subtasks(task_id: int, subtasks: list[dict[str, Any]]) -> None:
    """Replace a task's subtasks with a new list of micro-steps."""
    with get_connection() as conn:
        conn.execute("DELETE FROM subtasks WHERE task_id = ?", (task_id,))
        conn.executemany(
            """
            INSERT INTO subtasks (task_id, title, is_done, estimated_minutes)
            VALUES (?, ?, 0, ?)
            """,
            [
                (
                    task_id,
                    str(item.get("title", "")).strip(),
                    max(1, int(item.get("estimated_minutes", 10))),
                )
                for item in subtasks
                if str(item.get("title", "")).strip()
            ],
        )
        conn.commit()


def list_subtasks(task_id: int) -> list[dict[str, Any]]:
    """Return all subtasks for a given task ID."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM subtasks WHERE task_id = ? ORDER BY id ASC",
            (task_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def toggle_subtask(subtask_id: int, is_done: bool) -> bool:
    """Update the completion state of a subtask."""
    with get_connection() as conn:
        cursor = conn.execute(
            "UPDATE subtasks SET is_done = ? WHERE id = ?",
            (1 if is_done else 0, subtask_id),
        )
        conn.commit()
        return cursor.rowcount > 0
