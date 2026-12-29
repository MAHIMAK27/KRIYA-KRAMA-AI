"""Voice-Based Intelligent Scheduler using Sarvam Speech-to-Text (saaras:v4) and chat planning."""

from datetime import date, datetime, timedelta
import io
import json
import re
from typing import Any
import wave

from agent import DEFAULT_MAX_TOKENS, DEFAULT_MODEL, DEFAULT_TEMPERATURE, SarvamAPIError, _get_client, generate_response
from task_manager import VALID_PRIORITIES, create_task

STT_MODEL = "saaras:v4"
MAX_REST_AUDIO_SECONDS = 30.0
GAP_MINUTES = 15
SAFETY_BUFFER_MINUTES = 30
LONG_SESSION_MINUTES = 90
BREAK_MINUTES = 15

EXTRACTION_SYSTEM_PROMPT = (
    "You extract structured tasks and fixed appointments from spoken or typed plans. "
    "Understand English, Kannada, and code-mixed speech. Never invent fixed appointments. "
    "Respond ONLY with valid JSON."
)


class VoiceLimitError(ValueError):
    """Raised when an audio recording exceeds the 30-second REST STT limit."""


def get_wav_duration_seconds(audio_bytes: bytes) -> float | None:
    """Return WAV duration in seconds if audio_bytes is a readable WAV, else None."""
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate > 0:
                return frames / float(rate)
    except Exception:
        return None
    return None


def detect_audio_format(audio_bytes: bytes, fallback_name: str = "recording.wav") -> tuple[str, str]:
    """Detect actual audio extension and MIME type from magic bytes (never blindly rename to WAV)."""
    header = audio_bytes[:16]
    if header.startswith(b"RIFF") and header[8:12] == b"WAVE":
        return "recording.wav", "audio/wav"
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return "recording.webm", "audio/webm"
    if header.startswith(b"OggS"):
        return "recording.ogg", "audio/ogg"
    if header.startswith(b"ID3") or header[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "recording.mp3", "audio/mpeg"
    if len(header) >= 8 and header[4:8] == b"ftyp":
        return "recording.m4a", "audio/mp4"
    if header.startswith(b"fLaC"):
        return "recording.flac", "audio/flac"

    lower = fallback_name.lower()
    if lower.endswith(".webm"):
        return "recording.webm", "audio/webm"
    if lower.endswith(".ogg"):
        return "recording.ogg", "audio/ogg"
    if lower.endswith(".mp3"):
        return "recording.mp3", "audio/mpeg"
    if lower.endswith(".m4a") or lower.endswith(".mp4"):
        return "recording.m4a", "audio/mp4"
    return fallback_name or "recording.wav", "audio/wav"


def _sanitize_error_detail(exc: Exception) -> tuple[Any, str]:
    """Extract HTTP status code and sanitized error message from Sarvam SDK exceptions."""
    status = getattr(exc, "status_code", None)
    body = getattr(exc, "body", None)
    detail = ""
    if isinstance(body, dict):
        err_obj = body.get("error") if isinstance(body.get("error"), dict) else body
        detail = str(err_obj.get("message") or err_obj.get("detail") or body)
    elif body is not None:
        detail = str(body)
    else:
        detail = str(exc)

    # Never leak API keys in error messages.
    detail = re.sub(r"(sk_[A-Za-z0-9_\-]{6,})", "[REDACTED]", detail)
    detail = re.sub(r"(api[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+", r"\1[REDACTED]", detail, flags=re.IGNORECASE)
    return status, detail.strip()[:300]


def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "recording.wav",
    language_code: str = "unknown",
) -> dict[str, Any]:
    """Transcribe microphone audio via Sarvam STT (`saaras:v4`) with `mode="transcribe"`.

    Preserves the actual audio format and MIME type, checks length against the 30s REST limit,
    and surfaces sanitized HTTP status / `e.body` diagnostics on API errors.
    """
    if not audio_bytes:
        raise ValueError("Audio recording is empty. Please record again before transcribing.")

    duration = get_wav_duration_seconds(audio_bytes)
    if duration is not None and duration > MAX_REST_AUDIO_SECONDS:
        raise VoiceLimitError(
            f"Recording is {duration:.1f}s long, which exceeds Sarvam's "
            f"{int(MAX_REST_AUDIO_SECONDS)}-second REST limit. Please record a shorter clip "
            "(under 30 seconds) or split your plan into two recordings."
        )

    detected_name, mime_type = detect_audio_format(audio_bytes, fallback_name=filename)
    client = _get_client()
    audio_file = io.BytesIO(audio_bytes)
    audio_file.name = detected_name

    try:
        response: Any = client.speech_to_text.transcribe(
            file=(detected_name, audio_file, mime_type),
            model=STT_MODEL,
            mode="transcribe",
            language_code=language_code,
        )
    except Exception as exc:
        status, detail = _sanitize_error_detail(exc)
        low = detail.lower()
        prefix = f"HTTP {status}" if status is not None else type(exc).__name__

        if status in (401, 403) or "unauthorized" in low or "invalid api" in low or "expired" in low:
            raise SarvamAPIError(
                f"Sarvam STT authentication error ({prefix}): API key may be invalid or expired. {detail}"
            ) from None
        if status == 402 or "credit" in low or "quota" in low or "insufficient" in low:
            raise SarvamAPIError(
                f"Sarvam STT credit/quota error ({prefix}): Insufficient credits on your account. {detail}"
            ) from None
        if status in (400, 415) or "format" in low or "unsupported" in low or "invalid audio" in low:
            raise SarvamAPIError(
                f"Sarvam STT audio/request error ({prefix}, sent as {mime_type}): {detail}"
            ) from None
        raise SarvamAPIError(
            f"Sarvam Speech-to-Text failed ({prefix}): {detail or 'Please check your audio and try again.'}"
        ) from None

    transcript = str(getattr(response, "transcript", "") or "").strip()
    detected_lang = str(getattr(response, "language_code", language_code) or "auto").strip()
    if not transcript:
        raise SarvamAPIError("Sarvam STT returned an empty transcript. Please try speaking more clearly.")

    return {
        "transcript": transcript,
        "language_code": detected_lang,
        "duration_seconds": duration,
        "mime_type": mime_type,
    }


def _parse_hhmm(value: str, fallback: str) -> datetime:
    """Parse HH:MM on today's date with a safe fallback."""
    today = date.today()
    for candidate in (value, fallback):
        if isinstance(candidate, str):
            m = re.fullmatch(r"(\d{1,2}):(\d{2})", candidate.strip())
            if m:
                h, mn = int(m.group(1)), int(m.group(2))
                if 0 <= h <= 23 and 0 <= mn <= 59:
                    return datetime(today.year, today.month, today.day, h, mn)
    return datetime(today.year, today.month, today.day, 9, 0)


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


def _overlaps(start: datetime, end: datetime, busy: list[tuple[datetime, datetime, str]]) -> bool:
    return any(start < b_end and end > b_start for b_start, b_end, _ in busy)


def build_timetable(
    extracted: dict[str, Any],
    work_start: str = "09:00",
    work_end: str = "18:00",
) -> dict[str, Any]:
    """Deterministically build a non-overlapping daily timetable with gaps, buffers, and breaks."""
    start_dt = _parse_hhmm(extracted.get("preferred_start") or work_start, work_start)
    end_dt = _parse_hhmm(extracted.get("preferred_end") or work_end, work_end)
    if end_dt <= start_dt:
        end_dt = start_dt + timedelta(hours=8)

    # 1. Place explicit fixed appointments first (never invented).
    busy: list[tuple[datetime, datetime, str]] = []
    entries: list[dict[str, Any]] = []
    for appt in extracted.get("fixed_appointments", []) or []:
        if not isinstance(appt, dict):
            continue
        title = str(appt.get("title", "")).strip()
        a_start_str = str(appt.get("start_time", "")).strip()
        if not title or not a_start_str:
            continue
        a_start = _parse_hhmm(a_start_str, work_start)
        dur = max(10, int(appt.get("duration_minutes", 30) or 30))
        a_end = a_start + timedelta(minutes=dur)
        busy.append((a_start, a_end, title))
        entries.append(
            {
                "kind": "appointment",
                "title": title,
                "description": str(appt.get("description", "Fixed appointment")).strip(),
                "start_time": a_start.strftime("%H:%M"),
                "end_time": a_end.strftime("%H:%M"),
                "duration_minutes": dur,
                "priority": "High",
                "buffered_deadline": a_end.strftime("%H:%M"),
                "is_ai_estimate": False,
            }
        )

    # 2. Sort tasks by priority (High -> Medium -> Low).
    prio_rank = {"High": 0, "Medium": 1, "Low": 2}
    raw_tasks = [t for t in (extracted.get("tasks", []) or []) if isinstance(t, dict) and str(t.get("title", "")).strip()]
    raw_tasks.sort(key=lambda t: prio_rank.get(str(t.get("priority", "Medium")).capitalize(), 1))

    cursor = start_dt
    work_streak = 0
    conflicts: list[str] = []

    for task in raw_tasks:
        title = str(task.get("title", "")).strip()
        prio = str(task.get("priority", "Medium")).capitalize()
        if prio not in VALID_PRIORITIES:
            prio = "Medium"

        est_flag = bool(task.get("is_duration_estimate", False))
        raw_dur = task.get("duration_minutes")
        try:
            dur = max(10, min(int(raw_dur), 240))
        except (TypeError, ValueError):
            dur = 45
            est_flag = True

        # Schedule a break after long continuous working sessions.
        if work_streak >= LONG_SESSION_MINUTES:
            b_end = cursor + timedelta(minutes=BREAK_MINUTES)
            if b_end <= end_dt and not _overlaps(cursor, b_end, busy):
                entries.append(
                    {
                        "kind": "break",
                        "title": "Short Break",
                        "description": "Recharge, stretch, and hydrate.",
                        "start_time": cursor.strftime("%H:%M"),
                        "end_time": b_end.strftime("%H:%M"),
                        "duration_minutes": BREAK_MINUTES,
                        "priority": "Low",
                        "buffered_deadline": b_end.strftime("%H:%M"),
                        "is_ai_estimate": False,
                    }
                )
                cursor = b_end
                work_streak = 0

        # Find earliest non-overlapping slot with a 15-minute gap after previous items.
        placed = False
        while cursor + timedelta(minutes=dur) <= end_dt:
            t_end = cursor + timedelta(minutes=dur)
            if _overlaps(cursor, t_end, busy):
                # Advance past the overlapping appointment + gap.
                blocking = [b_end for b_start, b_end, _ in busy if cursor < b_end and t_end > b_start]
                cursor = max(blocking) + timedelta(minutes=GAP_MINUTES)
                work_streak = 0
                continue

            buffered_end = t_end + timedelta(minutes=SAFETY_BUFFER_MINUTES)
            explicit_deadline = str(task.get("deadline", "")).strip()
            deadline_label = explicit_deadline if explicit_deadline else f"{buffered_end.strftime('%H:%M')} (AI estimate)"

            entries.append(
                {
                    "kind": "task",
                    "title": title,
                    "description": str(task.get("description", "")).strip(),
                    "start_time": cursor.strftime("%H:%M"),
                    "end_time": t_end.strftime("%H:%M"),
                    "duration_minutes": dur,
                    "priority": prio,
                    "buffered_deadline": f"{buffered_end.strftime('%H:%M')}" + (
                        f" (due {explicit_deadline})" if explicit_deadline else " (+30m buffer)"
                    ),
                    "deadline_note": deadline_label,
                    "is_ai_estimate": est_flag or not explicit_deadline,
                }
            )
            busy.append((cursor, t_end, title))
            cursor = t_end + timedelta(minutes=GAP_MINUTES)
            work_streak += dur
            placed = True
            break

        if not placed:
            conflicts.append(
                f"'{title}' ({dur} min, {prio}) could not fit between {start_dt.strftime('%H:%M')} "
                f"and {end_dt.strftime('%H:%M')}. Consider moving it to tomorrow or extending hours."
            )

    entries.sort(key=lambda e: e["start_time"])
    return {
        "work_start": start_dt.strftime("%H:%M"),
        "work_end": end_dt.strftime("%H:%M"),
        "entries": entries,
        "conflicts": conflicts,
    }


def generate_voice_schedule(
    transcript: str,
    work_start: str = "09:00",
    work_end: str = "18:00",
) -> dict[str, Any]:
    """Extract tasks & fixed appointments from a transcript and build a conflict-checked timetable."""
    clean = transcript.strip()
    if not clean:
        raise ValueError("Transcript cannot be empty.")

    prompt = (
        f"Today: {date.today().isoformat()}\n"
        f"Preferred hours: {work_start} to {work_end}\n"
        f"Transcript:\n\"\"\"{clean}\"\"\"\n\n"
        "Extract tasks, fixed appointments (ONLY if explicitly mentioned), priorities, durations, "
        "and explicit deadlines. If duration is missing, estimate realistically and set "
        "is_duration_estimate=true.\n\n"
        "Return ONLY valid JSON:\n"
        "{\n"
        '  "preferred_start": "09:00",\n'
        '  "preferred_end": "18:00",\n'
        '  "fixed_appointments": [\n'
        '    {"title": "Meeting", "start_time": "14:00", "duration_minutes": 60, "description": ""}\n'
        "  ],\n"
        '  "tasks": [\n'
        '    {"title": "Task", "description": "", "priority": "High", "duration_minutes": 45, '
        '"is_duration_estimate": false, "deadline": ""}\n'
        "  ]\n"
        "}"
    )

    raw = generate_response(
        prompt=prompt,
        system_prompt=EXTRACTION_SYSTEM_PROMPT,
        model=DEFAULT_MODEL,
        temperature=DEFAULT_TEMPERATURE,
        max_tokens=DEFAULT_MAX_TOKENS,
    )
    extracted = _extract_json(raw)
    if not isinstance(extracted, dict):
        raise ValueError("Expected a JSON object from Sarvam AI.")
    return build_timetable(extracted, work_start=work_start, work_end=work_end)


def save_schedule_to_db(schedule: dict[str, Any]) -> list[int]:
    """Persist scheduled tasks (excluding break blocks) into SQLite."""
    saved_ids: list[int] = []
    today_iso = date.today().isoformat()
    for entry in schedule.get("entries", []):
        if entry.get("kind") != "task":
            continue
        title = str(entry.get("title", "")).strip()
        if not title:
            continue
        desc_parts = [
            f"Scheduled: {entry.get('start_time', '')}–{entry.get('end_time', '')}",
            f"Buffered deadline: {entry.get('buffered_deadline', '')}",
        ]
        if entry.get("description"):
            desc_parts.append(str(entry["description"]))
        task_id = create_task(
            title=title,
            description=" | ".join(desc_parts),
            priority=str(entry.get("priority", "Medium")),
            deadline=today_iso,
            estimated_minutes=max(5, int(entry.get("duration_minutes", 30))),
        )
        saved_ids.append(task_id)
    return saved_ids
