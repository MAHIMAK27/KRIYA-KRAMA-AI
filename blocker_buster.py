"""BLOCKER BUSTER — identifies procrastination blockers and builds gentle recovery plans."""

from datetime import datetime, timedelta
import json
import re
from typing import Any

from agent import DEFAULT_MAX_TOKENS, DEFAULT_MODEL, DEFAULT_TEMPERATURE, generate_response
from database import get_connection

BLOCKER_CATEGORIES: tuple[str, ...] = (
    "Difficult or boring subject",
    "Fear of strict teacher or boss",
    "Overwhelming workload",
    "Confusion",
    "Low motivation",
    "Distraction",
    "Exhaustion",
    "Unexpected interruption",
)

STRATEGY_HINTS: dict[str, str] = {
    "Difficult or boring subject": "Use micro-learning, simple examples, a quick self-quiz, and a 10-minute challenge.",
    "Fear of strict teacher or boss": "Provide a polite conversation script, a short preparation checklist, and a mock Q&A.",
    "Overwhelming workload": "Break it down and give a gentle 5-minute starting action.",
    "Confusion": "Explain the core idea in plain, simple language with one clear example.",
    "Low motivation": "Suggest a tiny quick win and pair it with an encouraging reward.",
    "Distraction": "Recommend a short Pomodoro focus sprint with one phone-free boundary.",
    "Exhaustion": "Suggest a short restorative break and realistic rescheduling.",
    "Unexpected interruption": "Reorganise remaining time realistically without guilt.",
}

SYSTEM_PROMPT = (
    "You are Blocker Buster inside Kriya Krama AI — a warm, encouraging, non-judgmental coach. "
    "Never diagnose or label the user negatively. Respond ONLY with valid JSON."
)


def init_blocker_db() -> None:
    """Create the blocker_logs table if it does not exist."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS blocker_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER,
                task_title TEXT NOT NULL,
                category TEXT NOT NULL,
                user_note TEXT DEFAULT '',
                working_period TEXT DEFAULT '',
                outcome TEXT NOT NULL DEFAULT 'planned',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


init_blocker_db()


def log_blocker(
    task_title: str,
    category: str,
    user_note: str = "",
    task_id: int | None = None,
    working_period: str = "",
    outcome: str = "planned",
) -> int:
    """Save a blocker event in SQLite to learn scheduling patterns gently."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO blocker_logs (task_id, task_title, category, user_note, working_period, outcome)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (task_id, task_title.strip(), category, user_note.strip(), working_period.strip(), outcome),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_blocker_patterns() -> dict[str, Any]:
    """Summarize repeated blocker categories and common working periods from SQLite."""
    with get_connection() as conn:
        cat_rows = conn.execute(
            """
            SELECT category, COUNT(*) AS cnt
            FROM blocker_logs
            GROUP BY category
            ORDER BY cnt DESC
            LIMIT 3
            """
        ).fetchall()
        period_rows = conn.execute(
            """
            SELECT working_period, COUNT(*) AS cnt
            FROM blocker_logs
            WHERE working_period != ''
            GROUP BY working_period
            ORDER BY cnt DESC
            LIMIT 1
            """
        ).fetchall()
    return {
        "top_blockers": [{"category": r["category"], "count": int(r["cnt"])} for r in cat_rows],
        "preferred_period": period_rows[0]["working_period"] if period_rows else "",
    }


def _extract_json(text: str) -> Any:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        s, e = cleaned.find("{"), cleaned.rfind("}")
        if s != -1 and e > s:
            return json.loads(cleaned[s : e + 1])
    raise ValueError("Could not parse valid JSON from Sarvam AI.")


def suggest_buffered_deadline(minutes_needed: int = 45) -> str:
    """Suggest a new completion time today with a 30-minute safety buffer."""
    target = datetime.now() + timedelta(minutes=max(10, int(minutes_needed)) + 30)
    return target.strftime("%Y-%m-%d %H:%M")


def generate_recovery_plan(
    task_title: str,
    category: str,
    user_note: str = "",
    existing_deadline: str = "",
    alternate_strategy: bool = False,
) -> dict[str, Any]:
    """Generate a personalised recovery plan using Sarvam AI."""
    hint = STRATEGY_HINTS.get(category, "Offer small, practical steps.")
    alt_instruction = "Offer a DIFFERENT creative approach than the most obvious one." if alternate_strategy else ""

    prompt = (
        f"Task: {task_title}\n"
        f"Blocker category: {category}\n"
        f"User note: {user_note or 'None'}\n"
        f"Existing deadline (do NOT overwrite): {existing_deadline or 'None'}\n"
        f"Strategy direction: {hint}\n"
        f"{alt_instruction}\n\n"
        "Respond ONLY with valid JSON:\n"
        "{\n"
        '  "encouragement": "Warm, brief encouraging message (1-2 sentences)",\n'
        '  "five_minute_start": "One tiny action to start right now",\n'
        '  "steps": ["Step 1", "Step 2", "Step 3"],\n'
        '  "estimated_minutes": 30,\n'
        '  "script_or_example": "Optional short polite script, example, or quiz question",\n'
        '  "recommended_mode": "Pomodoro" | "Focus Mode" | "Short Break" | "Reschedule"\n'
        "}"
    )

    raw = generate_response(
        prompt=prompt,
        system_prompt=SYSTEM_PROMPT,
        model=DEFAULT_MODEL,
        temperature=0.45 if alternate_strategy else DEFAULT_TEMPERATURE,
        max_tokens=DEFAULT_MAX_TOKENS,
    )
    data = _extract_json(raw)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object for the recovery plan.")

    est_min = max(10, min(int(data.get("estimated_minutes", 30) or 30), 240))
    return {
        "encouragement": str(data.get("encouragement", "It's completely okay to feel stuck. Let's take one tiny step.")).strip(),
        "five_minute_start": str(data.get("five_minute_start", f"Open '{task_title}' and look at it for 2 minutes.")).strip(),
        "steps": [str(s).strip() for s in (data.get("steps") or []) if str(s).strip()],
        "estimated_minutes": est_min,
        "script_or_example": str(data.get("script_or_example", "")).strip(),
        "recommended_mode": str(data.get("recommended_mode", "Focus Mode")).strip(),
        "suggested_deadline": suggest_buffered_deadline(est_min),
        "existing_deadline": existing_deadline,
    }
