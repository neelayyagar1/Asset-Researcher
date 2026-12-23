"""The screen workspace: criteria on the left, the ranking on the right.

The one part of the app that is not drawn by the host. A screen is
tuned by dragging weights, and a round trip to the server on every tick
of a slider is the difference between an instrument and a form. So the
workspace is a small page of its own (workspace/index.html), handed the
panel once, ranking in the browser with workspace/score.js.

The Python in scoring.py stays the reference. score.js is a port of it,
and tests/test_screener_workspace.py runs both over the same screens.
Everything outside this view - the portfolio, the company page, the
analysis under the table - is still scored here in Python, from the
screen the workspace reports back.
"""

from __future__ import annotations

import math
from pathlib import Path

from asset_screener.ui.components import display_name

FOLDER = Path(__file__).resolve().parent / "workspace"
NAME = "screen_workspace"

_component = None


def payload(panel, then: dict | None = None, notes: dict | None = None,
            researcher: str = "") -> dict:
    """The panel as the workspace reads it: one row of values per
    criterion, in company order. Floats are sent whole - a rounded value
    can change a tie, and a changed tie is a different ranking.

    `then` is the same panel a year ago with each company's price change
    since (asset_screener/history.py), laid out the same way so the same
    screen can be scored on it. `notes` is what Asset Researcher has
    written, by ticker. The Analysis view reads both; without them it
    leaves those parts out."""
    tickers = [c.ticker for c in panel.companies]
    index = {t: i for i, t in enumerate(tickers)}
    criteria, values = [], []
    for cid, criterion in panel.criteria.items():
        held = panel.values.get(cid, {})
        skipped = panel.not_applicable.get(cid, set())
        criteria.append({
            "id": cid,
            "label": criterion.label,
            "family": criterion.family,
            "unit": criterion.unit,
            "better": criterion.better if criterion.better in ("higher", "lower") else "",
            "description": criterion.description,
            "na": sorted(index[t] for t in skipped if t in index),
        })
        values.append([_finite(held.get(t)) for t in tickers])
    out = {
        "as_of": panel.as_of,
        "companies": [
            {"t": c.ticker, "n": display_name(c.name), "s": c.sector}
            for c in panel.companies
        ],
        "crit": criteria,
        "V": values,
    }
    if then:
        out["then"] = {
            "as_of": then["as_of"], "end": then["end"],
            "V": [
                [_finite(then["values"].get(cid, {}).get(t)) for t in tickers]
                for cid in panel.criteria
            ],
            "ret": [_finite(then["returns"].get(t)) for t in tickers],
        }
    if notes:
        out["notes"] = {t: notes[t] for t in tickers if t in notes}
        out["researcher"] = researcher
    return out


def _finite(x):
    if x is None or not isinstance(x, (int, float)) or not math.isfinite(x):
        return None
    return float(x)


def render(**args):
    """Draw the workspace and return what it last reported, or None."""
    global _component
    if _component is None:
        import streamlit.components.v1 as components

        _component = components.declare_component(NAME, path=str(FOLDER))
    return _component(**args, default=None)
