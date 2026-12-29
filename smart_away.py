"""Opt-in, privacy-friendly Smart Away Alerts based purely on session heartbeat timing.

Never uses hidden camera, microphone, or location surveillance.
"""

import time
from typing import Any


def check_session_interruption(
    enabled: bool,
    timer_running: bool,
    last_heartbeat_ts: float,
    away_threshold_minutes: int = 10,
    now: float | None = None,
) -> dict[str, Any]:
    """Check whether an active focus session appears interrupted by elapsed inactivity."""
    if not enabled or not timer_running or last_heartbeat_ts <= 0:
        return {"interrupted": False, "idle_minutes": 0.0}

    current = now if now is not None else time.time()
    idle_minutes = max(0.0, (current - float(last_heartbeat_ts)) / 60.0)
    threshold = max(1, int(away_threshold_minutes))
    return {
        "interrupted": idle_minutes >= threshold,
        "idle_minutes": round(idle_minutes, 1),
    }
