"""Passwordless guest workspace identity using cryptographically signed tokens.

Generates a unique `guest_id` per visitor (no login, passwords, or registration).
Uses HMAC-SHA256 signed cookies (`SameSite=Lax`, 1-year persistence) backed by
Streamlit's `st.context.cookies` and a lightweight browser cookie setter.
"""

import hashlib
import hmac
import os
from pathlib import Path
import secrets

COOKIE_NAME = "kriya_guest_id"
COOKIE_MAX_AGE_SECONDS = 365 * 24 * 60 * 60  # 1 year
_SECRET_FILE = Path(__file__).resolve().parent / ".guest_signing_secret"


def _get_signing_secret() -> bytes:
    """Return a stable HMAC signing secret from env/secrets or a local random key."""
    env_secret = os.environ.get("GUEST_SIGNING_SECRET", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")
    try:
        import streamlit as st

        s = str(st.secrets.get("GUEST_SIGNING_SECRET", "")).strip()
        if s:
            return s.encode("utf-8")
    except Exception:
        pass
    if _SECRET_FILE.exists():
        return _SECRET_FILE.read_bytes().strip()
    key = secrets.token_hex(32).encode("utf-8")
    try:
        _SECRET_FILE.write_bytes(key)
    except OSError:
        pass
    return key


def generate_guest_id() -> str:
    """Generate a cryptographically secure unique guest workspace ID."""
    return f"g_{secrets.token_urlsafe(16)}"


def sign_guest_id(guest_id: str) -> str:
    """Return `<guest_id>.<hmac_sig>` signed token."""
    sig = hmac.new(_get_signing_secret(), guest_id.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return f"{guest_id}.{sig}"


def verify_signed_guest_id(token: str | None) -> str | None:
    """Verify a signed cookie token and return the guest_id, or None if invalid/tampered."""
    if not token or "." not in token:
        return None
    guest_id, provided_sig = token.rsplit(".", 1)
    if not guest_id.startswith("g_") or len(guest_id) < 12:
        return None
    expected_sig = hmac.new(
        _get_signing_secret(), guest_id.encode("utf-8"), hashlib.sha256
    ).hexdigest()[:24]
    if hmac.compare_digest(expected_sig, provided_sig):
        return guest_id
    return None


def get_current_guest_id() -> str:
    """Resolve the current visitor's verified guest_id from session or signed browser cookie.

    Sets a persistent `SameSite=Lax` browser cookie when creating a new guest workspace.
    """
    try:
        import streamlit as st
    except ImportError:
        return "legacy"

    # 1. Reuse already-verified session value.
    if st.session_state.get("guest_id"):
        return str(st.session_state["guest_id"])

    # 2. Try reading the signed persistent cookie (Streamlit >= 1.37).
    raw_token: str | None = None
    try:
        cookies = getattr(st, "context", None)
        if cookies is not None and hasattr(cookies, "cookies"):
            raw_token = cookies.cookies.get(COOKIE_NAME)
    except Exception:
        raw_token = None

    guest_id = verify_signed_guest_id(raw_token)
    if not guest_id:
        guest_id = generate_guest_id()
        signed_token = sign_guest_id(guest_id)
        try:
            import streamlit.components.v1 as components

            components.html(
                f"""
                <script>
                    document.cookie = "{COOKIE_NAME}={signed_token}; "
                        + "max-age={COOKIE_MAX_AGE_SECONDS}; path=/; SameSite=Lax";
                </script>
                """,
                height=0,
                width=0,
            )
        except Exception:
            pass

    st.session_state["guest_id"] = guest_id
    return guest_id
