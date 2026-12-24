"""The browser's Back and Forward, heard.

Each view has its own address (screener_app._follow_address), so Back
stays in the app. But the browser changes the address without sending
anything to the app, and the page would sit unchanged under a new
address. This is a page with nothing on it (address/index.html) that
listens for that and asks the app to draw again.
"""

from __future__ import annotations

from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "address"
NAME = "screen_address"

_component = None


def listen(key: str = "address_listener"):
    """Mount the listener. What it returns is only a reason to redraw."""
    global _component
    if _component is None:
        import streamlit.components.v1 as components

        _component = components.declare_component(NAME, path=str(FOLDER))
    return _component(key=key, default=None)
