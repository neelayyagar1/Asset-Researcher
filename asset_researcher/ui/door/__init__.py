"""The front door: one site, two products, and a choice between them.

After the passphrase a visitor sees the screen split in two. The left
half is Asset Researcher, the right half Asset Screener; each is one
link, the whole of its half, with the product's name in the middle and a
blurred view of the product behind it. Each half is dressed as its own
product is - the Researcher in its serif on marble, the Screener in its
grotesque on white - so the choice is between two things that look like
themselves.

The pictures are small and already blurred in the file, not only on the
page: what is committed to a public repository cannot be read back into
a research note.
"""

from __future__ import annotations

import base64
from functools import lru_cache
from html import escape
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
PRODUCTS = ("researcher", "screener")

_COPY = {
    "researcher": (
        "Asset Researcher",
        "Reads one company\u2019s filings end to end and writes the research note.",
        "Open the Researcher",
    ),
    "screener": (
        "Asset Screener",
        "Ranks 500 companies on the criteria you choose, and tests the ranking.",
        "Open the Screener",
    ),
}

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600&family=Inter:wght@400;500&display=swap');
.door { position: fixed; inset: 0; z-index: 999990; display: flex; background: #000; }
.door a { position: relative; flex: 1 1 0; min-width: 0; display: grid; place-items: center;
  overflow: hidden; text-decoration: none; isolation: isolate;
  transition: flex-grow 500ms cubic-bezier(.22, 1, .36, 1); }
.door a::before { content: ""; position: absolute; inset: -24px; z-index: -2;
  background-color: var(--ground); background-image: var(--shot); background-size: cover; background-position: top center;
  filter: blur(6px) saturate(.9); transform: scale(1.04);
  transition: transform 900ms cubic-bezier(.22, 1, .36, 1), filter 500ms ease; }
.door a::after { content: ""; position: absolute; inset: 0; z-index: -1;
  background: var(--veil); transition: opacity 400ms ease; }
.door a:hover, .door a:focus-visible { flex-grow: 1.22; }
.door a:hover::before, .door a:focus-visible::before { transform: scale(1.1); filter: blur(3px) saturate(1); }
.door a:hover::after, .door a:focus-visible::after { opacity: .7; }
.door a:focus-visible { outline: 3px solid #2563eb; outline-offset: -6px; }
.door .in { display: grid; justify-items: center; gap: 14px; text-align: center;
  width: min(calc(100% - 48px), 440px); }
.door h2 { margin: 0; padding: 0; line-height: 1.05; letter-spacing: -.02em; white-space: nowrap; }
.door p { margin: 0; font-size: 16px; line-height: 1.45; text-wrap: balance; }
.door .go { display: inline-flex; align-items: center; gap: 8px; margin-top: 10px; font-size: 13px; white-space: nowrap;
  letter-spacing: .12em; text-transform: uppercase; padding-bottom: 4px;
  border-bottom: 1px solid currentColor; }
.door .go::after { content: "\\2192"; transition: transform 300ms cubic-bezier(.22, 1, .36, 1); }
.door a:hover .go::after, .door a:focus-visible .go::after { transform: translateX(6px); }
.door .researcher { --ground: #f4f6f9; --veil: rgba(244, 246, 249, .8); color: #15161a; border-right: 1px solid #15161a; }
.door .researcher h2 { font: 300 clamp(34px, 4.4vw, 60px)/1.05 'Newsreader', 'Faustina', Georgia, serif; color: #15161a; }
.door .researcher p { font-family: 'Public Sans', system-ui, sans-serif; color: #4a4d57; }
.door .researcher .go { font-family: 'Public Sans', system-ui, sans-serif; color: #15161a; }
.door .screener { --ground: #fff; --veil: rgba(255, 255, 255, .8); color: #000; }
.door .screener h2 { font: 600 clamp(32px, 4.1vw, 56px)/1.05 'Space Grotesk', system-ui, sans-serif; color: #000; }
.door .screener p { font-family: 'Inter', system-ui, sans-serif; color: #666; }
.door .screener .go { font-family: 'Inter', system-ui, sans-serif; color: #000; }
@media (max-width: 760px) {
  .door { flex-direction: column; }
  .door .researcher { border-right: 0; border-bottom: 1px solid #15161a; }
}
@media (prefers-reduced-motion: reduce) {
  .door a, .door a::before, .door a::after, .door .go::after { transition: none; }
}
"""


@lru_cache(maxsize=None)
def _shot(product: str) -> str:
    """The picture behind a half, as a data address, or "" without one."""
    path = FOLDER / f"{product}.jpg"
    if not path.exists():
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def address(product: str, token: str = "") -> str:
    """Where a half leads. The token reopens the gate after the reload a
    link is, so choosing a product does not ask for the passphrase twice."""
    return f"?app={product}" + (f"&k={escape(token, quote=True)}" if token else "")


def markup(token: str = "") -> str:
    halves = []
    for product in PRODUCTS:
        name, line, go = _COPY[product]
        shot = _shot(product)
        style = f' style="--shot:url({shot})"' if shot else ""
        halves.append(
            f'<a class="{product}" href="{address(product, token)}" target="_self"{style}>'
            f'<span class="in"><h2>{escape(name)}</h2><p>{escape(line)}</p>'
            f'<span class="go">{escape(go)}</span></span></a>'
        )
    joined = "".join(halves)
    return (
        f"<style>{CSS}</style>"
        f'<nav class="door" aria-label="Choose a product">{joined}</nav>'
    )
