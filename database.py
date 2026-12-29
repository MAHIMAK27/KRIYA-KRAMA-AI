"""SQLite database setup and automatic initialization."""

from pathlib import Path
import sqlite3

DB_PATH = Path(__file__).resolve().parent / "procrastination_killer.db"


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Return a SQLite connection with row access by column name."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    """Create the tasks, subtasks, and progress tables if they do not exist."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'Medium',
                deadline TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Pending'
                    CHECK (status IN ('Pending', 'In Progress', 'Completed')),
                estimated_minutes INTEGER NOT NULL DEFAULT 30,
                ai_tip TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS subtasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                is_done INTEGER NOT NULL DEFAULT 0,
                estimated_minutes INTEGER NOT NULL DEFAULT 10,
                FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS progress (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                completed_count INTEGER NOT NULL DEFAULT 0,
                current_streak INTEGER NOT NULL DEFAULT 0,
                longest_streak INTEGER NOT NULL DEFAULT 0,
                last_completed_date TEXT DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO progress (id, completed_count, current_streak, longest_streak, last_completed_date)
            VALUES (1, 0, 0, 0, '')
            """
        )
        # Ensure existing databases migrate cleanly without deleting or mixing records.
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
        if "deadline" not in columns:
            conn.execute("ALTER TABLE tasks ADD COLUMN deadline TEXT DEFAULT ''")
        if "guest_id" not in columns:
            conn.execute("ALTER TABLE tasks ADD COLUMN guest_id TEXT NOT NULL DEFAULT 'legacy'")
        conn.commit()


# Initialize database automatically on import.
init_db()
