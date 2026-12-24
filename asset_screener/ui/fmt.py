"""How a criterion's value is printed.

One way, everywhere in the screen: a minus sign for a negative, multiples
to one decimal with a trailing x, an em dash for a value that is absent,
and never a bare "nan" or "None". Negatives used to be in parentheses in
the tables and behind a minus sign in the Analysis; a reader going from
one to the other should not have to translate. A figure that rounds to
nothing carries no sign: "(0.0%)" said a company had shrunk by nothing.
"""

from __future__ import annotations

import math

MISSING = "\u2014"
NOT_APPLICABLE = "n/a"


def _wrap(text: str, negative: bool) -> str:
    if negative and any(ch in "123456789" for ch in text):
        return f"\u2212{text}"
    return text


def value(x: float | None, unit: str) -> str:
    if x is None or not isinstance(x, (int, float)) or not math.isfinite(x):
        return MISSING
    negative = x < 0
    size = abs(x)
    if unit == "pct":
        # Insider selling is a few hundredths of a percent of a company,
        # and every one of them printed as 0.0%.
        digits = 2 if 0 < size < 0.0005 else 1
        return _wrap(f"{size * 100:,.{digits}f}%", negative)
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
    # One decimal, as the ranking shows it: 343 companies do not fit
    # into 100 whole numbers without a column of ties.
    return f"{x:.1f}"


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


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
           "Oct", "Nov", "Dec")


def day(iso: str | None) -> str:
    """An ISO date as a reader writes one: 22 Dec 2026. Empty if it is
    not a date, so a missing stamp prints nothing rather than nonsense."""
    text = str(iso or "")[:10]
    parts = text.split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return ""
    year, month, date = (int(p) for p in parts)
    if not (1 <= month <= 12 and 1 <= date <= 31):
        return ""
    return f"{date} {_MONTHS[month - 1]} {year}"
