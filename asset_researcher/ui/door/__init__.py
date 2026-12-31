"""The front door: one site, two products, and a choice between them.

After the passphrase a visitor sees the screen split in two. The left
half is Asset Researcher, the right half Asset Screener; each is one
link, the whole of its half, with the product's name in the middle and a
blurred view of the product behind it. Both halves are set in the type
of the sign-in screen before them, so the first two screens of the site
read as one place; each product keeps its own type once it is open.

Pointing at a half widens it. Nothing is laid out again to do that: the
right half slides over the left on the compositor, which is why it does
not stutter the way an animated width did.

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
        "Scores and ranks companies on the criteria you choose, then tests the ranking.",
        "Open the Screener",
    ),
}

CSS = """
.door { position: fixed; inset: 0; z-index: 999990; background: #f4f6f9; overflow: hidden;
  --lean: 0vw; --t: 260ms cubic-bezier(.2, .7, .2, 1);
  font-family: 'Public Sans', system-ui, sans-serif; color: #15161a; }
.door:has(.researcher:hover), .door:has(.researcher:focus-visible) { --lean: 5vw; }
.door:has(.screener:hover), .door:has(.screener:focus-visible) { --lean: -5vw; }
.door a { position: absolute; top: 0; bottom: 0; width: 55vw; overflow: hidden;
  text-decoration: none; color: inherit; outline: 0; }
.door .researcher { left: 0; z-index: 1; }
.door .screener { right: 0; z-index: 2; border-left: 1px solid #15161a;
  transform: translate3d(calc(5vw + var(--lean)), 0, 0); transition: transform var(--t);
  will-change: transform; }
.door a::before { content: ""; position: absolute; inset: 0;
  background: #f4f6f9 var(--shot) top center / cover no-repeat; }
.door a::after { content: ""; position: absolute; inset: 0; background: #f4f6f9; opacity: .82;
  transition: opacity var(--t); }
.door a:hover::after, .door a:focus-visible::after { opacity: .68; }
.door .in { position: absolute; z-index: 1; top: 50%; left: 25vw; width: min(42vw, 440px);
  display: grid; justify-items: center; gap: 14px; text-align: center;
  transition: transform var(--t); will-change: transform; }
.door .researcher .in { transform: translate3d(calc(-50% + var(--lean) / 2), -50%, 0); }
.door .screener .in { transform: translate3d(calc(-50% - var(--lean) / 2), -50%, 0); }
.door h2 { margin: 0; padding: 0; white-space: nowrap; color: #15161a; letter-spacing: -.01em;
  font: 300 clamp(34px, 4.4vw, 60px)/1.05 'Newsreader', 'Faustina', Georgia, serif; }
.door p { margin: 0; font-size: 16px; line-height: 1.45; text-wrap: balance; color: #4a4d57; }
.door .go { display: inline-flex; align-items: center; gap: 8px; margin-top: 10px; font-size: 13px;
  white-space: nowrap; letter-spacing: .12em; text-transform: uppercase; padding-bottom: 4px;
  border-bottom: 1px solid currentColor; }
.door .go::after { content: "\\2192"; transition: transform var(--t); }
.door a:hover .go::after, .door a:focus-visible .go::after { transform: translateX(6px); }
.door a:focus-visible .go { outline: 3px solid #2563eb; outline-offset: 6px; }
@media (max-width: 760px) {
  .door a { left: 0; right: 0; width: auto; height: 50%; }
  .door .researcher { top: 0; bottom: auto; border-bottom: 1px solid #15161a; }
  .door .screener { top: auto; bottom: 0; border-left: 0; transform: none; }
  .door .in, .door .researcher .in, .door .screener .in { left: 50%; width: calc(100% - 48px);
    transform: translate(-50%, -50%); }
}
@media (prefers-reduced-motion: reduce) {
  .door .screener, .door .in, .door a::after, .door .go::after { transition: none; }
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
