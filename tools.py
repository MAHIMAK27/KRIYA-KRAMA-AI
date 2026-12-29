"""Safe, allowlisted tools exposed to Sarvam AI via native function/tool calling.

Never allows arbitrary Python execution, shell commands, or filesystem access.
Destructive actions (delete_task) require explicit user confirmation.
"""

from typing import Any

from planner import plan_from_goal, save_plan_to_db
from task_manager import (
    VALID_PRIORITIES,
    VALID_STATUSES,
    complete_task as db_complete_task,
    create_task as db_create_task,
    delete_task as db_delete_task,
    get_pending_tasks as db_get_pending_tasks,
    get_task,
    list_tasks as db_list_tasks,
)

DESTRUCTIVE_TOOLS = {"delete_task"}

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "add_task",
            "description": "Create a new task in the SQLite task list.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Short task title."},
                    "description": {"type": "string", "description": "Optional task details."},
                    "priority": {
                        "type": "string",
                        "enum": list(VALID_PRIORITIES),
                        "description": "Task priority.",
                    },
                    "deadline": {
                        "type": "string",
                        "description": "Optional deadline in YYYY-MM-DD format.",
                    },
                    "estimated_minutes": {
                        "type": "integer",
                        "description": "Estimated minutes to complete the task.",
                    },
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_tasks",
            "description": "List tasks, optionally filtered by status.",
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": list(VALID_STATUSES),
                        "description": "Optional status filter.",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pending_tasks",
            "description": "Return all Pending and In Progress tasks ordered by priority.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_task",
            "description": "Mark an existing task as Completed by its task ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "ID of the task to complete."}
                },
                "required": ["task_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_task",
            "description": "Delete a task by its ID. Requires explicit user confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "ID of the task to delete."}
                },
                "required": ["task_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_daily_plan",
            "description": "Convert a natural-language goal into a realistic daily plan and save it to SQLite.",
            "parameters": {
                "type": "object",
                "properties": {
                    "goal": {"type": "string", "description": "The user's goal in plain language."},
                    "max_daily_minutes": {
                        "type": "integer",
                        "description": "Maximum minutes to schedule (default 240).",
                    },
                },
                "required": ["goal"],
            },
        },
    },
]


def execute_tool(
    name: str,
    arguments: dict[str, Any] | None = None,
    confirm_destructive: bool = False,
) -> dict[str, Any]:
    """Validate arguments and execute an allowlisted tool safely."""
    args = arguments if isinstance(arguments, dict) else {}

    if name == "add_task":
        title = str(args.get("title", "")).strip()
        if not title:
            return {"ok": False, "error": "title is required."}
        priority = str(args.get("priority", "Medium")).capitalize()
        if priority not in VALID_PRIORITIES:
            priority = "Medium"
        try:
            est_minutes = max(1, min(int(args.get("estimated_minutes", 30)), 600))
        except (TypeError, ValueError):
            est_minutes = 30
        task_id = db_create_task(
            title=title,
            description=str(args.get("description", "")),
            priority=priority,
            deadline=str(args.get("deadline", "")),
            estimated_minutes=est_minutes,
        )
        return {"ok": True, "task_id": task_id, "title": title, "priority": priority}

    if name == "list_tasks":
        status = args.get("status")
        status_filter = status if status in VALID_STATUSES else None
        tasks = db_list_tasks(status_filter=status_filter)
        return {"ok": True, "count": len(tasks), "tasks": tasks}

    if name == "get_pending_tasks":
        tasks = db_get_pending_tasks()
        return {"ok": True, "count": len(tasks), "tasks": tasks}

    if name == "complete_task":
        try:
            task_id = int(args["task_id"])
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "error": "Valid integer task_id is required."}
        ok = db_complete_task(task_id)
        if not ok:
            return {"ok": False, "error": f"Task #{task_id} not found."}
        return {"ok": True, "task_id": task_id, "status": "Completed"}

    if name == "delete_task":
        try:
            task_id = int(args["task_id"])
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "error": "Valid integer task_id is required."}
        task = get_task(task_id)
        if not task:
            return {"ok": False, "error": f"Task #{task_id} not found."}
        if not confirm_destructive:
            return {
                "ok": False,
                "confirmation_required": True,
                "tool": "delete_task",
                "arguments": {"task_id": task_id},
                "message": f"User confirmation required to delete task #{task_id}: '{task['title']}'.",
            }
        db_delete_task(task_id)
        return {"ok": True, "task_id": task_id, "deleted": True, "title": task["title"]}

    if name == "create_daily_plan":
        goal = str(args.get("goal", "")).strip()
        if not goal:
            return {"ok": False, "error": "goal is required."}
        try:
            max_min = max(30, min(int(args.get("max_daily_minutes", 240)), 600))
        except (TypeError, ValueError):
            max_min = 240
        plan = plan_from_goal(goal=goal, max_daily_minutes=max_min)
        created_ids = save_plan_to_db(plan)
        return {
            "ok": True,
            "summary": plan["summary"],
            "total_estimated_minutes": plan["total_estimated_minutes"],
            "saved_task_ids": created_ids,
        }

    return {"ok": False, "error": f"Unknown or disallowed tool: {name}"}


def generate_focus_plan(estimated_minutes: int) -> dict[str, int]:
    """Return a simple Pomodoro-style focus plan based on estimated duration."""
    total = max(5, int(estimated_minutes))
    if total <= 25:
        return {"focus_minutes": total, "break_minutes": 5, "sessions": 1}

    focus_minutes = 25
    break_minutes = 5
    sessions = (total + focus_minutes - 1) // focus_minutes
    return {
        "focus_minutes": focus_minutes,
        "break_minutes": break_minutes,
        "sessions": sessions,
    }


def export_checklist_markdown(task: dict[str, Any], subtasks: list[dict[str, Any]]) -> str:
    """Format a task and its subtasks as a downloadable Markdown checklist."""
    lines = [
        f"# {task.get('title', 'Untitled Task')}",
        "",
        f"- **Priority:** {task.get('priority', 'Medium')}",
        f"- **Status:** {task.get('status', 'Pending')}",
        f"- **Estimated Time:** {task.get('estimated_minutes', 30)} min",
    ]
    if task.get("deadline"):
        lines.append(f"- **Deadline:** {task['deadline']}")
    if task.get("description"):
        lines.extend(["", task["description"]])
    if task.get("ai_tip"):
        lines.extend(["", f"> **Starter Step:** {task['ai_tip']}"])

    lines.extend(["", "## Checklist"])
    if subtasks:
        for step in subtasks:
            mark = "x" if step.get("is_done") else " "
            lines.append(f"- [{mark}] {step.get('title', '')} ({step.get('estimated_minutes', 10)} min)")
    else:
        lines.append("- [ ] Define the first 5-minute action")

    return "\n".join(lines) + "\n"
