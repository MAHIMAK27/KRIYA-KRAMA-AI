"""Sarvam AI client and native tool-calling agent loop.

Uses the official `sarvamai` Python SDK with Chat Completions V2
(`client.chat.completions_v2`) and model `sarvam-105b-conversations`.
Reads `SARVAM_API_KEY` from environment variables or Streamlit secrets.
Docs: https://docs.sarvam.ai/api/token-factory/chat-completions
"""

import json
import logging
import os
from typing import Any

try:
    from sarvamai import SarvamAI
except ImportError:
    SarvamAI = None  # type: ignore[assignment]

logger = logging.getLogger("kriya_krama.agent")

DEFAULT_MODEL = "sarvam-105b-conversations"
DEFAULT_TEMPERATURE = 0.3
DEFAULT_MAX_TOKENS = 2048
MAX_TOOL_CALLS = 3

DEFAULT_SYSTEM_PROMPT = (
    "You are Kriya Krama AI, a concise, practical, encouraging productivity assistant. "
    "Use the provided tools when managing tasks or creating daily plans."
)


class SarvamConfigError(RuntimeError):
    """Raised when SARVAM_API_KEY is missing or unconfigured."""


class SarvamAPIError(RuntimeError):
    """Raised when a Sarvam AI API request fails."""


def get_api_key() -> str | None:
    """Read SARVAM_API_KEY from environment variables or Streamlit secrets.

    Never returns placeholder values or logs/exposes the key.
    """
    env_key = os.environ.get("SARVAM_API_KEY", "").strip()
    if env_key and env_key != "your_sarvam_api_key_here":
        return env_key

    try:
        import streamlit as st

        secret_key = str(st.secrets.get("SARVAM_API_KEY", "")).strip()
        if secret_key and secret_key != "your_sarvam_api_key_here":
            return secret_key
    except Exception:
        pass

    return None


def is_api_configured() -> bool:
    """Return True if a Sarvam API key is available without exposing it."""
    return get_api_key() is not None


def _get_client() -> Any:
    """Create an authenticated SarvamAI client."""
    if SarvamAI is None:
        raise SarvamConfigError(
            "The `sarvamai` package is not installed. Run `pip install -r requirements.txt`."
        )
    api_key = get_api_key()
    if not api_key:
        raise SarvamConfigError(
            "SARVAM_API_KEY is not configured. Set it as an environment variable "
            "or in `.streamlit/secrets.toml`."
        )
    return SarvamAI(api_subscription_key=api_key)


def _classify_api_error(exc: Exception) -> SarvamAPIError:
    """Translate SDK exceptions into clear, category-specific messages without leaking secrets."""
    msg = str(exc).lower()
    err_type = type(exc).__name__

    if any(k in msg for k in ("401", "unauthorized", "invalid api key", "authentication", "forbidden", "403")):
        return SarvamAPIError(
            f"Authentication error ({err_type}): Your SARVAM_API_KEY appears invalid or unauthorized. "
            "Verify your key in Streamlit secrets or environment variables."
        )
    if any(k in msg for k in ("quota", "insufficient", "billing", "credit")):
        return SarvamAPIError(
            f"Quota error ({err_type}): Your Sarvam AI account quota or credits may be exhausted."
        )
    if any(k in msg for k in ("429", "rate limit", "too many requests")):
        return SarvamAPIError(
            f"Rate-limit error ({err_type}): Too many requests sent to Sarvam AI. "
            "Please wait a moment and try again."
        )
    if any(k in msg for k in ("timeout", "timed out", "connection", "network", "dns", "unreachable")):
        return SarvamAPIError(
            f"Network error ({err_type}): Could not reach the Sarvam AI API. "
            "Check your internet connection and try again."
        )
    return SarvamAPIError(
        f"Sarvam AI request failed ({err_type}). Please check your configuration and try again."
    )


def _log_response_metadata(response: Any, model: str) -> None:
    """Log model, finish_reason, and token usage. NEVER logs API keys or secrets."""
    choices = getattr(response, "choices", None) or []
    finish_reason = getattr(choices[0], "finish_reason", None) if choices else None
    usage = getattr(response, "usage", None)
    usage_info = {
        "prompt_tokens": getattr(usage, "prompt_tokens", None),
        "completion_tokens": getattr(usage, "completion_tokens", None),
        "total_tokens": getattr(usage, "total_tokens", None),
    } if usage is not None else None
    logger.info(
        "Sarvam response: model=%s finish_reason=%s usage=%s",
        getattr(response, "model", model),
        finish_reason,
        usage_info,
    )


def _extract_choice_content(response: Any, model: str) -> str:
    """Safely extract text content from response.choices[0].message.content."""
    _log_response_metadata(response, model)

    choices = getattr(response, "choices", None)
    if not choices:
        raise SarvamAPIError(
            f"Sarvam AI returned no choices (model={model}). Please try again."
        )

    choice = choices[0]
    finish_reason = getattr(choice, "finish_reason", None)
    message = getattr(choice, "message", None)
    if message is None:
        raise SarvamAPIError(
            f"Sarvam AI returned a choice without a message object (finish_reason={finish_reason})."
        )

    tool_calls = getattr(message, "tool_calls", None) or []
    content = getattr(message, "content", None)

    if isinstance(content, str) and content.strip():
        return content.strip()

    if tool_calls:
        raise SarvamAPIError(
            f"Sarvam AI returned tool_calls instead of text content (finish_reason={finish_reason}, "
            f"tool_calls={len(tool_calls)})."
        )

    raise SarvamAPIError(
        f"Sarvam AI returned empty content (model={model}, finish_reason={finish_reason}). "
        "If finish_reason is 'length', try shortening the prompt or increasing max_tokens."
    )


def generate_response(
    prompt: str,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    model: str = DEFAULT_MODEL,
    temperature: float = DEFAULT_TEMPERATURE,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> str:
    """Send a non-streaming prompt to Sarvam Chat Completions V2 and return the text response."""
    if not prompt or not prompt.strip():
        raise ValueError("Prompt cannot be empty.")

    safe_temperature = max(0.0, min(float(temperature), 1.0))
    safe_max_tokens = max(64, min(int(max_tokens), 4096))
    client = _get_client()

    messages: list[dict[str, str]] = []
    if system_prompt and system_prompt.strip():
        messages.append({"role": "system", "content": system_prompt.strip()})
    messages.append({"role": "user", "content": prompt.strip()})

    try:
        response: Any = client.chat.completions_v2(
            model=model,
            messages=messages,
            temperature=safe_temperature,
            max_tokens=safe_max_tokens,
            stream=False,
        )
    except SarvamConfigError:
        raise
    except Exception as exc:
        raise _classify_api_error(exc) from None

    return _extract_choice_content(response, model=model)


def run_agent(
    user_message: str,
    confirm_destructive: bool = False,
    max_tool_calls: int = MAX_TOOL_CALLS,
    model: str = DEFAULT_MODEL,
) -> dict[str, Any]:
    """Run the Sarvam tool-calling agent loop (max 3 tool calls per request)."""
    from tools import TOOL_SCHEMAS, execute_tool

    if not user_message or not user_message.strip():
        raise ValueError("Message cannot be empty.")

    cap = max(1, min(int(max_tool_calls), MAX_TOOL_CALLS))
    client = _get_client()

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": DEFAULT_SYSTEM_PROMPT},
        {"role": "user", "content": user_message.strip()},
    ]
    tool_calls_made: list[dict[str, Any]] = []
    pending_confirmation: dict[str, Any] | None = None

    for _ in range(cap):
        try:
            response: Any = client.chat.completions_v2(
                model=model,
                messages=messages,
                tools=TOOL_SCHEMAS,
                tool_choice="auto",
                temperature=DEFAULT_TEMPERATURE,
                max_tokens=DEFAULT_MAX_TOKENS,
                stream=False,
            )
        except SarvamConfigError:
            raise
        except Exception as exc:
            raise _classify_api_error(exc) from None

        _log_response_metadata(response, model)
        choices = getattr(response, "choices", None)
        if not choices:
            raise SarvamAPIError(f"Sarvam AI returned no choices (model={model}).")

        choice = choices[0]
        finish_reason = getattr(choice, "finish_reason", None)
        message = getattr(choice, "message", None)
        tool_calls = getattr(message, "tool_calls", None) or []

        if not tool_calls:
            content = getattr(message, "content", None)
            if isinstance(content, str) and content.strip():
                return {
                    "reply": content.strip(),
                    "tool_calls_made": tool_calls_made,
                    "pending_confirmation": pending_confirmation,
                }
            raise SarvamAPIError(
                f"Sarvam AI returned empty content (model={model}, finish_reason={finish_reason})."
            )

        assistant_msg: dict[str, Any] = {
            "role": "assistant",
            "content": getattr(message, "content", None) or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in tool_calls
            ],
        }
        messages.append(assistant_msg)

        for tc in tool_calls:
            fn_name = tc.function.name
            try:
                fn_args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                fn_args = {}

            result = execute_tool(fn_name, fn_args, confirm_destructive=confirm_destructive)
            tool_calls_made.append({"tool": fn_name, "arguments": fn_args, "result": result})

            if result.get("confirmation_required"):
                pending_confirmation = result

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )

    # Final synthesis call without tools after reaching the tool-call limit.
    try:
        final_resp: Any = client.chat.completions_v2(
            model=model,
            messages=messages,
            temperature=DEFAULT_TEMPERATURE,
            max_tokens=DEFAULT_MAX_TOKENS,
            stream=False,
        )
    except Exception as exc:
        raise _classify_api_error(exc) from None

    final_text = _extract_choice_content(final_resp, model=model)
    return {
        "reply": final_text,
        "tool_calls_made": tool_calls_made,
        "pending_confirmation": pending_confirmation,
    }


def suggest_micro_action(task_title: str, minutes: int = 5) -> str:
    """Turn a task into an encouraging, tiny starting action (5 min or smaller on skip)."""
    prompt = (
        f"The user wants to start working on: '{task_title}'.\n"
        f"Give ONE tiny, concrete, encouraging action they can do in {minutes} minute(s) or less. "
        "Keep it warm, non-judgmental, and under 25 words."
    )
    return generate_response(prompt=prompt, temperature=0.3, max_tokens=200)
