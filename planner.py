"""AI planner using Sarvam AI to convert goals into realistic, validated task plans."""

from datetime import date, timedelta
import json
import re
from typing import Any

from agent import DEFAULT_MAX_TOKENS, DEFAULT_MODEL, DEFAULT_TEMPERATURE, generate_response
from task_manager import VALID_PRIORITIES, add_subtasks, create_task

PLANNER_SYSTEM_PROMPT = (
    "You are a concise task planner. Respond with valid JSON only. "
    "No markdown prose, no explanations, no reasoning traces."
)


def _extract_json(text: str) -> Any:
    """Extract a JSON object or array from an LLM response string."""
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = cleaned.find(open_ch)
        end = cleaned.rfind(close_ch)
        if start != -1 and end > start:
            return json.loads(cleaned[start : end + 1])

    raise ValueError("Could not parse valid JSON from Sarvam AI response.")


def _validate_iso_date(value: Any, fallback: str) -> str:
    """Return a valid YYYY-MM-DD date string or the fallback."""
    if isinstance(value, str):
        candidate = value.strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", candidate):
            return candidate
    return fallback


def validate_plan(plan: Any, max_daily_minutes: int = 240) -> dict[str, Any]:
    """Validate and normalize a structured goal plan returned by Sarvam AI.

    Accepts `duration_minutes` (preferred) or `estimated_minutes` per task.
    Raises ValueError if the JSON structure is invalid or has no usable tasks.
    """
    if not isinstance(plan, dict):
        raise ValueError("Plan must be a JSON object.")

    raw_tasks = plan.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError("Plan must contain a non-empty 'tasks' list.")

    default_deadline = (date.today() + timedelta(days=1)).isoformat()
    validated_tasks: list[dict[str, Any]] = []
    total_minutes = 0

    for item in raw_tasks:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        if not title:
            continue

        priority = str(item.get("priority", "Medium")).capitalize()
        if priority not in VALID_PRIORITIES:
            priority = "Medium"

        raw_duration = item.get("duration_minutes", item.get("estimated_minutes", 30))
        try:
            duration_min = max(5, min(int(raw_duration), max_daily_minutes))
        except (TypeError, ValueError):
            duration_min = 30

        raw_steps = item.get("steps", [])
        steps: list[dict[str, Any]] = []
        if isinstance(raw_steps, list):
            for step in raw_steps:
                if isinstance(step, dict):
                    step_title = str(step.get("title", "")).strip()
                    try:
                        step_min = max(1, int(step.get("duration_minutes", step.get("estimated_minutes", 10))))
                    except (TypeError, ValueError):
                        step_min = 10
                else:
                    step_title = str(step).strip()
                    step_min = 10
                if step_title:
                    steps.append({"title": step_title, "estimated_minutes": step_min})

        if not steps:
            steps.append({"title": f"Spend 5 minutes starting '{title}'", "estimated_minutes": 5})

        validated_tasks.append(
            {
                "title": title,
                "description": str(item.get("description", "")).strip(),
                "priority": priority,
                "deadline": _validate_iso_date(item.get("deadline"), default_deadline),
                "duration_minutes": duration_min,
                "estimated_minutes": duration_min,
                "steps": steps,
            }
        )
        total_minutes += duration_min

    if not validated_tasks:
        raise ValueError("No valid tasks found after JSON validation.")

    plan_title = str(plan.get("title") or plan.get("summary") or "Daily Plan").strip()
    return {
        "title": plan_title,
        "summary": plan_title,
        "total_estimated_minutes": total_minutes,
        "overloaded": total_minutes > max_daily_minutes,
        "tasks": validated_tasks,
    }


def plan_from_goal(
    goal: str,
    max_daily_minutes: int = 240,
    start_date: date | None = None,
) -> dict[str, Any]:
    """Convert a natural-language goal into a validated JSON plan with tasks and steps."""
    clean_goal = goal.strip()
    if not clean_goal:
        raise ValueError("Goal cannot be empty.")

    today = start_date or date.today()
    max_daily_minutes = max(30, min(int(max_daily_minutes), 600))

    prompt = (
        f"Date: {today.isoformat()}\n"
        f"Goal: {clean_goal}\n"
        f"Max total duration: {max_daily_minutes} minutes.\n\n"
        "Return ONLY valid JSON with these keys:\n"
        "{\n"
        '  "title": "Short plan title",\n'
        '  "tasks": [\n'
        "    {\n"
        '      "title": "Short task title",\n'
        '      "priority": "High",\n'
        '      "duration_minutes": 45,\n'
        '      "description": "Concrete, small action to complete",\n'
        f'      "deadline": "{today.isoformat()}"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    raw = generate_response(
        prompt=prompt,
        system_prompt=PLANNER_SYSTEM_PROMPT,
        model=DEFAULT_MODEL,
        temperature=DEFAULT_TEMPERATURE,
        max_tokens=DEFAULT_MAX_TOKENS,
    )
    parsed = _extract_json(raw)
    return validate_plan(parsed, max_daily_minutes=max_daily_minutes)


def save_plan_to_db(plan: dict[str, Any]) -> list[int]:
    """Validate a plan dict and save all tasks and steps to SQLite."""
    validated = validate_plan(plan)
    created_ids: list[int] = []

    for task in validated["tasks"]:
        task_id = create_task(
            title=task["title"],
            description=task["description"],
            priority=task["priority"],
            deadline=task["deadline"],
            estimated_minutes=task["estimated_minutes"],
        )
        add_subtasks(task_id, task["steps"])
        created_ids.append(task_id)

    return created_ids


def break_down_task(title: str, description: str = "", estimated_minutes: int = 30) -> dict[str, Any]:
    """Break a single task into 3-6 small, concrete micro-steps with a 2-minute starter tip."""
    prompt = (
        f"Break this task into 3 to 6 concrete micro-steps.\n"
        f"Task: {title}\n"
        f"Details: {description or 'None'}\n"
        f"Estimated total time: {estimated_minutes} minutes\n\n"
        "Respond ONLY with valid JSON:\n"
        "{\n"
        '  "first_two_min_action": "One tiny action to start right now",\n'
        '  "subtasks": [\n'
        '    {"title": "Step description", "estimated_minutes": 10}\n'
        "  ]\n"
        "}"
    )

    raw = generate_response(
        prompt=prompt,
        system_prompt=PLANNER_SYSTEM_PROMPT,
        model=DEFAULT_MODEL,
        temperature=DEFAULT_TEMPERATURE,
        max_tokens=DEFAULT_MAX_TOKENS,
    )
    data = _extract_json(raw)
    subtasks = [
        {
            "title": str(item.get("title", "")).strip(),
            "estimated_minutes": max(1, int(item.get("estimated_minutes", 10))),
        }
        for item in data.get("subtasks", [])
        if str(item.get("title", "")).strip()
    ]
    if not subtasks:
        raise ValueError("No valid subtasks returned by Sarvam AI.")
    return {
        "first_two_min_action": str(data.get("first_two_min_action", "")).strip(),
        "subtasks": subtasks,
    }


def prioritize_tasks(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Suggest High/Medium/Low priority and a short rationale for each active task."""
    if not tasks:
        return []

    compact = [
        {
            "id": t["id"],
            "title": t["title"],
            "deadline": t.get("deadline", ""),
            "estimated_minutes": t.get("estimated_minutes", 30),
            "current_priority": t.get("priority", "Medium"),
        }
        for t in tasks
        if t.get("status") != "Completed"
    ]
    if not compact:
        return []

    prompt = (
        "Prioritize these tasks using urgency, impact, and momentum.\n"
        f"Tasks JSON:\n{json.dumps(compact, ensure_ascii=False)}\n\n"
        "Respond ONLY with a valid JSON array:\n"
        '[{"id": 1, "priority": "High" | "Medium" | "Low", "reason": "Short 1-sentence rationale"}]'
    )

    raw = generate_response(
        prompt=prompt,
        system_prompt=PLANNER_SYSTEM_PROMPT,
        model=DEFAULT_MODEL,
        temperature=DEFAULT_TEMPERATURE,
        max_tokens=DEFAULT_MAX_TOKENS,
    )
    data = _extract_json(raw)
    if not isinstance(data, list):
        raise ValueError("Expected a JSON array of prioritized tasks.")

    results: list[dict[str, Any]] = []
    for item in data:
        if "id" not in item:
            continue
        priority = str(item.get("priority", "Medium")).capitalize()
        if priority not in VALID_PRIORITIES:
            priority = "Medium"
        results.append(
            {
                "id": int(item["id"]),
                "priority": priority,
                "reason": str(item.get("reason", "")).strip(),
            }
        )
    return results
