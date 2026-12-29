# ⚡ KRIYA KRAMA AI
Procrastination Killer

A lightweight, modular Python **Streamlit** productivity app powered by **Sarvam AI** (`sarvam-105b` via Chat Completions V2). It turns overwhelming goals into small, realistic daily plans, executes safe task tools via native function calling, and helps you beat procrastination one small step at a time.

## Features
- **Dashboard** – Today's tasks, completed/pending counts, progress bar, and quick add.
- **My Tasks** – Full SQLite CRUD (create, edit, complete, delete), status filter, AI prioritization, micro-step breakdown, Pomodoro focus estimate, and Markdown export.
- **AI Planner** – Converts natural-language goals into an editable daily plan and saves validated tasks to SQLite, plus a **Sarvam AI Chat** powered by native tool calling (max 3 tool calls per request, confirmation required before deleting).
- **Focus Mode** – Anti-procrastination mode showing one highest-priority task at a time with a 5-minute starting action, **Start**, **Complete**, and **Skip (make it smaller)** buttons.
- **History** – Completed task archive with Reopen button and persisted streak metrics.

## Project Structure
```text
Procrastination_Killer/
├── app.py                        # Streamlit entry point & UI
├── agent.py                      # Sarvam AI SDK client & tool-calling loop
├── planner.py                    # Goal-to-plan generation & JSON validation
├── tools.py                      # Allowlisted tools & execution helpers
├── task_manager.py               # Parameterized SQLite CRUD & streak tracking
├── database.py                   # SQLite setup & automatic initialization
├── requirements.txt              # Lightweight Python dependencies
├── .gitignore                    # Excludes secrets, DB files, and caches
└── .streamlit/
    └── secrets.toml.example      # Example secrets template
```

## Local Setup
1. **Install dependencies** (Python 3.11–3.13):
   ```bash
   pip install -r requirements.txt
   ```
2. **Configure your API key**:
   Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and add your Sarvam AI key:
   ```toml
   SARVAM_API_KEY = "your_actual_sarvam_api_key"
   ```
   *(Alternatively, set the `SARVAM_API_KEY` environment variable.)*
3. **Run the app**:
   ```bash
   streamlit run app.py
   ```

## Deploy to Streamlit Community Cloud
1. Push this repository to **GitHub** (confirm `.streamlit/secrets.toml` is **not** committed — it is excluded by `.gitignore`).
2. Go to [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
3. Click **New app**, select your repository and branch, and set **Main file path** to `app.py`.
4. Open **Advanced settings → Secrets** and add:
   ```toml
   SARVAM_API_KEY = "your_actual_sarvam_api_key"
   ```
5. Click **Deploy**.

> **Note on SQLite persistence:** On Streamlit Community Cloud, local SQLite files live on ephemeral container storage and may reset when the app restarts or redeploys. For personal/local use, `procrastination_killer.db` persists automatically on disk.

## Deployment Checklist
- [x] `app.py` is the entry point
- [x] Lightweight dependencies listed in `requirements.txt` (`streamlit`, `sarvamai`)
- [x] Relative, deployment-safe SQLite path (`Path(__file__).resolve().parent / "procrastination_killer.db"`)
- [x] `SARVAM_API_KEY` read from environment variables or `st.secrets`
- [x] `.streamlit/secrets.toml` excluded in `.gitignore`
- [x] No hardcoded credentials or local absolute paths
