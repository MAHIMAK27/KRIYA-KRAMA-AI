"""Optional Pomodoro Focus timer with SQLite session tracking."""

import time
from typing import Any

from database import get_connection


def init_pomodoro_db() -> None:
    """Create the focus_sessions table if it does not exist."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS focus_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER,
                task_title TEXT DEFAULT '',
                mode TEXT NOT NULL DEFAULT 'focus',
                duration_minutes INTEGER NOT NULL,
                completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


init_pomodoro_db()


def log_focus_session(task_id: int | None, task_title: str, mode: str, duration_minutes: int) -> int:
    """Record a completed focus or break session in SQLite."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO focus_sessions (task_id, task_title, mode, duration_minutes)
            VALUES (?, ?, ?, ?)
            """,
            (task_id, task_title.strip(), mode, max(1, int(duration_minutes))),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_focus_stats() -> dict[str, Any]:
    """Return total completed focus sessions and minutes."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS sessions, COALESCE(SUM(duration_minutes), 0) AS minutes
            FROM focus_sessions
            WHERE mode = 'focus'
            """
        ).fetchone()
    return {
        "sessions": int(row["sessions"]) if row else 0,
        "minutes": int(row["minutes"]) if row else 0,
    }


def list_recent_sessions(limit: int = 10) -> list[dict[str, Any]]:
    """Return recent Pomodoro sessions."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM focus_sessions ORDER BY id DESC LIMIT ?",
            (max(1, int(limit)),),
        ).fetchall()
    return [dict(row) for row in rows]


def default_timer_state() -> dict[str, Any]:
    """Return initial rerun-safe Pomodoro timer state."""
    return {
        "running": False,
        "mode": "focus",  # focus | short_break | long_break
        "target_end_ts": 0.0,
        "remaining_seconds": 25 * 60,
        "completed_focus_count": 0,
        "linked_task_id": None,
        "linked_task_title": "",
        "focus_minutes": 25,
        "short_break_minutes": 5,
        "long_break_minutes": 15,
        "last_heartbeat_ts": time.time(),
    }


def compute_remaining_seconds(state: dict[str, Any], now: float | None = None) -> int:
    """Compute remaining seconds accurately across Streamlit reruns."""
    current = now if now is not None else time.time()
    if state.get("running") and state.get("target_end_ts", 0) > 0:
        return max(0, int(round(state["target_end_ts"] - current)))
    return max(0, int(state.get("remaining_seconds", 0)))


def next_mode_after_completion(completed_mode: str, completed_focus_count: int) -> str:
    """Return next timer mode: long break after every 4 completed focus sessions."""
    if completed_mode == "focus":
        return "long_break" if (completed_focus_count > 0 and completed_focus_count % 4 == 0) else "short_break"
    return "focus"


def mode_duration_seconds(state: dict[str, Any], mode: str) -> int:
    if mode == "short_break":
        return max(1, int(state.get("short_break_minutes", 5))) * 60
    if mode == "long_break":
        return max(1, int(state.get("long_break_minutes", 15))) * 60
    return max(1, int(state.get("focus_minutes", 25))) * 60


def format_mmss(total_seconds: int) -> str:
    sec = max(0, int(total_seconds))
    mins, rem = divmod(sec, 60)
    return f"{mins:02d}:{rem:02d}"
