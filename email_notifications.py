"""User-triggered email reminders using `mailto:` links (no SMTP, passwords, or API keys).

Opens the user's default email app with a prefilled recipient, subject, and body.
Never claims an email was sent because the app cannot verify external sending.
"""

from datetime import date
import re
from typing import Any
from urllib.parse import quote

from database import get_connection

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def init_email_db() -> None:
    """Create email preferences and user-triggered reminder history tables."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_email_prefs (
                email TEXT PRIMARY KEY,
                notify_upcoming INTEGER NOT NULL DEFAULT 1,
                notify_deadlines INTEGER NOT NULL DEFAULT 1,
                notify_overdue INTEGER NOT NULL DEFAULT 1,
                notify_daily_summary INTEGER NOT NULL DEFAULT 1,
                notify_pomodoro INTEGER NOT NULL DEFAULT 0,
                summary_time TEXT NOT NULL DEFAULT '08:30',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS email_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_key TEXT NOT NULL UNIQUE,
                recipient TEXT NOT NULL,
                subject TEXT NOT NULL,
                alert_type TEXT NOT NULL DEFAULT 'general',
                status TEXT NOT NULL DEFAULT 'Email opened',
                error_message TEXT DEFAULT '',
                sent_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(email_logs)").fetchall()}
        if "alert_type" not in cols:
            conn.execute("ALTER TABLE email_logs ADD COLUMN alert_type TEXT NOT NULL DEFAULT 'general'")
        if "status" not in cols:
            conn.execute("ALTER TABLE email_logs ADD COLUMN status TEXT NOT NULL DEFAULT 'Email opened'")
        if "error_message" not in cols:
            conn.execute("ALTER TABLE email_logs ADD COLUMN error_message TEXT DEFAULT ''")
        conn.commit()


init_email_db()


def is_valid_email(email: str) -> bool:
    return bool(email and EMAIL_RE.match(email.strip()))


def get_email_preferences(email: str = "") -> dict[str, Any]:
    """Return notification preferences scoped to a specific email address."""
    clean_email = email.strip().lower()
    if clean_email:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM user_email_prefs WHERE email = ?", (clean_email,)
            ).fetchone()
        if row:
            return dict(row)
    return {
        "email": clean_email,
        "notify_upcoming": 1,
        "notify_deadlines": 1,
        "notify_overdue": 1,
        "notify_daily_summary": 1,
        "notify_pomodoro": 0,
        "summary_time": "08:30",
    }


def save_email_preferences(
    email: str,
    notify_upcoming: bool = True,
    notify_deadlines: bool = True,
    notify_overdue: bool = True,
    notify_daily_summary: bool = True,
    notify_pomodoro: bool = False,
    summary_time: str = "08:30",
) -> str:
    """Validate and save preferences isolated to the given email address."""
    clean_email = email.strip().lower()
    if not is_valid_email(clean_email):
        raise ValueError("Please enter a valid email address.")
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO user_email_prefs (
                email, notify_upcoming, notify_deadlines, notify_overdue,
                notify_daily_summary, notify_pomodoro, summary_time, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(email) DO UPDATE SET
                notify_upcoming = excluded.notify_upcoming,
                notify_deadlines = excluded.notify_deadlines,
                notify_overdue = excluded.notify_overdue,
                notify_daily_summary = excluded.notify_daily_summary,
                notify_pomodoro = excluded.notify_pomodoro,
                summary_time = excluded.summary_time,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                clean_email,
                int(bool(notify_upcoming)),
                int(bool(notify_deadlines)),
                int(bool(notify_overdue)),
                int(bool(notify_daily_summary)),
                int(bool(notify_pomodoro)),
                summary_time.strip() or "08:30",
            ),
        )
        conn.commit()
    return clean_email


def build_mailto_link(to_email: str, subject: str, body: str) -> str:
    """Construct a safe RFC-compliant mailto: URL with URL-encoded subject and body."""
    return f"mailto:{quote(to_email.strip())}?subject={quote(subject)}&body={quote(body)}"


def record_email_event(
    recipient: str,
    subject: str,
    alert_type: str,
    status: str = "Email opened",
    event_key: str | None = None,
) -> None:
    """Log a user-triggered mailto event (distinguishes 'Email opened' vs 'Email sent by user')."""
    clean_to = recipient.strip().lower()
    if not clean_to:
        return
    key = event_key or f"{alert_type}_{clean_to}_{date.today().isoformat()}_{abs(hash(subject))}"
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO email_logs (event_key, recipient, subject, alert_type, status, error_message)
            VALUES (?, ?, ?, ?, ?, '')
            """,
            (key, clean_to, subject, alert_type, status),
        )
        conn.commit()


def list_email_logs(limit: int = 20, recipient_email: str = "") -> list[dict[str, Any]]:
    """Return recent reminder history scoped to a recipient email."""
    clean_to = recipient_email.strip().lower()
    if not clean_to:
        return []
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM email_logs WHERE LOWER(recipient) = ? ORDER BY id DESC LIMIT ?",
            (clean_to, max(1, int(limit))),
        ).fetchall()
    return [dict(row) for row in rows]


def clear_test_email_logs(recipient_email: str = "") -> int:
    """Delete reminder history entries for a specific recipient."""
    clean_to = recipient_email.strip().lower()
    if not clean_to:
        return 0
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM email_logs WHERE LOWER(recipient) = ?", (clean_to,)
        )
        conn.commit()
        return int(cursor.rowcount)


def build_reminder_content(
    alert_type: str,
    task_title: str = "",
    deadline: str = "",
    tasks: list[dict[str, Any]] | None = None,
) -> tuple[str, str]:
    """Return (subject, plain_text_body) for each reminder type."""
    today_iso = date.today().isoformat()
    if alert_type == "upcoming":
        subject = f"Upcoming Task Reminder: {task_title or 'Your Task'}"
        body = (
            f"Hi,\n\nReminder for your upcoming task: {task_title or 'Your Task'}\n"
            f"Deadline: {deadline or today_iso}\n"
            "Suggested action: Take 5 minutes to open your workspace and start the first small step.\n\n"
            "— Kriya Krama AI"
        )
        return subject, body

    if alert_type == "deadline":
        subject = f"Approaching Deadline: {task_title or 'Your Task'}"
        body = (
            f"Hi,\n\nYour deadline is approaching for: {task_title or 'Your Task'}\n"
            f"Deadline: {deadline or today_iso}\n"
            "Suggested action: Wrap up the key parts or add a 30-minute safety buffer.\n\n"
            "— Kriya Krama AI"
        )
        return subject, body

    if alert_type == "overdue":
        subject = f"Overdue Task Alert: {task_title or 'Your Task'}"
        body = (
            f"Hi,\n\nThis task is past its deadline: {task_title or 'Your Task'}\n"
            f"Original deadline: {deadline or 'Not set'}\n"
            "Suggested action: Open Kriya Krama AI to complete it or gently reschedule.\n\n"
            "— Kriya Krama AI"
        )
        return subject, body

    if alert_type == "pomodoro":
        subject = f"Pomodoro Completed: {task_title or 'Focus Session'}"
        body = (
            f"Hi,\n\nGreat work! You completed a focus session on: {task_title or 'Focus Session'}.\n"
            "Suggested action: Take a short break, stretch, and hydrate before the next round.\n\n"
            "— Kriya Krama AI"
        )
        return subject, body

    # daily_summary
    pending = [t for t in (tasks or []) if t.get("status") != "Completed"]
    lines = [
        f"- {t['title']} ({t.get('priority', 'Medium')}, {t.get('estimated_minutes', 30)} min)"
        for t in pending
    ] or ["- No pending tasks for today!"]
    subject = f"Kriya Krama AI — Daily Schedule Summary ({today_iso})"
    body = "Hi,\n\nHere is your daily task summary:\n\n" + "\n".join(lines) + "\n\n— Kriya Krama AI"
    return subject, body
