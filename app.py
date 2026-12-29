"""Procrastination Killer — polished Streamlit productivity dashboard."""

from datetime import date
import time
from typing import Any

import streamlit as st

from agent import (
    SarvamAPIError,
    SarvamConfigError,
    is_api_configured,
    run_agent,
    suggest_micro_action,
)
from blocker_buster import (
    BLOCKER_CATEGORIES,
    generate_recovery_plan,
    get_blocker_patterns,
    log_blocker,
)
from database import init_db
from email_notifications import (
    build_mailto_link,
    build_reminder_content,
    get_email_preferences,
    is_valid_email,
    save_email_preferences,
)
from planner import break_down_task, plan_from_goal, prioritize_tasks, save_plan_to_db
from task_manager import (
    VALID_PRIORITIES,
    VALID_STATUSES,
    add_subtasks,
    complete_task,
    create_task,
    delete_task,
    edit_task,
    get_highest_priority_pending_task,
    get_pending_tasks,
    get_progress,
    list_subtasks,
    list_tasks,
    toggle_subtask,
)
from parental_guidance import (
    assign_task as pg_assign_task,
    authenticate as pg_authenticate,
    create_account as pg_create_account,
    get_parental_settings,
    list_children,
    list_parental_tasks,
    set_parental_enabled,
    update_parental_task,
)
from pomodoro import (
    compute_remaining_seconds,
    default_timer_state,
    format_mmss,
    get_focus_stats,
    list_recent_sessions,
    log_focus_session,
    mode_duration_seconds,
    next_mode_after_completion,
)
from smart_away import check_session_interruption
from tools import execute_tool, export_checklist_markdown, generate_focus_plan
from voice_scheduler import (
    VoiceLimitError,
    generate_voice_schedule,
    save_schedule_to_db,
    transcribe_audio,
)

# Minimum seconds between AI API calls to safeguard usage.
API_COOLDOWN_SECONDS = 2.0

NAV_PAGES = (
    "Dashboard",
    "My Tasks",
    "AI Planner",
    "Voice Scheduler",
    "Focus Mode",
    "Blocker Buster",
    "Pomodoro",
    "Parental Guidance",
    "History",
    "Settings",
)

st.set_page_config(
    page_title="KRIYA KRAMA AI",
    page_icon="⚡",
    layout="wide",
)

# Subtle modern styling for cards, typography, and spacing.
st.markdown(
    """
    <style>
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
            padding-left: 1.5rem;
            padding-right: 1.5rem;
            max-width: 1140px;
        }
        .pk-brand {
            background: linear-gradient(135deg, #6d28d9 0%, #8b5cf6 55%, #a78bfa 100%);
            color: #ffffff;
            border-radius: 14px;
            padding: 1rem 1.1rem;
            margin-bottom: 0.75rem;
            box-shadow: 0 6px 18px rgba(109, 40, 217, 0.22);
        }
        .pk-brand h2 { margin: 0; font-size: 1.2rem; font-weight: 700; color: #ffffff; letter-spacing: 0.01em; }
        .pk-brand p { margin: 0.2rem 0 0 0; font-size: 0.82rem; color: #ede9fe; }
        .pk-hero {
            background: linear-gradient(135deg, #ede5ff 0%, #f5f2ff 100%);
            border: 1px solid #ddd6fe;
            border-radius: 16px;
            padding: 1.35rem 1.5rem;
            margin-bottom: 1.1rem;
            box-shadow: 0 4px 14px rgba(15, 23, 42, 0.05);
            overflow-wrap: anywhere;
            word-break: break-word;
            transition: transform 0.18s ease, box-shadow 0.18s ease;
        }
        .pk-hero:hover {
            transform: translateY(-2px);
            box-shadow: 0 8px 22px rgba(15, 23, 42, 0.08);
        }
        .pk-hero h2 { margin: 0 0 0.25rem 0; color: #1e293b; font-size: 1.5rem; font-weight: 700; }
        .pk-hero p { margin: 0; color: #334155; font-size: 0.95rem; }
        .pk-card-lavender { background: linear-gradient(135deg, #ede5ff 0%, #f6f3ff 100%); border-color: #d8c8ff; }
        .pk-card-sky { background: linear-gradient(135deg, #ddf5ff 0%, #effaff 100%); border-color: #b8e7fc; }
        .pk-card-mint { background: linear-gradient(135deg, #d9f8ea 0%, #eefcf5 100%); border-color: #b0eccc; }
        .pk-card-peach { background: linear-gradient(135deg, #ffe8cf 0%, #fff4e8 100%); border-color: #fbd1a2; }
        .pk-card-rose { background: linear-gradient(135deg, #ffe0ea 0%, #fff0f5 100%); border-color: #f9bfd2; }
        .pk-card-sun { background: linear-gradient(135deg, #fff3bd 0%, #fff9db 100%); border-color: #f5df7f; }
        .pk-card-periwinkle { background: linear-gradient(135deg, #e1e9ff 0%, #f0f4ff 100%); border-color: #c2d2ff; }
        .pk-card-teal { background: linear-gradient(135deg, #ddf4f3 0%, #effafa 100%); border-color: #b4e4e2; }
        .pk-badge {
            display: inline-block;
            padding: 0.18rem 0.6rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            white-space: nowrap;
        }
        .pk-high { background: #ffe0ea; color: #9f1239; }
        .pk-medium { background: #fff3bd; color: #854d0e; }
        .pk-low { background: #d9f8ea; color: #065f46; }
        div[data-testid="stVerticalBlockBorderWrapper"] {
            border-radius: 14px !important;
            box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
            transition: transform 0.15s ease, box-shadow 0.15s ease;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:hover {
            box-shadow: 0 6px 18px rgba(15, 23, 42, 0.07);
        }
        div[data-testid="stProgress"] > div > div > div {
            background: linear-gradient(90deg, #7c3aed 0%, #38bdf8 50%, #34d399 100%);
        }
        @media (max-width: 768px) {
            .block-container { padding-left: 0.75rem; padding-right: 0.75rem; }
            .pk-hero { padding: 1rem; }
            .pk-hero h2 { font-size: 1.25rem; }
        }
    </style>
    """,
    unsafe_allow_html=True,
)

init_db()


def _init_session_state() -> None:
    """Initialize all session_state keys once."""
    defaults: dict[str, Any] = {
        "nav_radio": "Dashboard",
        "chat_history": [],
        "pending_confirmation": None,
        "draft_plan": None,
        "ap_skip_level": 0,
        "ap_started_id": None,
        "ap_skipped_ids": set(),
        "last_api_call_ts": 0.0,
        "priority_notes": {},
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _check_api_cooldown() -> bool:
    """Enforce a short cooldown between AI calls to prevent accidental rapid repeats."""
    now = time.monotonic()
    elapsed = now - float(st.session_state.get("last_api_call_ts", 0.0))
    if elapsed < API_COOLDOWN_SECONDS:
        st.info("Please wait a moment before making another AI request.")
        return False
    st.session_state["last_api_call_ts"] = now
    return True


def _priority_badge(priority: str) -> str:
    cls = {"High": "pk-high", "Medium": "pk-medium", "Low": "pk-low"}.get(priority, "pk-medium")
    return f'<span class="pk-badge {cls}">{priority}</span>'


def render_sidebar() -> str:
    """Render sidebar navigation, API status, and streak metrics."""
    with st.sidebar:
        st.markdown("## ⚡ KRIYA KRAMA AI")
        st.caption("Small steps. Steady momentum.")
        st.divider()

        page = st.radio(
            "Navigation",
            options=list(NAV_PAGES),
            key="nav_radio",
            help="Switch between your dashboard, task list, AI planner, focus mode, and history.",
        )

        st.divider()
        if is_api_configured():
            st.success("Sarvam AI: Connected")
        else:
            st.warning(
                "Sarvam AI key not set. Add `SARVAM_API_KEY` to `.streamlit/secrets.toml` "
                "or environment variables."
            )

        st.divider()
        progress = get_progress()
        c1, c2 = st.columns(2)
        c1.metric("Completed", progress["completed_count"])
        c2.metric("Streak", f"{progress['current_streak']}d")
        st.caption(f"Best streak: {progress['longest_streak']} day(s)")

    return page


def render_task_card(task: dict[str, Any], key_prefix: str = "card") -> None:
    """Render a task card with edit, complete, delete, breakdown, and export controls."""
    task_id = task["id"]
    subtasks = list_subtasks(task_id)
    done_steps = sum(1 for s in subtasks if s["is_done"])

    with st.container(border=True):
        left, right = st.columns([3, 1])
        with left:
            st.markdown(
                f"{_priority_badge(task['priority'])} &nbsp; **{task['title']}**",
                unsafe_allow_html=True,
            )
            meta = [task["status"], f"{task['estimated_minutes']} min"]
            if task.get("deadline"):
                meta.append(f"Due {task['deadline']}")
            if subtasks:
                meta.append(f"{done_steps}/{len(subtasks)} steps")
            st.caption(" • ".join(meta))

            if task.get("description"):
                st.write(task["description"])
            note = st.session_state.get("priority_notes", {}).get(task_id)
            if note:
                st.info(f"Priority note: {note}")
            if task.get("ai_tip"):
                st.success(f"Starter step: {task['ai_tip']}")

        with right:
            status_idx = VALID_STATUSES.index(task["status"]) if task["status"] in VALID_STATUSES else 0
            new_status = st.selectbox(
                "Status",
                options=VALID_STATUSES,
                index=status_idx,
                key=f"{key_prefix}_status_{task_id}",
                label_visibility="collapsed",
            )
            if new_status != task["status"]:
                if new_status == "Completed":
                    complete_task(task_id)
                else:
                    edit_task(task_id, status=new_status)
                st.rerun()

            if task["status"] != "Completed":
                if st.button("✅ Done", key=f"{key_prefix}_done_{task_id}", use_container_width=True):
                    complete_task(task_id)
                    st.rerun()

            if st.button("🗑️ Delete", key=f"{key_prefix}_del_{task_id}", use_container_width=True):
                delete_task(task_id)
                st.rerun()

        if subtasks:
            for step in subtasks:
                checked = st.checkbox(
                    f"{step['title']} ({step['estimated_minutes']} min)",
                    value=bool(step["is_done"]),
                    key=f"{key_prefix}_sub_{step['id']}",
                )
                if checked != bool(step["is_done"]):
                    toggle_subtask(step["id"], checked)
                    st.rerun()

        with st.expander("Edit or actions", expanded=False):
            with st.form(f"{key_prefix}_edit_form_{task_id}"):
                e_title = st.text_input("Title", value=task["title"])
                e_desc = st.text_area("Description", value=task.get("description", ""), height=68)
                ec1, ec2, ec3 = st.columns(3)
                with ec1:
                    p_idx = VALID_PRIORITIES.index(task["priority"]) if task["priority"] in VALID_PRIORITIES else 1
                    e_prio = st.selectbox("Priority", options=VALID_PRIORITIES, index=p_idx)
                with ec2:
                    e_due = st.text_input("Deadline (YYYY-MM-DD)", value=task.get("deadline", ""))
                with ec3:
                    e_min = st.number_input("Minutes", min_value=5, max_value=480, value=int(task.get("estimated_minutes", 30)))

                if st.form_submit_button("Save Changes"):
                    try:
                        edit_task(
                            task_id,
                            title=e_title,
                            description=e_desc,
                            priority=e_prio,
                            deadline=e_due,
                            estimated_minutes=int(e_min),
                        )
                        st.success("Task updated.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

            ac1, ac2, ac3 = st.columns(3)
            with ac1:
                if st.button(
                    "✨ Break Down with AI",
                    key=f"{key_prefix}_bd_{task_id}",
                    disabled=not is_api_configured(),
                    use_container_width=True,
                ):
                    if _check_api_cooldown():
                        with st.spinner("Breaking into small steps..."):
                            try:
                                result = break_down_task(
                                    task["title"],
                                    task.get("description", ""),
                                    int(task.get("estimated_minutes", 30)),
                                )
                                add_subtasks(task_id, result["subtasks"])
                                if result["first_two_min_action"]:
                                    edit_task(task_id, ai_tip=result["first_two_min_action"])
                                st.rerun()
                            except (SarvamConfigError, SarvamAPIError) as exc:
                                st.error(str(exc))
            with ac2:
                focus = generate_focus_plan(int(task.get("estimated_minutes", 30)))
                st.caption(f"⏱️ {focus['sessions']} × {focus['focus_minutes']}m (+{focus['break_minutes']}m break)")
            with ac3:
                st.download_button(
                    "⬇️ Export MD",
                    data=export_checklist_markdown(task, subtasks),
                    file_name=f"task_{task_id}.md",
                    mime="text/markdown",
                    key=f"{key_prefix}_exp_{task_id}",
                    use_container_width=True,
                )


def render_dashboard() -> None:
    """Dashboard overview with metrics, progress bar, today's tasks, and quick add."""
    today_str = date.today().isoformat()
    all_tasks = list_tasks()
    completed = [t for t in all_tasks if t["status"] == "Completed"]
    pending = [t for t in all_tasks if t["status"] != "Completed"]
    todays_tasks = [
        t for t in all_tasks if t.get("deadline") == today_str or (t["status"] != "Completed" and not t.get("deadline"))
    ]
    ratio = (len(completed) / len(all_tasks)) if all_tasks else 0.0

    st.markdown(
        f"""
        <div class="pk-hero">
            <h2>Good to see you!</h2>
            <p>Today is {date.today().strftime('%A, %B %d, %Y')}. Start with one small win.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Today's Tasks", len(todays_tasks))
    m2.metric("Completed", len(completed))
    m3.metric("Pending", len(pending))
    m4.metric("Progress", f"{int(ratio * 100)}%")
    st.progress(ratio)

    st.markdown("### Quick Add Task")
    with st.form("dashboard_quick_add", clear_on_submit=True):
        q1, q2, q3 = st.columns([3, 1, 1])
        with q1:
            q_title = st.text_input("Task", placeholder="What needs to get done?", label_visibility="collapsed")
        with q2:
            q_prio = st.selectbox("Priority", options=VALID_PRIORITIES, index=1, label_visibility="collapsed")
        with q3:
            submitted = st.form_submit_button("Add Task", type="primary", use_container_width=True)
        if submitted:
            if not q_title.strip():
                st.warning("Please enter a task title.")
            else:
                create_task(title=q_title, priority=q_prio, deadline=today_str)
                st.success("Task added.")
                st.rerun()

    st.markdown("### Today's Focus List")
    if not todays_tasks:
        st.info("No tasks scheduled for today yet. Add one above or open the AI Planner.")
    else:
        for task in todays_tasks[:5]:
            render_task_card(task, key_prefix="dash")


def render_my_tasks() -> None:
    """Full task manager with add form, filter, AI prioritize, and CRUD cards."""
    st.header("My Tasks")

    with st.expander("➕ Add a new task", expanded=False):
        with st.form("my_tasks_add_form", clear_on_submit=True):
            c1, c2 = st.columns([2, 1])
            with c1:
                title = st.text_input("Task title", placeholder="e.g., Finish quarterly report")
                description = st.text_area("Details (optional)", height=80)
            with c2:
                priority = st.selectbox("Priority", options=VALID_PRIORITIES, index=1)
                deadline = st.text_input("Deadline (YYYY-MM-DD)", value=date.today().isoformat())
                est_min = st.number_input("Estimated minutes", min_value=5, max_value=480, value=30, step=5)
            if st.form_submit_button("Create Task", type="primary"):
                if not title.strip():
                    st.error("Task title cannot be empty.")
                else:
                    create_task(
                        title=title,
                        description=description,
                        priority=priority,
                        deadline=deadline,
                        estimated_minutes=int(est_min),
                    )
                    st.success("Task created.")
                    st.rerun()

    f1, f2 = st.columns([3, 1])
    with f1:
        status_filter = st.selectbox("Filter by status", options=["All", *VALID_STATUSES], index=0)
    with f2:
        st.write("")
        if st.button("🧠 AI Prioritize", disabled=not is_api_configured(), use_container_width=True):
            active = get_pending_tasks()
            if active and _check_api_cooldown():
                with st.spinner("Prioritizing active tasks..."):
                    try:
                        recs = prioritize_tasks(active)
                        notes = {}
                        for rec in recs:
                            edit_task(rec["id"], priority=rec["priority"])
                            if rec["reason"]:
                                notes[rec["id"]] = rec["reason"]
                        st.session_state["priority_notes"] = notes
                        st.success(f"Prioritized {len(recs)} task(s).")
                        st.rerun()
                    except (SarvamConfigError, SarvamAPIError, ValueError) as exc:
                        st.error(str(exc))

    tasks = list_tasks(status_filter=None if status_filter == "All" else status_filter)
    if not tasks:
        st.info("No tasks match this filter.")
    else:
        for task in tasks:
            render_task_card(task, key_prefix="list")


def render_ai_planner() -> None:
    """Natural-language goal planner with editable draft plan + AI tool-calling chat."""
    st.header("AI Planner & Assistant")

    tab_plan, tab_chat = st.tabs(["🗓️ Daily Plan Generator", "💬 Sarvam AI Chat"])

    with tab_plan:
        st.caption("Describe your goal in plain language. Edit the generated plan before saving.")
        with st.form("goal_planner_form"):
            goal = st.text_input(
                "Your goal",
                placeholder="e.g., I need to complete my project and study Python.",
            )
            max_min = st.slider("Daily capacity (minutes)", 60, 480, 240, step=30)
            gen_clicked = st.form_submit_button(
                "Generate Plan",
                type="primary",
                disabled=not is_api_configured(),
            )
        if gen_clicked:
            if not goal.strip():
                st.warning("Please enter a goal first.")
            elif _check_api_cooldown():
                with st.spinner("Designing a realistic daily plan..."):
                    try:
                        st.session_state["draft_plan"] = plan_from_goal(goal, max_daily_minutes=max_min)
                    except (SarvamConfigError, SarvamAPIError, ValueError) as exc:
                        st.error(f"Could not generate plan: {exc}")

        draft = st.session_state.get("draft_plan")
        if draft:
            st.success(f"{draft['summary']} ({draft['total_estimated_minutes']} min total)")
            if draft.get("overloaded"):
                st.warning("This plan slightly exceeds your daily capacity. Consider reducing minutes or deferring a task.")

            edited_tasks: list[dict[str, Any]] = []
            for idx, item in enumerate(draft["tasks"]):
                with st.container(border=True):
                    c1, c2, c3 = st.columns([3, 1, 1])
                    t_title = c1.text_input("Title", value=item["title"], key=f"draft_t_{idx}")
                    p_idx = VALID_PRIORITIES.index(item["priority"]) if item["priority"] in VALID_PRIORITIES else 1
                    t_prio = c2.selectbox("Priority", VALID_PRIORITIES, index=p_idx, key=f"draft_p_{idx}")
                    t_min = c3.number_input("Min", 5, 480, int(item["estimated_minutes"]), key=f"draft_m_{idx}")
                    t_due = st.text_input("Deadline (YYYY-MM-DD)", value=item["deadline"], key=f"draft_d_{idx}")
                    t_desc = st.text_input("Description", value=item["description"], key=f"draft_desc_{idx}")
                    edited_tasks.append(
                        {
                            "title": t_title,
                            "description": t_desc,
                            "priority": t_prio,
                            "deadline": t_due,
                            "estimated_minutes": int(t_min),
                            "steps": item["steps"],
                        }
                    )

            sc1, sc2 = st.columns(2)
            with sc1:
                if st.button("Save Plan to My Tasks", type="primary", use_container_width=True):
                    try:
                        updated_plan = {**draft, "tasks": edited_tasks}
                        saved_ids = save_plan_to_db(updated_plan)
                        st.session_state["draft_plan"] = None
                        st.success(f"Saved {len(saved_ids)} task(s)!")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
            with sc2:
                if st.button("Discard Draft", use_container_width=True):
                    st.session_state["draft_plan"] = None
                    st.rerun()

    with tab_chat:
        st.caption("Chat with Sarvam AI. It can add, list, complete, delete tasks, or create a daily plan.")
        for msg in st.session_state["chat_history"]:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        pending = st.session_state.get("pending_confirmation")
        if pending and pending.get("tool") == "delete_task":
            st.warning(pending["message"])
            cc1, cc2 = st.columns(2)
            if cc1.button("Confirm Delete", type="primary"):
                res = execute_tool("delete_task", pending["arguments"], confirm_destructive=True)
                msg = f"Deleted task #{res['task_id']}." if res.get("ok") else res.get("error", "Delete failed.")
                st.session_state["chat_history"].append({"role": "assistant", "content": msg})
                st.session_state["pending_confirmation"] = None
                st.rerun()
            if cc2.button("Cancel Delete"):
                st.session_state["chat_history"].append({"role": "assistant", "content": "Deletion cancelled."})
                st.session_state["pending_confirmation"] = None
                st.rerun()

        user_prompt = st.chat_input(
            "Ask Sarvam AI (e.g., 'List my pending tasks' or 'Add task: Read chapter 3')",
            disabled=not is_api_configured(),
        )
        if user_prompt and _check_api_cooldown():
            st.session_state["chat_history"].append({"role": "user", "content": user_prompt})
            with st.spinner("Thinking..."):
                try:
                    result = run_agent(user_prompt, confirm_destructive=False)
                    st.session_state["chat_history"].append({"role": "assistant", "content": result["reply"]})
                    st.session_state["pending_confirmation"] = result.get("pending_confirmation")
                except (SarvamConfigError, SarvamAPIError, ValueError) as exc:
                    st.session_state["chat_history"].append(
                        {"role": "assistant", "content": f"Sorry, something went wrong: {exc}"}
                    )
            st.rerun()


def render_focus_mode() -> None:
    """Anti-procrastination Focus Mode showing one task at a time."""
    st.header("Focus Mode")
    st.caption("Just one task. One small action. You've got this.")

    skip_level: int = int(st.session_state.get("ap_skip_level", 0))
    action_minutes = 5 if skip_level == 0 else max(1, 5 - (skip_level * 2))
    task = get_highest_priority_pending_task(exclude_ids=st.session_state.get("ap_skipped_ids", set()))

    if not task:
        st.success("All pending tasks are complete! Great job keeping up your momentum.")
        return

    task_id = task["id"]
    action_key = f"focus_action_{task_id}_{skip_level}"
    if action_key not in st.session_state:
        fallback = f"Spend {action_minutes} minute(s) just opening what you need for '{task['title']}'."
        if is_api_configured():
            try:
                st.session_state[action_key] = suggest_micro_action(task["title"], minutes=action_minutes)
            except (SarvamConfigError, SarvamAPIError):
                st.session_state[action_key] = fallback
        else:
            st.session_state[action_key] = fallback

    st.markdown(
        f"""
        <div class="pk-hero">
            <p>CURRENT FOCUS TASK</p>
            <h2>{task['title']}</h2>
            <p>Priority: {task['priority']} • Est: {task['estimated_minutes']} min</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.info(f"**Your {action_minutes}-minute starting action:** {st.session_state[action_key]}")

    if st.session_state.get("ap_started_id") == task_id:
        st.success("You started! Stay gently with this single step.")

    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button(
            "▶️ Start",
            type="primary",
            use_container_width=True,
            help="Marks this task as In Progress so you build momentum.",
        ):
            edit_task(task_id, status="In Progress")
            st.session_state["ap_started_id"] = task_id
            st.rerun()
    with c2:
        if st.button(
            "✅ Complete",
            use_container_width=True,
            help="Marks this task Completed and updates your daily streak.",
        ):
            complete_task(task_id)
            st.session_state["ap_skip_level"] = 0
            st.session_state["ap_started_id"] = None
            st.balloons()
            st.rerun()
    with c3:
        if st.button(
            "⏭️ Skip (make it smaller)",
            use_container_width=True,
            help="Shrinks the starting action so it feels easier to begin.",
        ):
            st.session_state["ap_skip_level"] = min(skip_level + 1, 2)
            st.rerun()


def render_history() -> None:
    """Completed tasks history and persisted streak metrics."""
    st.header("History & Progress")
    progress = get_progress()

    c1, c2, c3 = st.columns(3)
    c1.metric("Total Completed", progress["completed_count"])
    c2.metric("Current Streak", f"{progress['current_streak']} day(s)")
    c3.metric("Longest Streak", f"{progress['longest_streak']} day(s)")

    completed_tasks = list_tasks(status_filter="Completed")
    st.markdown(f"### Completed Tasks ({len(completed_tasks)})")
    if not completed_tasks:
        st.info("No completed tasks yet. Finish one in Focus Mode to start your streak!")
        return

    for task in completed_tasks:
        with st.container(border=True):
            left, right = st.columns([4, 1])
            with left:
                st.markdown(f"✅ ~~{task['title']}~~")
                st.caption(f"{task['priority']} • {task['estimated_minutes']} min")
            with right:
                if st.button("Reopen", key=f"reopen_{task['id']}", use_container_width=True):
                    edit_task(task["id"], status="Pending")
                    st.rerun()


def render_voice_scheduler() -> None:
    """Voice-Based Intelligent Scheduler using Sarvam STT (saaras:v4) + smart timetable."""
    st.header("🎙️ Voice-Based Intelligent Scheduler")
    st.caption(
        "Speak in English, Kannada, or code-mixed speech (max 30 seconds per recording). "
        "Review your transcript, then generate a conflict-free timetable."
    )

    audio = st.audio_input("Record your daily plan")
    if audio is not None:
        if st.button(
            "Transcribe Audio (Sarvam saaras:v4)",
            type="primary",
            disabled=not is_api_configured(),
            help="Uses automatic language detection for English, Kannada, and code-mixed speech.",
        ):
            if _check_api_cooldown():
                with st.spinner("Transcribing with Sarvam AI..."):
                    try:
                        res = transcribe_audio(audio.getvalue(), filename=getattr(audio, "name", "recording.wav"))
                        st.session_state["voice_transcript"] = res["transcript"]
                        st.session_state["voice_lang"] = res["language_code"]
                        st.success(f"Transcribed (detected language: {res['language_code']}).")
                    except (VoiceLimitError, SarvamConfigError, SarvamAPIError, ValueError) as exc:
                        st.error(str(exc))

    transcript = st.text_area(
        "Confirm or edit transcript",
        value=st.session_state.get("voice_transcript", ""),
        height=110,
        placeholder="Your transcript will appear here (or type your spoken plan directly to test).",
        help="Correct any words before generating your schedule.",
    )
    st.session_state["voice_transcript"] = transcript

    hc1, hc2 = st.columns(2)
    with hc1:
        work_start = st.text_input("Preferred start (HH:MM)", value="09:00")
    with hc2:
        work_end = st.text_input("Preferred end (HH:MM)", value="18:00")

    if st.button(
        "Generate Smart Schedule",
        type="primary",
        disabled=not is_api_configured() or not transcript.strip(),
        help="Adds 15-min gaps between tasks, 30-min safety buffers, and breaks for long sessions.",
    ):
        if _check_api_cooldown():
            with st.spinner("Building your conflict-free timetable..."):
                try:
                    st.session_state["voice_schedule"] = generate_voice_schedule(
                        transcript, work_start=work_start, work_end=work_end
                    )
                except (SarvamConfigError, SarvamAPIError, ValueError) as exc:
                    st.error(str(exc))

    schedule = st.session_state.get("voice_schedule")
    if schedule:
        if schedule.get("conflicts"):
            for conflict in schedule["conflicts"]:
                st.warning(f"⚠️ Conflict: {conflict}")

        st.subheader(f"Daily Timeline ({schedule['work_start']} – {schedule['work_end']})")
        entries = schedule.get("entries", [])
        for idx, entry in enumerate(entries):
            kind = entry.get("kind", "task")
            icon = {"appointment": "📌", "break": "☕", "task": "🎯"}.get(kind, "🎯")
            est_badge = " • _AI estimate_" if entry.get("is_ai_estimate") else ""
            with st.container(border=True):
                c1, c2 = st.columns([1, 3])
                with c1:
                    st.markdown(f"**{entry['start_time']} – {entry['end_time']}**")
                    st.caption(f"{entry['duration_minutes']} min")
                with c2:
                    st.markdown(
                        f"{icon} **{entry['title']}** &nbsp; {_priority_badge(entry['priority'])}{est_badge}",
                        unsafe_allow_html=True,
                    )
                    if entry.get("description"):
                        st.write(entry["description"])
                    if kind == "task":
                        st.caption(f"Buffered completion deadline: **{entry['buffered_deadline']}**")

        b1, b2 = st.columns(2)
        with b1:
            if st.button("✅ Approve & Save to SQLite", type="primary", use_container_width=True):
                saved_ids = save_schedule_to_db(schedule)
                st.session_state["voice_schedule"] = None
                st.success(f"Saved {len(saved_ids)} task(s) to My Tasks!")
                st.rerun()
        with b2:
            if st.button("🔄 Clear / Regenerate", use_container_width=True):
                st.session_state["voice_schedule"] = None
                st.rerun()


def render_pomodoro() -> None:
    """Optional Pomodoro Focus timer with Smart Away Alerts (opt-in)."""
    st.header("⏱️ Pomodoro Focus")
    st.caption("Default 25/5/15 rhythm. Long break after every 4 completed focus sessions.")

    pstate: dict[str, Any] = st.session_state.setdefault("pomo_state", default_timer_state())
    stats = get_focus_stats()

    m1, m2, m3 = st.columns(3)
    m1.metric("Focus Sessions", stats["sessions"])
    m2.metric("Total Focus Minutes", stats["minutes"])
    m3.metric("Current Cycle", f"{pstate['completed_focus_count'] % 4} / 4")

    with st.expander("Customize durations & alerts", expanded=False):
        dc1, dc2, dc3 = st.columns(3)
        f_min = dc1.number_input("Focus (min)", 1, 120, int(pstate["focus_minutes"]))
        sb_min = dc2.number_input("Short break (min)", 1, 30, int(pstate["short_break_minutes"]))
        lb_min = dc3.number_input("Long break (min)", 5, 60, int(pstate["long_break_minutes"]))
        if not pstate["running"]:
            pstate["focus_minutes"] = int(f_min)
            pstate["short_break_minutes"] = int(sb_min)
            pstate["long_break_minutes"] = int(lb_min)
            pstate["remaining_seconds"] = mode_duration_seconds(pstate, pstate["mode"])

        st.checkbox(
            "Enable opt-in Smart Away Alerts (timer heartbeat only — no camera/mic/location)",
            value=st.session_state.get("smart_away_enabled", False),
            key="smart_away_enabled",
        )
        away_threshold = st.number_input("Away alert threshold (minutes)", 1, 60, 10, key="away_threshold_min")

    pending = get_pending_tasks()
    task_map = {t["id"]: t["title"] for t in pending}
    options = [None, *task_map.keys()]
    selected_tid = st.selectbox(
        "Link timer to a task (optional)",
        options=options,
        format_func=lambda tid: "No linked task" if tid is None else task_map[tid],
    )
    pstate["linked_task_id"] = selected_tid
    pstate["linked_task_title"] = task_map.get(selected_tid, "") if selected_tid else ""

    # Opt-in Smart Away Alert check
    away_status = check_session_interruption(
        enabled=bool(st.session_state.get("smart_away_enabled", False)),
        timer_running=bool(pstate["running"]),
        last_heartbeat_ts=float(pstate.get("last_heartbeat_ts", 0.0)),
        away_threshold_minutes=int(away_threshold),
    )
    if away_status["interrupted"]:
        st.warning(
            f"It looks like your session may have been paused or interrupted "
            f"({away_status['idle_minutes']} min since last activity)."
        )
        aw1, aw2, aw3 = st.columns(3)
        if aw1.button("Pause Session", use_container_width=True):
            pstate["remaining_seconds"] = compute_remaining_seconds(pstate)
            pstate["running"] = False
            pstate["last_heartbeat_ts"] = time.time()
            st.rerun()
        if aw2.button("I'm Back — Resume", type="primary", use_container_width=True):
            pstate["last_heartbeat_ts"] = time.time()
            st.rerun()
        if aw3.button("Reset & Reschedule", use_container_width=True):
            pstate["running"] = False
            pstate["remaining_seconds"] = mode_duration_seconds(pstate, pstate["mode"])
            pstate["last_heartbeat_ts"] = time.time()
            st.rerun()

    remaining = compute_remaining_seconds(pstate)
    mode_label = {"focus": "Focus", "short_break": "Short Break", "long_break": "Long Break"}.get(
        pstate["mode"], "Focus"
    )
    st.markdown(
        f"""
        <div class="pk-hero" style="text-align:center;">
            <p>{mode_label.upper()}</p>
            <h2 style="font-size:3rem;">{format_mmss(remaining)}</h2>
            <p>{pstate['linked_task_title'] or 'Stay gently with one task.'}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if pstate["running"] and remaining == 0:
        dur_min = max(1, mode_duration_seconds(pstate, pstate["mode"]) // 60)
        log_focus_session(pstate["linked_task_id"], pstate["linked_task_title"], pstate["mode"], dur_min)
        if pstate["mode"] == "focus":
            pstate["completed_focus_count"] = int(pstate["completed_focus_count"]) + 1
            st.balloons()
            st.success("Focus session complete! Logged to SQLite.")
        else:
            st.info("Break finished! Ready for your next focus session.")
        pstate["mode"] = next_mode_after_completion(pstate["mode"], pstate["completed_focus_count"])
        pstate["running"] = False
        pstate["remaining_seconds"] = mode_duration_seconds(pstate, pstate["mode"])
        pstate["last_heartbeat_ts"] = time.time()
        st.rerun()

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        if not pstate["running"]:
            if st.button("▶️ Start / Resume", type="primary", use_container_width=True):
                pstate["target_end_ts"] = time.time() + remaining
                pstate["running"] = True
                pstate["last_heartbeat_ts"] = time.time()
                st.rerun()
        else:
            if st.button("⏸️ Pause", use_container_width=True):
                pstate["remaining_seconds"] = remaining
                pstate["running"] = False
                pstate["last_heartbeat_ts"] = time.time()
                st.rerun()
    with c2:
        if st.button("🔄 Refresh Timer", use_container_width=True):
            pstate["last_heartbeat_ts"] = time.time()
            st.rerun()
    with c3:
        if st.button("✅ Log & Complete", use_container_width=True):
            dur_min = max(1, mode_duration_seconds(pstate, pstate["mode"]) // 60)
            log_focus_session(pstate["linked_task_id"], pstate["linked_task_title"], pstate["mode"], dur_min)
            if pstate["mode"] == "focus":
                pstate["completed_focus_count"] = int(pstate["completed_focus_count"]) + 1
            pstate["mode"] = next_mode_after_completion(pstate["mode"], pstate["completed_focus_count"])
            pstate["running"] = False
            pstate["remaining_seconds"] = mode_duration_seconds(pstate, pstate["mode"])
            pstate["last_heartbeat_ts"] = time.time()
            st.success("Session logged!")
            st.rerun()
    with c4:
        if st.button("⏹️ Reset", use_container_width=True):
            pstate["running"] = False
            pstate["remaining_seconds"] = mode_duration_seconds(pstate, pstate["mode"])
            pstate["last_heartbeat_ts"] = time.time()
            st.rerun()

    recent = list_recent_sessions(limit=5)
    if recent:
        st.markdown("### Recent Sessions")
        for s in recent:
            st.caption(f"• {s['mode'].replace('_', ' ').title()} — {s['duration_minutes']} min" + (f" ({s['task_title']})" if s.get("task_title") else ""))


def render_parental_guidance() -> None:
    """Optional Parental Guidance (disabled by default; shares task status only)."""
    st.header("👨‍👩‍👧 Optional Parental Guidance")
    st.info(
        "Privacy notice: This optional feature is **disabled by default**. It shares **task status only** "
        "and never shares private AI conversations. External email/SMS notifications are not configured."
    )

    settings = get_parental_settings()
    consent = st.checkbox(
        "I understand and consent to enabling transparent parent/child task status sharing.",
        value=bool(settings.get("consent_accepted")),
    )
    enabled = st.toggle(
        "Enable Parental Guidance",
        value=bool(settings.get("enabled")),
        disabled=not consent,
    )
    if int(enabled) != int(settings.get("enabled", 0)) or int(consent) != int(settings.get("consent_accepted", 0)):
        set_parental_enabled(enabled=enabled, consent_accepted=consent)
        st.rerun()

    if not enabled:
        st.caption("Parental Guidance is currently disabled.")
        return

    user = st.session_state.get("pg_user")
    if not user:
        t_login, t_reg = st.tabs(["Sign In", "Create Profile"])
        with t_login:
            with st.form("pg_login"):
                u = st.text_input("Username")
                p = st.text_input("Password", type="password")
                if st.form_submit_button("Sign In", type="primary"):
                    auth = pg_authenticate(u, p)
                    if auth:
                        st.session_state["pg_user"] = auth
                        st.rerun()
                    else:
                        st.error("Invalid username or password.")
        with t_reg:
            with st.form("pg_register"):
                u = st.text_input("New Username (min 3 chars)")
                p = st.text_input("Password (min 6 chars)", type="password")
                r = st.selectbox("Role", options=["parent", "child"])
                if st.form_submit_button("Create Account"):
                    try:
                        pg_create_account(u, p, r)
                        st.success(f"Created {r} account '{u}'. You can sign in now.")
                    except Exception as exc:
                        st.error(f"Could not create account: {exc}")
        return

    st.success(f"Signed in as **{user['username']}** ({user['role']})")
    if st.button("Sign Out"):
        st.session_state["pg_user"] = None
        st.rerun()

    if user["role"] == "parent":
        st.subheader("Assign a Task")
        children = list_children()
        if not children:
            st.caption("No child profiles created yet. Create one in the Create Profile tab.")
        else:
            with st.form("pg_assign", clear_on_submit=True):
                t_title = st.text_input("Task title")
                t_child = st.selectbox("Assign to", options=children)
                t_due = st.text_input("Deadline (YYYY-MM-DD)", value=date.today().isoformat())
                t_enc = st.text_input("Encouragement note (optional)")
                if st.form_submit_button("Assign Task", type="primary"):
                    try:
                        pg_assign_task(t_title, t_due, user["username"], t_child, t_enc)
                        st.success("Task assigned!")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

        st.subheader("Assigned Tasks Status")
        for item in list_parental_tasks():
            with st.container(border=True):
                flag = " • ⚠️ **OVERDUE**" if item.get("is_overdue") else ""
                flag += " • ⏭️ **SKIPPED**" if item["status"] == "Skipped" else ""
                st.markdown(f"**{item['title']}** → `{item['assigned_to']}` ({item['status']}){flag}")
                if item.get("child_note"):
                    st.caption(f"Child note: {item['child_note']}")
                enc = st.text_input("Send encouragement", value=item.get("encouragement", ""), key=f"pg_enc_{item['id']}")
                if st.button("Update Encouragement", key=f"pg_save_enc_{item['id']}"):
                    update_parental_task(item["id"], encouragement=enc)
                    st.success("Saved encouragement note.")
                    st.rerun()
    else:
        st.subheader("My Assigned Tasks")
        tasks = list_parental_tasks(child_username=user["username"])
        if not tasks:
            st.info("No tasks assigned yet.")
        for item in tasks:
            with st.container(border=True):
                st.markdown(f"**{item['title']}** ({item['status']}) • Due: {item.get('deadline') or 'None'}")
                if item.get("encouragement"):
                    st.success(f"Parent note: {item['encouragement']}")
                c1, c2 = st.columns(2)
                if c1.button("✅ Mark Complete", key=f"pg_done_{item['id']}", use_container_width=True):
                    update_parental_task(item["id"], status="Completed")
                    st.rerun()
                if c2.button("Request Reschedule", key=f"pg_resched_{item['id']}", use_container_width=True):
                    update_parental_task(item["id"], status="Reschedule Requested", child_note="Requested more time.")
                    st.rerun()


def render_blocker_buster() -> None:
    """Friendly conversational Blocker Buster module."""
    st.header("🧩 Blocker Buster")
    st.caption("Delays happen to everyone. Tell me what's in the way and we'll build a gentle recovery plan.")

    patterns = get_blocker_patterns()
    if patterns["top_blockers"]:
        with st.expander("Your scheduling patterns (saved locally in SQLite)", expanded=False):
            for b in patterns["top_blockers"]:
                st.write(f"• {b['category']}: **{b['count']}** time(s)")
            if patterns["preferred_period"]:
                st.caption(f"Most logged working period: **{patterns['preferred_period']}**")

    pending = get_pending_tasks()
    task_options = {t["id"]: t for t in pending}
    selected_id = st.selectbox(
        "Which task feels stuck or delayed?",
        options=[*task_options.keys(), None],
        format_func=lambda tid: "Custom / other task" if tid is None else task_options[tid]["title"],
    )
    if selected_id is not None:
        selected_task = task_options[selected_id]
        task_title = selected_task["title"]
        existing_deadline = selected_task.get("deadline", "")
    else:
        task_title = st.text_input("Task name", placeholder="e.g., Prepare physics presentation")
        existing_deadline = ""

    category = st.selectbox("What's making this hard right now?", options=list(BLOCKER_CATEGORIES))
    user_note = st.text_area(
        "Anything else you want to share? (optional)",
        height=75,
        placeholder="e.g., I don't know how to start the introduction.",
    )
    period = st.selectbox("Current working period", options=["Morning", "Afternoon", "Evening", "Night"])

    if st.button(
        "Generate Recovery Plan",
        type="primary",
        disabled=not is_api_configured() or not task_title.strip(),
    ):
        if _check_api_cooldown():
            with st.spinner("Creating your gentle recovery plan..."):
                try:
                    plan = generate_recovery_plan(
                        task_title=task_title,
                        category=category,
                        user_note=user_note,
                        existing_deadline=existing_deadline,
                    )
                    log_blocker(task_title, category, user_note, selected_id, period, "planned")
                    st.session_state["bb_plan"] = plan
                    st.session_state["bb_context"] = {
                        "task_id": selected_id,
                        "task_title": task_title,
                        "category": category,
                        "user_note": user_note,
                        "existing_deadline": existing_deadline,
                    }
                except (SarvamConfigError, SarvamAPIError, ValueError) as exc:
                    st.error(str(exc))

    plan = st.session_state.get("bb_plan")
    ctx = st.session_state.get("bb_context", {})
    if plan:
        st.success(plan["encouragement"])
        st.info(f"**5-minute starting action:** {plan['five_minute_start']}")

        if plan.get("steps"):
            st.markdown("### Recovery Steps")
            for i, step in enumerate(plan["steps"], start=1):
                st.write(f"{i}. {step}")

        if plan.get("script_or_example"):
            with st.expander("Helpful script / example / quick quiz", expanded=True):
                st.write(plan["script_or_example"])

        st.caption(
            f"Suggested deadline (with +30m safety buffer): **{plan['suggested_deadline']}**"
            + (f" • Existing deadline preserved: **{plan['existing_deadline']}**" if plan.get("existing_deadline") else "")
        )

        c1, c2, c3 = st.columns(3)
        with c1:
            if st.button("▶️ Start Now", type="primary", use_container_width=True):
                if ctx.get("task_id") is not None:
                    edit_task(ctx["task_id"], status="In Progress")
                    st.session_state["ap_started_id"] = ctx["task_id"]
                st.session_state["nav_radio"] = "Focus Mode"
                st.rerun()
        with c2:
            if st.button("📅 Reschedule (with buffer)", use_container_width=True):
                if ctx.get("task_id") is not None:
                    new_due = plan["suggested_deadline"].split(" ")[0]
                    edit_task(ctx["task_id"], deadline=new_due)
                    st.success(f"Updated task deadline to {new_due} (buffer applied).")
                else:
                    create_task(title=ctx.get("task_title", "Task"), deadline=plan["suggested_deadline"].split(" ")[0])
                    st.success("Added rescheduled task to My Tasks.")
        with c3:
            if st.button("🔄 Change Strategy", use_container_width=True):
                if _check_api_cooldown():
                    with st.spinner("Trying a different strategy..."):
                        try:
                            st.session_state["bb_plan"] = generate_recovery_plan(
                                task_title=ctx.get("task_title", task_title),
                                category=ctx.get("category", category),
                                user_note=ctx.get("user_note", user_note),
                                existing_deadline=ctx.get("existing_deadline", ""),
                                alternate_strategy=True,
                            )
                            st.rerun()
                        except (SarvamConfigError, SarvamAPIError, ValueError) as exc:
                            st.error(str(exc))


def render_settings() -> None:
    """User-triggered mailto email reminders (no login, SMTP, or API keys)."""
    st.header("⚙️ Email Reminder Settings")
    st.info(
        "No SMTP, passwords, or email API keys required. Enter your email below to generate "
        "prefilled reminders that open in your own email app so you can review and send them."
    )

    active_email = st.session_state.get("user_email", "")
    prefs = get_email_preferences(active_email)
    with st.form("email_prefs_form"):
        email = st.text_input("Your Email Address", value=active_email, placeholder="you@example.com")
        summary_time = st.text_input("Preferred Daily Summary Time (HH:MM)", value=prefs.get("summary_time", "08:30"))
        n_upcoming = st.checkbox("Upcoming tasks", value=bool(prefs.get("notify_upcoming", 1)))
        n_deadlines = st.checkbox("Approaching deadlines", value=bool(prefs.get("notify_deadlines", 1)))
        n_overdue = st.checkbox("Overdue tasks", value=bool(prefs.get("notify_overdue", 1)))
        n_summary = st.checkbox("Daily schedule summary", value=bool(prefs.get("notify_daily_summary", 1)))
        n_pomo = st.checkbox("Pomodoro completion", value=bool(prefs.get("notify_pomodoro", 0)))

        if st.form_submit_button("Save Email & Preferences", type="primary"):
            try:
                saved_email = save_email_preferences(
                    email=email,
                    notify_upcoming=n_upcoming,
                    notify_deadlines=n_deadlines,
                    notify_overdue=n_overdue,
                    notify_daily_summary=n_summary,
                    notify_pomodoro=n_pomo,
                    summary_time=summary_time,
                )
                st.session_state["user_email"] = saved_email
                st.success(f"Saved email & preferences for {saved_email}!")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    st.divider()
    st.subheader("📧 Open Email Reminder")
    target = st.session_state.get("user_email", "")
    if not is_valid_email(target):
        st.caption("Save a valid email address above to generate prefilled reminder links.")
        return

    reminder_type = st.selectbox(
        "Reminder type",
        options=["upcoming", "deadline", "overdue", "daily_summary", "pomodoro"],
        format_func=lambda k: {
            "upcoming": "Upcoming Task",
            "deadline": "Approaching Deadline",
            "overdue": "Overdue Task",
            "daily_summary": "Daily Schedule Summary",
            "pomodoro": "Pomodoro Completion",
        }[k],
    )
    pending_tasks = get_pending_tasks()
    sample_title = pending_tasks[0]["title"] if pending_tasks else "My Task"
    sample_deadline = pending_tasks[0].get("deadline", "") if pending_tasks else ""
    subject, body = build_reminder_content(
        reminder_type,
        task_title=sample_title,
        deadline=sample_deadline,
        tasks=pending_tasks,
    )
    mailto_url = build_mailto_link(target, subject, body)
    st.link_button("📨 Open Email Reminder", mailto_url, use_container_width=True)

    st.caption("No email app configured? Copy the reminder text below:")
    st.code(f"To: {target}\nSubject: {subject}\n\n{body}", language="text")


def main() -> None:
    _init_session_state()
    page = render_sidebar()

    if page == "Dashboard":
        render_dashboard()
    elif page == "My Tasks":
        render_my_tasks()
    elif page == "AI Planner":
        render_ai_planner()
    elif page == "Voice Scheduler":
        render_voice_scheduler()
    elif page == "Focus Mode":
        render_focus_mode()
    elif page == "Blocker Buster":
        render_blocker_buster()
    elif page == "Pomodoro":
        render_pomodoro()
    elif page == "Parental Guidance":
        render_parental_guidance()
    elif page == "History":
        render_history()
    elif page == "Settings":
        render_settings()


if __name__ == "__main__":
    main()
