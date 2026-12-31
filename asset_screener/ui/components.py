"""The screen's markup. Every function is pure and escapes what it prints.

Company names come from the SEC and criterion labels can come from a
reader's upload, so nothing reaches the page unescaped - including the
things that look like they could not possibly contain markup.
"""

from __future__ import annotations

import math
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

def brand(home: str = "") -> str:
    """The product's name. Inside the two-product site it is also the
    way back to the front door, where the other product is."""
    if home:
        return (
            f'<a class="as-brand" href="{_t(home)}" target="_self" '
            'title="Back to the front door: Researcher and Screener">Asset Screener</a>'
        )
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
        '<div class="as-gate"><h1>Please sign in</h1></div>'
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


def sample(text: str) -> str:
    """A few lines of a file, shown as they would be typed. Built from
    line breaks and hard spaces: the host flattens a <pre>."""
    lines = []
    for line in text.splitlines():
        bare = line.lstrip(" ")
        lines.append("&nbsp;" * (len(line) - len(bare)) + _t(bare))
    return f'<div class="as-pre">{"<br>".join(lines)}</div>'


def families(rows: list[tuple[str, float | None]]) -> str:
    """One bar per family: the share of companies it beats, averaged
    over the family's criteria."""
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
            f'<div><span>{_t(name)}</span><b class="{kind}">{at:.0f}%</b>'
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
            f'<li><span>{_t(label)}</span><b class="{kind}">beats {at:.0f}%</b></li>'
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


def rule() -> str:
    """The line above a section, on its own, the full width of the page."""
    return '<div class="as-rule"></div>'


def head(title: str, note: str = "", level: int = 2, eyebrow: str = "",
         side: tuple[str, str] | None = None, rule: bool = True) -> str:
    """A heading and, optionally, one line under it. `level=1` is the
    page's own title. `eyebrow` is the line of facts above a name (a
    ticker and its sector); `side` is one figure set against the title.
    `rule=False` leaves off the line above a section, for a heading that
    shares its row with a control: the caller draws `rule()` across both."""
    tag = "h1" if level == 1 else "h2"
    above = f'<div class="as-eyebrow">{_t(eyebrow)}</div>' if eyebrow else ""
    sub = f"<p>{_t(note)}</p>" if note else ""
    aside = (
        f'<div class="side"><b>{_t(side[0])}</b><span>{_t(side[1])}</span></div>'
        if side else ""
    )
    name = "as-head" if level == 1 else "as-head as-section"
    if not rule:
        name += " as-norule"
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
        # A div, not a <footer>: the host's own footer is hidden by tag,
        # and for a long time that rule hid this one with it.
        f'<div class="as-close" role="contentinfo"><span>{_t(left)}</span>'
        f"<span>{_t(right)}</span></div>"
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
    return f'{mark}<span class="as-at {kind}">{position:.0f}%</span>'


def _versus(position: float | None) -> str:
    """Where a company sits against the middle of its own sector: a bar
    out from the centre, to the right when it is ahead of the typical
    company there and to the left when it is behind.

    Drawn differently from the standing beside it on purpose, and never
    coloured. Two columns of green and red marks were two copies of one
    reading; this one answers a different question, at a glance: is the
    company better or worse than the sector it is in."""
    if position is None or not math.isfinite(position):
        return '<span class="as-vs empty" aria-hidden="true"></span>'
    at = min(max(position, 0.0), 100.0)
    side = "ahead of" if at > 50 else "behind" if at < 50 else "level with"
    left, width = (50.0, at - 50.0) if at >= 50 else (at, 50.0 - at)
    return (
        f'<span class="as-vs" role="img" aria-label="Beats {at:.0f}% of its '
        f'sector, {side} the middle"><i style="left:{left:.1f}%;width:{width:.1f}%">'
        f'</i></span><span class="as-at">{at:.0f}%</span>'
    )


# Which way is better, said beside the name: a 2.9% earnings yield that
# beats only 27% of companies reads as a mistake until the reader knows
# that a higher yield is the better one.
_WAY = {
    "higher": ' <span class="as-way" title="Higher is better">\u2191<span class="as-hide"> higher is better</span></span>',
    "lower": ' <span class="as-way" title="Lower is better">\u2193<span class="as-hide"> lower is better</span></span>',
}


def profile_table(rows: list[dict]) -> str:
    """One family of criteria for one company.

    Each row: label, value, standing among all companies, and how far it
    sits from the middle of its own sector. A neutral criterion has no
    better direction, so its strip shows plain position and says so. A
    standing in the top third is green and one in the bottom third red;
    the sector bar is never coloured, and neither is a neutral criterion.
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
        if r.get("why"):
            # Blank, and said why: a dash alone cannot tell "its
            # earnings fell" from "the data does not reach".
            body.append(
                f'<tr><td>{_t(r["label"])}{group}</td>'
                f'<td class="num quiet">{fmt.MISSING}</td>'
                f'<td class="quiet" colspan="2">{_t(r["why"])}</td></tr>'
            )
            continue
        tag = _WAY.get(r.get("better", ""), "")
        if r["neutral"]:
            tag += ' <span class="quiet">(position only)</span>'
        if r.get("yearly"):
            tag += ' <span class="quiet">(last fiscal year)</span>'
        body.append(
            f'<tr><td>{_t(r["label"])}{tag}{group}</td>'
            f'<td class="num">{_t(r["value"])}</td>'
            f'<td>{_standing(r["universe"], toned)}</td>'
            f'<td>{_versus(r["sector"])}</td></tr>'
        )
    return _one_line(
        _WRAP + '<table class="as-table as-profile"><thead><tr>'
        '<th scope="col">Criterion</th><th scope="col" class="num">Value</th>'
        '<th scope="col">Share of all companies it beats</th>'
        '<th scope="col">Share of its sector it beats</th></tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


def compare_table(columns: list[tuple[str, str]], rows: list[dict]) -> str:
    """Several companies side by side, one row per criterion.

    Each cell is the filed value, washed green or red by where that
    company stands among all companies - the same wash as the ranking -
    so the strongest and weakest on a line show without reading a digit.
    The first column is the company whose page this is.
    """
    heads = "".join(
        f'<th scope="col" class="num{" own" if i == 0 else ""}"><b>{_t(ticker)}</b>'
        f"<small>{_t(name)}</small></th>"
        for i, (ticker, name) in enumerate(columns)
    )
    body = []
    for r in rows:
        cells = []
        for cell in r["cells"]:
            if cell["not_applicable"]:
                cells.append(f'<td class="num quiet">{fmt.NOT_APPLICABLE}</td>')
                continue
            at = cell["standing"]
            wash = ""
            if at is not None and not r["neutral"]:
                tone = "good" if at >= 50 else "bad"
                wash = f' style="--tone:var(--{tone});--a:{abs(at - 50) / 50 * 0.3:.3f}"'
                said = f' title="Stands {at:.0f} of 100 among all companies"'
            else:
                said = ""
            cells.append(f'<td class="num c"{wash}{said}><span>{_t(cell["value"])}</span></td>')
        tag = ' <span class="quiet">(no better direction)</span>' if r["neutral"] else ""
        body.append(f'<tr><td>{_t(r["label"])}{tag}</td>{"".join(cells)}</tr>')
    return _one_line(
        _WRAP + '<table class="as-table as-compare"><thead><tr>'
        f'<th scope="col">Criterion</th>{heads}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


def history_table(labels: list[str], rows: list[tuple[str, list[str]]],
                  corner: str = "Fiscal year") -> str:
    heads = "".join(f'<th scope="col" class="num">{_t(l)}</th>' for l in labels)
    body = "".join(
        f"<tr><td>{_t(name)}</td>"
        + "".join(f'<td class="num">{_t(v)}</td>' for v in values)
        + "</tr>"
        for name, values in rows
    )
    return _one_line(
        _WRAP + '<table class="as-table"><thead><tr>'
        f'<th scope="col">{_t(corner)}</th>{heads}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


# -------------------------------------------------------------- portfolio

def holdings_table(panel, reading, places: dict[str, int] | None = None,
                   ranked: int = 0, flags: dict[str, str] | None = None) -> str:
    """The holdings: longs largest first, then shorts. Each row opens
    its company.

    `places` is each holding's rank among every company the screen
    ranks, and `ranked` how many that is: a score says how good, a
    place says against whom. `flags` is what reads against a holding,
    in a few words, by ticker.
    """
    rows = reading.result.by_ticker()
    recipe = reading.result.recipe
    weak = set(reading.weakest)
    places, flags = places or {}, flags or {}
    body = []
    ordered = sorted(
        reading.holdings.weights.items(), key=lambda kv: (kv[1] < 0, -abs(kv[1]))
    )
    top = max((abs(w) for _, w in ordered), default=0.0) or 1.0
    for ticker, weight in ordered:
        company = panel.company(ticker)
        row = rows.get(ticker)
        short = weight < 0
        opens = (
            f'<tr data-open="{_t(ticker)}" tabindex="0" role="link" '
            f'aria-label="Open {_t(display_name(company.name))}">'
        )
        size = f"\u2212{abs(weight):.1%}" if short else f"{weight:.1%}"
        who = (
            f'<td class="tk">{_t(ticker)}</td>'
            f'<td class="who">{_t(display_name(company.name))}'
            f"<small>{_t(company.sector)}{' \u00b7 short' if short else ''}</small></td>"
            f'<td class="num"><span class="as-cell">{size}'
            f'<span class="as-meter{" short" if short else ""}">'
            f'<i style="width:{abs(weight) / top * 100:.0f}%"></i></span>'
            "</span></td>"
        )
        said = flags.get(ticker, "")
        if row is None:
            reason = reading.result.excluded.get(ticker, "Not ranked")
            body.append(
                f'{opens}{who}<td class="num quiet">{fmt.MISSING}</td>'
                f'<td class="said" colspan="2">{_t(reason)}</td>'
                '<td class="go" aria-hidden="true">\u203a</td></tr>'
            )
            continue
        place = places.get(ticker)
        placed = f"{place:,} of {ranked:,}" if place and ranked else fmt.MISSING
        if ticker in weak:
            said = "Weakest fifth of the longs" + (f". {said}" if said else "")
        body.append(
            f'{opens}{who}'
            '<td class="num lead"><span class="as-cell">'
            f"{_t(fmt.score(row.score, recipe.method))}"
            f"{_meter(row.score, recipe.method)}</span></td>"
            f'<td class="num">{_t(placed)}</td>'
            f'<td class="said">{_t(said)}</td>'
            '<td class="go" aria-hidden="true">\u203a</td></tr>'
        )
    return _one_line(
        _WRAP + '<table class="as-table as-holdings"><thead><tr>'
        '<th scope="col">Ticker</th><th scope="col">Company</th>'
        '<th scope="col" class="num">Weight</th>'
        '<th scope="col" class="num">Score</th>'
        '<th scope="col" class="num">Place among all</th>'
        '<th scope="col">Note</th><th scope="col"><span class="as-hide">Open</span></th>'
        f'</tr></thead><tbody>{"".join(body)}</tbody></table></div>'
    )


def versus_rows(rows: list[tuple[str, float]]) -> str:
    """A standing per line, drawn out from the middle of the market and
    coloured by which side it lands: the portfolio is better or worse
    than the typical company on that criterion, and that is what green
    and red mean everywhere else on the page."""
    body = []
    for label, at in rows:
        at = min(max(at, 0.0), 100.0)
        kind = "good" if at > 50 else "bad" if at < 50 else ""
        left, width = (50.0, at - 50.0) if at >= 50 else (at, 50.0 - at)
        body.append(
            f'<div class="as-line"><span class="nm">{_t(label)}</span>'
            f'<span class="as-vs wide {kind}" role="img" aria-label="{at:.0f} out of 100">'
            f'<i style="left:{left:.1f}%;width:{width:.1f}%"></i></span>'
            f'<b class="{kind}">{at:.0f}</b></div>'
        )
    return _one_line(f'<div class="as-lines">{"".join(body)}</div>')


def share_rows(rows: list[tuple[str, float, float]], ours: str, theirs: str) -> str:
    """Two shares per line - the portfolio's and the market's - on one
    track, so where the money is and is not shows as a gap."""
    top = max([max(a, b) for _, a, b in rows] + [0.1])
    body = []
    for label, mine, market in rows:
        body.append(
            f'<div class="as-line"><span class="nm">{_t(label)}</span>'
            '<span class="as-pair" role="img" '
            f'aria-label="{mine:.0%} of {_t(ours)}, {market:.0%} of {_t(theirs)}">'
            f'<i style="width:{mine / top * 100:.1f}%"></i>'
            f'<u style="left:{market / top * 100:.1f}%"></u></span>'
            f"<b>{mine:.0%}</b><small>{market:.0%}</small></div>"
        )
    key = (
        f'<div class="as-key"><span><i class="bar"></i>{_t(ours)}</span>'
        f'<span><i class="tick"></i>{_t(theirs)}</span></div>'
    )
    return _one_line(f'{key}<div class="as-lines pair">{"".join(body)}</div>')


def block(title: str, finding: str, body: str, note: str = "") -> str:
    """A question in small capitals, its answer as a heading, the
    evidence under it. The shape every part of the Analysis view has."""
    foot = f'<p class="as-cap">{_t(note)}</p>' if note else ""
    return _one_line(
        f'<section class="as-block"><span class="as-q">{_t(title)}</span>'
        f"<h3>{_t(finding)}</h3>{body}{foot}</section>"
    )


def rail(title: str, side: str = "") -> str:
    """The heading of a group in a page's left rail."""
    aside = f'<span class="as-q">{_t(side)}</span>' if side else ""
    return _one_line(f'<div class="as-railhead"><h2>{_t(title)}</h2>{aside}</div>')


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
        f'<small>{_t(_DIRECTION.get(r["better"], ""))}</small>'
        + (f'<small class="id">{_t(r["id"])}</small>' if r.get("id") else "") + "</td>"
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


def links(entries: list[tuple[str, str, str]]) -> str:
    """(what, when, address): a short list of documents, each a link out."""
    body = "".join(
        f'<li><a href="{_t(url)}" target="_blank" rel="noopener">{_t(what)}</a>'
        f"<span>{_t(when)}</span></li>"
        for what, when, url in entries
    )
    return _one_line(f'<ul class="as-links">{body}</ul>')
