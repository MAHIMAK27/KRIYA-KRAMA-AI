"""Optional Parental Guidance module (disabled by default).

Shares task status only — never private AI conversations.
Uses stdlib PBKDF2-HMAC-SHA256 salted password hashing (no extra dependencies).
Does not simulate external notification delivery.
"""

from datetime import date
import hashlib
import hmac
import secrets
from typing import Any

from database import get_connection


def init_parental_db() -> None:
    """Create parental guidance tables if they do not exist."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS parental_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                enabled INTEGER NOT NULL DEFAULT 0,
                consent_accepted INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            "INSERT OR IGNORE INTO parental_settings (id, enabled, consent_accepted) VALUES (1, 0, 0)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS parental_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL CHECK (role IN ('parent', 'child')),
                salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS parental_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                deadline TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Assigned'
                    CHECK (status IN ('Assigned', 'Completed', 'Reschedule Requested', 'Skipped')),
                assigned_by TEXT NOT NULL,
                assigned_to TEXT NOT NULL,
                encouragement TEXT DEFAULT '',
                child_note TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


init_parental_db()


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()


def get_parental_settings() -> dict[str, Any]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM parental_settings WHERE id = 1").fetchone()
    return dict(row) if row else {"enabled": 0, "consent_accepted": 0}


def set_parental_enabled(enabled: bool, consent_accepted: bool) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE parental_settings
            SET enabled = ?, consent_accepted = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = 1
            """,
            (1 if (enabled and consent_accepted) else 0, 1 if consent_accepted else 0),
        )
        conn.commit()


def create_account(username: str, password: str, role: str) -> None:
    """Create a parent or child profile with salted PBKDF2 password hash."""
    clean_user = username.strip().lower()
    if not clean_user or len(clean_user) < 3:
        raise ValueError("Username must be at least 3 characters.")
    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters.")
    if role not in ("parent", "child"):
        raise ValueError("Role must be 'parent' or 'child'.")

    salt = secrets.token_hex(16)
    pw_hash = _hash_password(password, salt)
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO parental_accounts (username, role, salt, password_hash) VALUES (?, ?, ?, ?)",
            (clean_user, role, salt, pw_hash),
        )
        conn.commit()


def authenticate(username: str, password: str) -> dict[str, Any] | None:
    """Verify credentials and return {'username', 'role'} or None."""
    clean_user = username.strip().lower()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT username, role, salt, password_hash FROM parental_accounts WHERE username = ?",
            (clean_user,),
        ).fetchone()
    if not row:
        return None
    computed = _hash_password(password, row["salt"])
    if hmac.compare_digest(computed, row["password_hash"]):
        return {"username": row["username"], "role": row["role"]}
    return None


def list_children() -> list[str]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT username FROM parental_accounts WHERE role = 'child' ORDER BY username ASC"
        ).fetchall()
    return [row["username"] for row in rows]


def assign_task(title: str, deadline: str, assigned_by: str, assigned_to: str, encouragement: str = "") -> int:
    clean_title = title.strip()
    if not clean_title:
        raise ValueError("Task title cannot be empty.")
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO parental_tasks (title, deadline, assigned_by, assigned_to, encouragement)
            VALUES (?, ?, ?, ?, ?)
            """,
            (clean_title, deadline.strip(), assigned_by, assigned_to, encouragement.strip()),
        )
        conn.commit()
        return int(cursor.lastrowid)


def list_parental_tasks(child_username: str | None = None) -> list[dict[str, Any]]:
    with get_connection() as conn:
        if child_username:
            rows = conn.execute(
                "SELECT * FROM parental_tasks WHERE assigned_to = ? ORDER BY id DESC",
                (child_username,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM parental_tasks ORDER BY id DESC").fetchall()
    today_iso = date.today().isoformat()
    result = []
    for row in rows:
        item = dict(row)
        item["is_overdue"] = bool(
            item["status"] != "Completed" and item.get("deadline") and item["deadline"] < today_iso
        )
        result.append(item)
    return result


def update_parental_task(task_id: int, status: str | None = None, child_note: str | None = None, encouragement: str | None = None, deadline: str | None = None) -> None:
    updates: dict[str, Any] = {}
    if status in ("Assigned", "Completed", "Reschedule Requested", "Skipped"):
        updates["status"] = status
    if child_note is not None:
        updates["child_note"] = child_note.strip()
    if encouragement is not None:
        updates["encouragement"] = encouragement.strip()
    if deadline is not None:
        updates["deadline"] = deadline.strip()
    if not updates:
        return
    clause = ", ".join(f"{k} = ?" for k in updates)
    params = list(updates.values()) + [task_id]
    with get_connection() as conn:
        conn.execute(f"UPDATE parental_tasks SET {clause} WHERE id = ?", params)
        conn.commit()
