"""The screen's markup. Every function is pure and escapes what it prints.

Company names come from the SEC and criterion labels can come from a
reader's upload, so nothing reaches the page unescaped - including the
things that look like they could not possibly contain markup.
"""

from __future__ import annotations

import re
from functools import lru_cache
from html import escape
from pathlib import Path

import yaml

from asset_screener.ui import charts, fmt

_CONTROL = {c: None for c in range(32) if c not in (9, 10, 13)}
_BETWEEN = re.compile(r">\s+<")
_RUNS = re.compile(r"\s{2,}")


def _t(value: object) -> str:
    return escape(str(value).translate(_CONTROL))


def text(value: object) -> str:
    """Escape a value for the page. For the view, which composes a few
    lines of its own around values that came from data."""
    return _t(value)


def _one_line(markup: str) -> str:
    """Streamlit's Markdown pass reads indented HTML as a code block."""
    return _RUNS.sub(" ", _BETWEEN.sub("><", markup.strip()))


# Abbreviations EDGAR writes without vowels, which are not initials.
_ABBREVIATED = {"LTD", "GRP", "MFG", "HLDGS", "INTL", "TR", "CTR", "SVCS", "FINL", "BK"}
_SMALL_WORDS = {"OF", "AND", "THE", "FOR"}
_KEPT = {"REIT", "USA", "US", "LLC", "PLC", "NV", "SA", "AG", "LP"}
_COMPANY_WORDS = {"CORP", "CORP.", "INC", "INC.", "CO", "CO."}


def _is_initials(word: str) -> bool:
    """TJX, CSX, AT&T: capitals with no vowel among them, or joined by
    an ampersand. A guess, and the only one a name alone allows."""
    letters = word.strip(".,")
    if "&" in letters and len(letters) > 1:
        return True
    return (
        letters.isalpha() and 2 <= len(letters) <= 4
        and not set(letters) & set("AEIOU") and letters not in _ABBREVIATED
    )


@lru_cache(maxsize=1)
def _listed_names() -> dict[str, str]:
    """The names the rule below gets wrong. See `config/names.yaml`."""
    path = Path(__file__).parent.parent / "config" / "names.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))["names"]


def display_name(name: str) -> str:
    """An EDGAR conformed name, made fit to print."""
    # The state or "NEW" EDGAR appends: /DE/, /DE, / MA, \\DE\\, or a
    # slash with nothing after it.
    cleaned = re.sub(r"\s*[/\\]\s*\w*\s*[/\\]?\s*$", "", name).strip()
    listed = _listed_names().get(cleaned.upper())
    if listed:
        return listed
    shouting = cleaned.isupper()
    words = []
    for position, word in enumerate(cleaned.split()):
        bare = word.strip(".,")
        if not shouting:
            # A name in mixed case is the filer's own, apart from the
            # words it left in capitals: NEWMONT Corp, Duke Energy CORP.
            if bare.isalpha() and bare.isupper() and (
                len(bare) >= 5 or word in _COMPANY_WORDS
            ):
                word = word.title()
        elif position and bare in _SMALL_WORDS:
            word = word.lower()
        elif not (
            bare in _KEPT or _is_initials(word)
            or (len(word) <= 3 and any(c.isdigit() for c in word))
        ):
            word = word.title()
        words.append(word)
    return " ".join(words)


# ------------------------------------------------------------------ shell

def brand() -> str:
    return '<span class="as-brand">Asset Screener</span>'


def as_of(day: str) -> str:
    return f'<div class="as-asof">Filings to {_t(day)}</div>' if day else ""


def loading() -> str:
    return _one_line(
        '<div class="as-loading" role="status"><b>Asset Screener</b>'
        "<span>Reading the filings. This takes up to a minute the "
        "first time.</span><i></i></div>"
    )


def gate() -> str:
    return _one_line(
        '<div class="as-gate"><h1>Asset Screener</h1>'
        "<p>Enter the passphrase you were sent.</p></div>"
    )


_LEVELS = {"success": "ok", "warning": "warn", "error": "bad"}


def status(level: str, tag: str, message: str) -> str:
    """One line that says what happened: a short tag, then the sentence."""
    kind = _LEVELS.get(level, "")
    return _one_line(
        f'<div class="as-status {kind}" role="status"><b>{_t(tag)}</b>'
        f"<span>{_t(message)}</span></div>"
    )


def card(name: str, said: str, small: str = "") -> str:
    """A screen you can open: its name, one line, how much is in it."""
    return _one_line(
        f'<div class="as-card"><b>{_t(name)}</b><span>{_t(said)}</span>'
        + (f"<small>{_t(small)}</small>" if small else "") + "</div>"
    )


def peek(title: str, note: str) -> str:
    """The heading of what lies under the ranking, short enough to show
    in the strip the ranking leaves at the foot of the window."""
    return _one_line(
        f'<div class="as-peek"><h2>{_t(title)}</h2><span>{_t(note)}</span></div>'
    )


def families(rows: list[tuple[str, float | None]]) -> str:
    """One bar per family: the company's average standing, 0 to 100."""
    cells = []
    for name, at in rows:
        if at is None:
            cells.append(
                f'<div><span>{_t(name)}</span><b class="none">{fmt.MISSING}</b>'
                "<i></i></div>"
            )
            continue
        kind = charts.tone(at)
        cells.append(
            f'<div><span>{_t(name)}</span><b class="{kind}">{at:.0f}</b>'
            f'<i><u class="{kind}" style="width:{min(max(at, 0.0), 100.0):.0f}%"></u></i></div>'
        )
    return _one_line(f'<div class="as-families">{"".join(cells)}</div>')


# A table wider than the page scrolls inside this, and a region that
# scrolls has to take the keyboard or it cannot be read without a mouse.
_WRAP = (
    '<div class="as-wrap" tabindex="0" role="region" '
    'aria-label="Table. Scrolls sideways when it is wider than the page.">'
)


def standouts(strong: list[tuple[str, float]], weak: list[tuple[str, float]]) -> str:
    """Where a company is furthest from the middle, both ways."""
    def column(title: str, kind: str, items: list[tuple[str, float]]) -> str:
        rows = "".join(
            f'<li><span>{_t(label)}</span><b class="{kind}">{at:.0f}</b></li>'
            for label, at in items
        ) or '<li class="quiet">Nothing in this third</li>'
        return (
            f'<div><h3 class="{kind}">{_t(title)}</h3><ul>{rows}</ul></div>'
        )

    return _one_line(
        '<div class="as-standouts">'
        + column("Strongest", "good", strong)
        + column("Weakest", "bad", weak)
        + "</div>"
    )


def head(title: str, note: str = "", level: int = 2, eyebrow: str = "",
         side: tuple[str, str] | None = None) -> str:
    """A heading and, optionally, one line under it. `level=1` is the
    page's own title. `eyebrow` is the line of facts above a name (a
    ticker and its sector); `side` is one figure set against the title."""
    tag = "h1" if level == 1 else "h2"
    above = f'<div class="as-eyebrow">{_t(eyebrow)}</div>' if eyebrow else ""
    sub = f"<p>{_t(note)}</p>" if note else ""
    aside = (
        f'<div class="side"><b>{_t(side[0])}</b><span>{_t(side[1])}</span></div>'
        if side else ""
    )
    name = "as-head" if level == 1 else "as-head as-section"
    return _one_line(
        f'<div class="{name}"><div>{above}<{tag}>{_t(title)}</{tag}>{sub}</div>{aside}</div>'
    )


def family(title: str) -> str:
    return f'<h3 class="as-fam">{_t(title)}</h3>'


def note(text: str) -> str:
    """A line of plain explanation. `text` is trusted markup written in
    this codebase; anything from data goes through `_t` before it."""
    return f'<p class="as-note">{text}</p>'


def figure(svg: str, caption: str, wide: bool = False, title: str = "") -> str:
    """A chart and its caption. `wide` lets it run the width of a table
    above it instead of the narrow measure a chart beside text keeps."""
    if not svg:
        return ""
    name = "as-figure wide" if wide else "as-figure"
    named = f'<div class="as-figtitle">{_t(title)}</div>' if title else ""
    return _one_line(
        f'<figure class="{name}">{named}{svg}'
        f"<figcaption>{_t(caption)}</figcaption></figure>"
    )


def stats(items: list[tuple[str, str, str]]) -> str:
    """A strip of (label, value, footnote)."""
    cells = "".join(
        f'<div class="as-stat"><div class="k">{_t(k)}</div>'
        f'<div class="v">{_t(v)}</div>'
        + (f'<div class="n">{_t(n)}</div>' if n else "")
        + "</div>"
        for k, v, n in items
    )
    return _one_line(f'<div class="as-stats">{cells}</div>')


def closing(left: str, right: str) -> str:
    return _one_line(
        f'<footer class="as-close"><span>{_t(left)}</span><span>{_t(right)}</span></footer>'
    )


def empty(text: str, title: str = "") -> str:
    lead = f"<b>{_t(title)}</b>" if title else ""
    return f'<div class="as-empty">{lead}{_t(text)}</div>'


# ---------------------------------------------------------------- ranking

def _meter(part: float | None, method: str) -> str:
    if part is None:
        return ""
    if method == "zscore":
        width = (min(max(part, -3.0), 3.0) + 3.0) / 6.0 * 100.0
    else:
        width = min(max(part, 0.0), 100.0)
    # The same two colours as a company's own page, for the same thing:
    # top third of the group, bottom third.
    kind = charts.tone(part) if method != "zscore" else ""
    name = f"as-meter {kind}" if kind else "as-meter"
    return f'<span class="{name}"><i style="width:{width:.0f}%"></i></span>'


def rank_table(panel, result, start: int = 0, count: int = 50) -> str:
    """The ranking: one row per company, one column per chosen criterion.

    Each criterion cell carries the filed value and, under it, a rule
    showing where that value puts the company - so a reader sees both
    what the number is and what the screen made of it.
    """
    recipe = result.recipe
    picks = [p for p in recipe.picks if p.weight > 0]
    total = sum(p.weight for p in picks) or 1.0
    heads = "".join(
        f'<th scope="col" class="num">{_t(panel.criteria[p.criterion].label)}'
        f"<small>{p.weight / total:.0%} weight</small></th>"
        for p in picks
    )
    body = []
    for row in result.rows[start:start + count]:
        company = panel.company(row.ticker)
        cells = []
        for pick in picks:
            cid = pick.criterion
            criterion = panel.criteria[cid]
            if row.ticker in panel.not_applicable.get(cid, set()):
                cells.append(f'<td class="num quiet">{fmt.NOT_APPLICABLE}</td>')
                continue
            cells.append(
                '<td class="num"><span class="as-cell">'
                f"{_t(fmt.value(row.values.get(cid), criterion.unit))}"
                f"{_meter(row.parts.get(cid), recipe.method)}</span></td>"
            )
        moved = row.equal_weight_rank - row.rank
        drift = f"{moved:+d}" if moved else "0"
        body.append(
            f'<tr><td class="rk">{row.rank}</td>'
            f'<td class="tk">{_t(row.ticker)}</td>'
            f'<td class="who">{_t(display_name(company.name))}'
            f"<small>{_t(company.sector)}</small></td>"
            f'<td class="num lead">{_t(fmt.score(row.score, recipe.method))}</td>'
            f'<td class="num quiet">{_t(fmt.share(row.coverage))}</td>'
            f'<td class="num quiet">{_t(drift)}</td>'
            f'{"".join(cells)}</tr>'
        )
    scale = (
        "Score is the weighted mean standing, 0 to 100."
        if recipe.method == "percentile"
        else "Score is the weighted mean z-score."
    )
    group = "its sector" if recipe.within_sector else "the universe"
    return _one_line(
        _WRAP + '<table class="as-table">'
        f"<caption>{scale} Each standing is against {group}. Covered is "
        "the share of the screen, by weight, the company has data for. "
        "vs equal is how many places the weights moved it from an "
        "equal-weighted ranking.</caption>"
        '<thead><tr><th scope="col">#</th><th scope="col">Ticker</th>'
        '<th scope="col">Company</th><th scope="col" class="num">Score</th>'
        '<th scope="col" class="num">Covered</th>'
        f'<th scope="col" class="num">vs equal</th>{heads}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


def excluded_table(panel, result, limit: int = 200) -> str:
    rows = []
    for ticker, reason in sorted(result.excluded.items())[:limit]:
        company = panel.company(ticker)
        rows.append(
            f'<tr><td class="tk">{_t(ticker)}</td>'
            f'<td class="who">{_t(display_name(company.name))}'
            f"<small>{_t(company.sector)}</small></td>"
            f'<td class="said">{_t(reason)}</td></tr>'
        )
    return _one_line(
        _WRAP + '<table class="as-table"><thead><tr>'
        '<th scope="col">Ticker</th><th scope="col">Company</th>'
        '<th scope="col">Why it is not ranked</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def redundancy(panel, result, threshold: float = 0.7) -> str:
    """Pairs of chosen criteria that mostly say the same thing.

    A recipe weighting P/E, EV/EBIT and earnings yield at 20% each has
    put 60% on one idea. The weights are the reader's to set; what the
    screen owes them is the arithmetic of what they set.
    """
    pairs = [
        (a, b, rho) for a, b, rho in result.correlations if abs(rho) >= threshold
    ]
    if not pairs:
        return ""
    pairs.sort(key=lambda p: -abs(p[2]))
    rows = "".join(
        f'<tr><td>{_t(panel.criteria[a].label)}</td>'
        f"<td>{_t(panel.criteria[b].label)}</td>"
        f'<td class="num">{rho:+.2f}</td>'
        f'<td class="said">{"Rank companies almost identically" if rho > 0 else "Pull in opposite directions"}</td></tr>'
        for a, b, rho in pairs[:8]
    )
    return _one_line(
        _WRAP + '<table class="as-table"><thead><tr>'
        '<th scope="col">Criterion</th><th scope="col">Criterion</th>'
        '<th scope="col" class="num">Rank correlation</th>'
        '<th scope="col">Reading</th></tr></thead>'
        f"<tbody>{rows}</tbody></table></div>"
    )


# ------------------------------------------------------------------ stock

def _standing(position: float | None, toned: bool) -> str:
    """The mark and the number it stands for, so the standing can be
    read as a figure and not only as a position or a colour."""
    mark = charts.strip(position, toned)
    if position is None:
        return mark
    kind = charts.tone(position) if toned else ""
    return f'{mark}<span class="as-at {kind}">{position:.0f}</span>'


def profile_table(rows: list[dict]) -> str:
    """One family of criteria for one company.

    Each row: label, value, standing in the universe, standing in its
    sector. A neutral criterion has no better direction, so its strip
    shows plain position and says so. A standing in the top third is
    green and one in the bottom third red; a neutral criterion has no
    good end, so it is never coloured.
    """
    body = []
    for r in rows:
        toned = not r["neutral"]
        group = (
            f'<small class="quiet"> {_t(r["family"])}</small>'
            if r.get("family") else ""
        )
        if r["not_applicable"]:
            body.append(
                f'<tr><td>{_t(r["label"])}{group}</td>'
                f'<td class="num quiet">{fmt.NOT_APPLICABLE}</td>'
                '<td class="quiet" colspan="2">Does not describe this kind '
                "of company</td></tr>"
            )
            continue
        tag = ' <span class="quiet">(position only)</span>' if r["neutral"] else ""
        if r.get("yearly"):
            tag += ' <span class="quiet">(last fiscal year)</span>'
        body.append(
            f'<tr><td>{_t(r["label"])}{tag}{group}</td>'
            f'<td class="num">{_t(r["value"])}</td>'
            f'<td>{_standing(r["universe"], toned)}</td>'
            f'<td>{_standing(r["sector"], toned)}</td></tr>'
        )
    return _one_line(
        _WRAP + '<table class="as-table as-profile"><thead><tr>'
        '<th scope="col">Criterion</th><th scope="col" class="num">Value</th>'
        '<th scope="col">Among all companies</th>'
        '<th scope="col">In its sector</th></tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


def history_table(labels: list[str], rows: list[tuple[str, list[str]]]) -> str:
    heads = "".join(f'<th scope="col" class="num">{_t(l)}</th>' for l in labels)
    body = "".join(
        f"<tr><td>{_t(name)}</td>"
        + "".join(f'<td class="num">{_t(v)}</td>' for v in values)
        + "</tr>"
        for name, values in rows
    )
    return _one_line(
        _WRAP + '<table class="as-table"><thead><tr>'
        f'<th scope="col">Fiscal year</th>{heads}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


# -------------------------------------------------------------- portfolio

def holdings_table(panel, reading) -> str:
    rows = reading.result.by_ticker()
    recipe = reading.result.recipe
    weak = set(reading.weakest)
    body = []
    ordered = sorted(
        reading.holdings.weights.items(), key=lambda kv: -kv[1]
    )
    for ticker, weight in ordered:
        company = panel.company(ticker)
        row = rows.get(ticker)
        if row is None:
            reason = reading.result.excluded.get(ticker, "Not ranked")
            body.append(
                f'<tr><td class="tk">{_t(ticker)}</td>'
                f'<td class="who">{_t(display_name(company.name))}'
                f"<small>{_t(company.sector)}</small></td>"
                f'<td class="num">{weight:.1%}</td>'
                f'<td class="num quiet">{fmt.MISSING}</td>'
                f'<td class="said" colspan="2">{_t(reason)}</td></tr>'
            )
            continue
        flag = "Weakest fifth of the holdings" if ticker in weak else ""
        body.append(
            f'<tr><td class="tk">{_t(ticker)}</td>'
            f'<td class="who">{_t(display_name(company.name))}'
            f"<small>{_t(company.sector)}</small></td>"
            f'<td class="num">{weight:.1%}</td>'
            f'<td class="num lead">{_t(fmt.score(row.score, recipe.method))}</td>'
            f'<td class="num quiet">{_t(fmt.share(row.coverage))}</td>'
            f'<td class="said">{_t(flag)}</td></tr>'
        )
    return _one_line(
        _WRAP + '<table class="as-table"><thead><tr>'
        '<th scope="col">Ticker</th><th scope="col">Company</th>'
        '<th scope="col" class="num">Weight</th>'
        '<th scope="col" class="num">Score</th>'
        '<th scope="col" class="num">Covered</th>'
        '<th scope="col">Note</th></tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


# ---------------------------------------------------------------- library

_DIRECTION = {
    "higher": "Higher is better", "lower": "Lower is better",
    "neutral": "No direction",
}


def library_table(rows: list[dict]) -> str:
    """The aisle: what each criterion is, how it is computed, where its
    inputs come from, and how much of the universe it covers."""
    body = "".join(
        f'<tr><td class="who"><b>{_t(r["label"])}</b>'
        f'<small>{_t(_DIRECTION.get(r["better"], ""))}</small></td>'
        f'<td class="said">{_t(r["description"])}</td>'
        f'<td class="formula">{_t(r["formula"])}</td>'
        f'<td class="quiet">{_t(r["source"])}</td>'
        f'<td class="num">{_t(r["coverage"])}</td></tr>'
        for r in rows
    )
    return _one_line(
        _WRAP + '<table class="as-table"><thead><tr>'
        '<th scope="col">Criterion</th><th scope="col">What it measures</th>'
        '<th scope="col">Formula</th><th scope="col">Source</th>'
        '<th scope="col" class="num">Coverage</th></tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def reference(entries: list[tuple[str, str]]) -> str:
    """A two-column reference list: a term and what it means."""
    body = "".join(
        f"<dt>{_t(term)}</dt><dd>{_t(meaning)}</dd>" for term, meaning in entries
    )
    return _one_line(f'<dl class="as-ref">{body}</dl>')


def preview_table(panel, criterion, rows: list[tuple[str, float]]) -> str:
    body = "".join(
        f'<tr><td class="tk">{_t(t)}</td>'
        f'<td class="who">{_t(display_name(panel.company(t).name))}</td>'
        f'<td class="num">{_t(fmt.value(v, criterion.unit))}</td></tr>'
        for t, v in rows
    )
    return _one_line(
        _WRAP + '<table class="as-table"><thead><tr>'
        '<th scope="col">Ticker</th><th scope="col">Company</th>'
        f'<th scope="col" class="num">{_t(criterion.label)}</th></tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def data_table(
    rows: list[tuple[str, str, str]],
    headers: tuple[str, str, str] = ("Data", "State", "What it feeds"),
) -> str:
    body = "".join(
        f"<tr><td><b>{_t(a)}</b></td><td>{_t(b)}</td>"
        f'<td class="said">{_t(c)}</td></tr>'
        for a, b, c in rows
    )
    return _one_line(
        _WRAP + '<table class="as-table"><thead><tr>'
        + "".join(f'<th scope="col">{_t(h)}</th>' for h in headers)
        + "</tr></thead>"
        f"<tbody>{body}</tbody></table></div>"
    )
