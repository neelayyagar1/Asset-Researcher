"""A table whose rows open something.

Everything else the app draws is markup handed to the host, and markup
handed to the host cannot tell the app it was clicked. A list of
holdings is a list of companies a reader wants to open, and a dropdown
under the table naming the same companies again is the long way round.
So this one table is a small page of its own (rows/index.html): it is
given the same markup and the same stylesheet as every other table, and
reports the row that was chosen.

A row is opened by giving its <tr> a `data-open` value.
"""

from __future__ import annotations

from pathlib import Path

from asset_screener.ui import theme

FOLDER = Path(__file__).resolve().parent / "rows"
NAME = "screen_rows"

_component = None


def render(html: str, key: str):
    """Draw the table. Returns {"open": value, "seq": n} once a row has
    been chosen, and None before that."""
    global _component
    if _component is None:
        import streamlit.components.v1 as components

        _component = components.declare_component(NAME, path=str(FOLDER))
    return _component(html=html, css=theme.sheet(), key=key, default=None)
