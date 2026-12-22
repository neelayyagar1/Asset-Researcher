"""The passphrase gate, for a deployed screen.

The same gate Asset Researcher stands behind, with the same properties
and for the same reason: one shared secret that keeps a stranger out of
a deployment, compared in constant time, with a backoff that removes
the easy path for a script. It is not authentication and does not
pretend to be.

It takes Streamlit as an argument instead of importing it, so the
module is importable by tests that never start a server.
"""

from __future__ import annotations

import hmac
import os
import time

FREE_ATTEMPTS = 3
MAX_DELAY = 30.0
_PURPOSE = b"asset-screener-gate-v1"
_DASHES = ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014")


def passphrase(st) -> str:
    """The shared passphrase, or "" when none is set (a local run)."""
    if os.environ.get("DEMO_PASSPHRASE"):
        return os.environ["DEMO_PASSPHRASE"]
    try:
        return str(st.secrets["DEMO_PASSPHRASE"])
    except Exception:
        return ""


def unlock_token(secret: str) -> str:
    """A digest that proves the passphrase was given, without being it."""
    if not secret:
        return ""
    return hmac.new(secret.encode("utf-8"), _PURPOSE, "sha256").hexdigest()[:32]


def delay_for(attempts: int) -> float:
    """Seconds a visitor must wait after this many wrong attempts."""
    if attempts < FREE_ATTEMPTS:
        return 0.0
    return min(2.0 ** (attempts - FREE_ATTEMPTS), MAX_DELAY)


def matches(entered: str, secret: str) -> bool:
    """Constant-time comparison, on bytes, with mail-client dashes folded.

    Bytes because `compare_digest` raises on a str holding a non-ASCII
    character, which would turn an accented keystroke into a traceback.
    """
    attempt = (entered or "").strip()
    for dash in _DASHES:
        attempt = attempt.replace(dash, "-")
    return hmac.compare_digest(attempt.encode("utf-8"), secret.encode("utf-8"))


def require(st, write, gate_markup: str, status) -> bool:
    """True once the visitor is in. Renders the gate otherwise."""
    secret = passphrase(st)
    if not secret or st.session_state.get("unlocked"):
        return True
    supplied = st.query_params.get("k") or ""
    if supplied and hmac.compare_digest(
        supplied.encode("utf-8"), unlock_token(secret).encode("utf-8")
    ):
        st.session_state["unlocked"] = True
        return True

    attempts = st.session_state.get("gate_attempts", 0)
    waited = time.monotonic() - st.session_state.get("gate_last", 0.0)
    remaining = delay_for(attempts) - waited
    waiting = max(1, int(remaining)) if remaining > 0 else 0

    write(gate_markup)
    if waiting:
        write(status(
            "warning", "Slow down",
            f"Too many attempts. Wait {waiting} seconds, then try again.",
        ))
    with st.form("gate_form", clear_on_submit=not waiting, border=False):
        entered = st.text_input(
            "Passphrase", type="password", key="gate_input",
            label_visibility="collapsed", placeholder="Passphrase",
        )
        submitted = st.form_submit_button("Enter", type="primary")
    if submitted and waiting:
        # Refused BEFORE the secret is compared. The wait is the control:
        # comparing during it would let a script guess through the window.
        write(status(
            "warning", "Slow down",
            f"Still waiting. Try again in {waiting} seconds.",
        ))
    elif submitted:
        if matches(entered, secret):
            st.session_state["unlocked"] = True
            st.session_state["gate_attempts"] = 0
            st.query_params["k"] = unlock_token(secret)
            st.rerun()
        else:
            st.session_state["gate_attempts"] = attempts + 1
            st.session_state["gate_last"] = time.monotonic()
            write(status("error", "Refused", "That passphrase is not right."))
    return False
