"""Charts, as inline SVG.

Inline SVG rather than a plotting library, for the reasons the research
note's charts are: they inherit the page's typefaces, stay sharp when a
reader zooms to check a figure, and add no dependency. Every colour is
a class the stylesheet fills from the shell's tokens, so a chart cannot
drift from the page it sits in.

Each function returns a complete <svg> with a title and a description,
because a chart with neither is an unlabeled image to a screen reader.
"""

from __future__ import annotations

import math
from html import escape


def _svg(width: int, height: int, title: str, desc: str, body: str) -> str:
    return (
        f'<svg class="as-chart" viewBox="0 0 {width} {height}" role="img" '
        f'preserveAspectRatio="xMidYMid meet">'
        f"<title>{escape(title)}</title><desc>{escape(desc)}</desc>"
        f"{body}</svg>"
    )


def histogram(
    values: list[float], marks: dict[str, float] | None = None,
    title: str = "Distribution", low: float = 0.0, high: float = 100.0,
    bins: int = 20,
) -> str:
    """How the scores are spread, with optional labelled marks on it."""
    width, height, pad_x, pad_top, pad_bottom = 560, 170, 8, 14, 26
    if not values or high <= low:
        return ""
    counts = [0] * bins
    span = high - low
    for v in values:
        slot = min(bins - 1, max(0, int((v - low) / span * bins)))
        counts[slot] += 1
    peak = max(counts) or 1
    inner_w = width - 2 * pad_x
    inner_h = height - pad_top - pad_bottom
    bar_w = inner_w / bins
    parts = []
    for i, count in enumerate(counts):
        h = inner_h * count / peak
        parts.append(
            f'<rect class="bar" x="{pad_x + i * bar_w + 1:.1f}" '
            f'y="{pad_top + inner_h - h:.1f}" width="{bar_w - 2:.1f}" '
            f'height="{h:.1f}"><title>{low + i * span / bins:.0f} to '
            f'{low + (i + 1) * span / bins:.0f}: {count}</title></rect>'
        )
    base = pad_top + inner_h
    parts.append(
        f'<line class="axis" x1="{pad_x}" y1="{base}" x2="{width - pad_x}" y2="{base}"/>'
    )
    for tick in (low, (low + high) / 2, high):
        x = pad_x + (tick - low) / span * inner_w
        anchor = "start" if tick == low else "end" if tick == high else "middle"
        parts.append(
            f'<text class="tick" x="{x:.1f}" y="{height - 8}" '
            f'text-anchor="{anchor}">{tick:.0f}</text>'
        )
    for label, at in (marks or {}).items():
        x = pad_x + (min(max(at, low), high) - low) / span * inner_w
        parts.append(
            f'<line class="mark" x1="{x:.1f}" y1="{pad_top - 4}" '
            f'x2="{x:.1f}" y2="{base}"/>'
            f'<text class="mark-label" x="{x:.1f}" y="{pad_top - 6}" '
            f'text-anchor="middle">{escape(label)}</text>'
        )
    desc = f"{len(values)} values between {low:.0f} and {high:.0f}."
    return _svg(width, height, title, desc, "".join(parts))


def bars(
    rows: list[tuple[str, float]], title: str, reference: float | None = None,
    low: float = 0.0, high: float | None = None, suffix: str = "",
    width: int = 560, toned: bool = False,
) -> str:
    """Horizontal bars, one per row, with an optional reference line.

    `toned` colours a bar by which side of the reference it ends on.
    """
    if not rows:
        return ""
    row_h, label_w, value_w, pad = 24, 210, 52, 6
    top = max((v for _, v in rows), default=0.0)
    high = high if high is not None else (top or 1.0)
    span = (high - low) or 1.0
    track = width - label_w - value_w - 2 * pad
    height = len(rows) * row_h + 10
    parts = []
    for i, (label, v) in enumerate(rows):
        y = 6 + i * row_h
        w = max(0.0, min(v, high) - low) / span * track
        shown = label if len(label) <= 32 else label[:31] + "\u2026"
        parts.append(
            f'<text class="label" x="{label_w - 8}" y="{y + 13}" '
            f'text-anchor="end">{escape(shown)}</text>'
            f'<rect class="track" x="{label_w}" y="{y + 4}" width="{track}" height="10"/>'
            f'<rect class="bar{_tone(v, reference) if toned else ""}" '
            f'x="{label_w}" y="{y + 4}" width="{w:.1f}" height="10"/>'
            f'<text class="value" x="{width - pad}" y="{y + 13}" '
            f'text-anchor="end">{v:.0f}{escape(suffix)}</text>'
        )
    if reference is not None and low <= reference <= high:
        x = label_w + (reference - low) / span * track
        parts.append(
            f'<line class="mark" x1="{x:.1f}" y1="2" x2="{x:.1f}" y2="{height - 4}"/>'
        )
    desc = "; ".join(f"{label}: {v:.0f}{suffix}" for label, v in rows[:12])
    return _svg(width, height, title, desc, "".join(parts))


def columns(points: list[tuple[str, float]], title: str) -> str:
    """A value per fiscal year, as columns. Negative years hang below."""
    if not points:
        return ""
    width, height, pad_x, pad_top, pad_bottom = 560, 180, 8, 12, 24
    values = [v for _, v in points]
    top = max(max(values), 0.0)
    bottom = min(min(values), 0.0)
    span = (top - bottom) or 1.0
    inner_h = height - pad_top - pad_bottom
    inner_w = width - 2 * pad_x
    slot = inner_w / len(points)
    zero = pad_top + inner_h * top / span
    parts = []
    for i, (label, v) in enumerate(points):
        h = inner_h * abs(v) / span
        y = zero - h if v >= 0 else zero
        css = "bar" if v >= 0 else "bar neg"
        parts.append(
            f'<rect class="{css}" x="{pad_x + i * slot + slot * 0.18:.1f}" '
            f'y="{y:.1f}" width="{slot * 0.64:.1f}" height="{max(h, 0.5):.1f}">'
            f"<title>{escape(label)}: {v:,.2f}</title></rect>"
            f'<text class="tick" x="{pad_x + i * slot + slot / 2:.1f}" '
            f'y="{height - 8}" text-anchor="middle">{escape(label)}</text>'
        )
    parts.append(
        f'<line class="axis" x1="{pad_x}" y1="{zero:.1f}" '
        f'x2="{width - pad_x}" y2="{zero:.1f}"/>'
    )
    desc = "; ".join(f"{label}: {v:,.2f}" for label, v in points)
    return _svg(width, height, title, desc, "".join(parts))


def scatter(
    points: list[tuple[str, float, float]], x_label: str, y_label: str,
    highlight: set[str] | None = None,
) -> str:
    """Two normalised scores against each other, 0 to 100 on both axes."""
    if not points:
        return ""
    size, pad = 360, 30
    inner = size - 2 * pad
    highlight = highlight or set()
    parts = [
        f'<rect class="frame" x="{pad}" y="{pad}" width="{inner}" height="{inner}"/>',
        f'<line class="grid" x1="{pad + inner / 2}" y1="{pad}" '
        f'x2="{pad + inner / 2}" y2="{pad + inner}"/>',
        f'<line class="grid" x1="{pad}" y1="{pad + inner / 2}" '
        f'x2="{pad + inner}" y2="{pad + inner / 2}"/>',
    ]
    ordered = sorted(points, key=lambda p: p[0] in highlight)
    for ticker, x, y in ordered:
        if not (math.isfinite(x) and math.isfinite(y)):
            continue
        cx = pad + min(max(x, 0), 100) / 100 * inner
        cy = pad + inner - min(max(y, 0), 100) / 100 * inner
        css = "dot hot" if ticker in highlight else "dot"
        radius = 4 if ticker in highlight else 2.5
        parts.append(
            f'<circle class="{css}" cx="{cx:.1f}" cy="{cy:.1f}" r="{radius}">'
            f"<title>{escape(ticker)}: {x:.0f}, {y:.0f}</title></circle>"
        )
    parts.append(
        f'<text class="tick" x="{pad + inner / 2}" y="{size - 8}" '
        f'text-anchor="middle">{escape(x_label)} \u2192</text>'
        f'<text class="tick" transform="translate(12 {pad + inner / 2}) rotate(-90)" '
        f'text-anchor="middle">{escape(y_label)} \u2192</text>'
    )
    desc = f"{len(points)} companies plotted on two scores from 0 to 100."
    return _svg(size, size, f"{y_label} against {x_label}", desc, "".join(parts))


# A standing in the top or bottom third is worth a colour. The middle
# third is most companies on most criteria, and colouring it would make
# every row shout.
STRONG, WEAK = 200 / 3, 100 / 3


def tone(position: float | None) -> str:
    """"good", "bad" or "" for a 0-100 standing where higher is better."""
    if position is None or not math.isfinite(position):
        return ""
    return "good" if position >= STRONG else "bad" if position <= WEAK else ""


def _tone(value: float, reference: float | None) -> str:
    if reference is None:
        return ""
    return " good" if value > reference else " bad" if value < reference else ""


def strip(position: float | None, toned: bool = False) -> str:
    """A standing from 0 to 100 as a tick on a short track."""
    if position is None or not math.isfinite(position):
        return '<span class="as-strip empty" aria-hidden="true"></span>'
    at = min(max(position, 0.0), 100.0)
    kind = tone(at) if toned else ""
    said = {"good": ", strong", "bad": ", weak"}.get(kind, "")
    name = f"as-strip {kind}" if kind else "as-strip"
    return (
        f'<span class="{name}" role="img" '
        f'aria-label="{at:.0f} out of 100{said}">'
        f'<i style="left:{at:.1f}%"></i></span>'
    )
