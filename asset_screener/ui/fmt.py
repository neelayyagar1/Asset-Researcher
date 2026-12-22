"""How a criterion's value is printed.

Published-research conventions, the same ones the research note uses,
because a reader moves between the two products and a figure should not
change its clothes on the way: negatives in parentheses, multiples to
one decimal with a trailing x, an em dash for a value that is absent,
and never a bare "nan" or "None".
"""

from __future__ import annotations

import math

MISSING = "\u2014"
NOT_APPLICABLE = "n/a"


def _wrap(text: str, negative: bool) -> str:
    return f"({text})" if negative else text


def value(x: float | None, unit: str) -> str:
    if x is None or not isinstance(x, (int, float)) or not math.isfinite(x):
        return MISSING
    negative = x < 0
    size = abs(x)
    if unit == "pct":
        return _wrap(f"{size * 100:,.1f}%", negative)
    if unit == "x":
        return _wrap(f"{size:,.1f}x", negative)
    if unit == "usd":
        if size >= 1e12:
            text = f"${size / 1e12:,.2f}T"
        elif size >= 1e9:
            text = f"${size / 1e9:,.1f}B"
        elif size >= 1e6:
            text = f"${size / 1e6:,.1f}M"
        else:
            text = f"${size:,.0f}"
        return _wrap(text, negative)
    if unit == "days":
        return _wrap(f"{size:,.0f}", negative)
    if unit == "count":
        return _wrap(f"{size:,.0f}", negative)
    if unit == "score":
        text = f"{size:,.0f}" if float(size).is_integer() else f"{size:,.2f}"
        return _wrap(text, negative)
    return _wrap(f"{size:,.2f}", negative)


def score(x: float | None, method: str = "percentile") -> str:
    if x is None or not math.isfinite(x):
        return MISSING
    if method == "zscore":
        return f"{x:+.2f}"
    return f"{x:.0f}"


def share(x: float | None) -> str:
    if x is None or not math.isfinite(x):
        return MISSING
    return f"{x * 100:.0f}%"


def unit_hint(unit: str) -> str:
    """What a reader types into a filter box for this unit."""
    return {
        "pct": "%", "x": "x", "usd": "$ billions", "days": "days",
        "count": "", "score": "", "ratio": "",
    }.get(unit, "")


def to_filter_value(typed: float, unit: str) -> float:
    """A typed filter threshold, in the units the panel holds."""
    if unit == "pct":
        return typed / 100.0
    if unit == "usd":
        return typed * 1e9
    return typed
