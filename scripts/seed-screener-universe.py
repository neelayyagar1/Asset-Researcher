"""Write `asset_screener/config/universe.csv` from a public index list.

    python scripts/seed-screener-universe.py

The universe is a list of tickers in a file, and that is the whole of
its design: a reader who wants a different universe edits the file. This
script only produces a sensible starting one - the constituents of the
S&P 500 as listed on Wikipedia, which is a list of facts about which
companies are in an index and carries the CIK the SEC knows each by.

Only the ticker and the CIK are kept. The page's sector column is GICS,
which is licensed, and the screen classifies companies from their own
SEC industry code instead (see `asset_screener/config/sectors.yaml`).
"""

from __future__ import annotations

import csv
import sys
from datetime import date
from pathlib import Path

import requests
from lxml import html

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "asset_screener" / "config" / "universe.csv"
URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"


def main() -> int:
    response = requests.get(
        URL, headers={"User-Agent": "asset-screener universe seed"}, timeout=30
    )
    response.raise_for_status()
    tree = html.fromstring(response.content)
    tables = tree.xpath('//table[@id="constituents"]')
    if not tables:
        print("constituents table not found; the page layout changed")
        return 1
    header = [
        "".join(th.itertext()).strip() for th in tables[0].xpath(".//tr[1]/th")
    ]
    try:
        symbol_at = header.index("Symbol")
        cik_at = header.index("CIK")
    except ValueError:
        print(f"expected Symbol and CIK columns, found {header}")
        return 1

    rows = []
    for tr in tables[0].xpath(".//tr[position() > 1]"):
        cells = ["".join(td.itertext()).strip() for td in tr.xpath("./td")]
        if len(cells) <= max(symbol_at, cik_at):
            continue
        # The SEC writes a share class with a dash where the exchange and
        # the index provider write a dot. The SEC's spelling is the
        # internal one; adapters translate at the edge.
        ticker = cells[symbol_at].upper().replace(".", "-")
        cik = cells[cik_at].lstrip("0")
        if ticker and cik.isdigit():
            rows.append((ticker, int(cik)))
    rows.sort()
    if len(rows) < 400:
        print(f"only {len(rows)} constituents parsed; refusing to write")
        return 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        handle.write(
            f"# S&P 500 constituents as listed on Wikipedia, {date.today()}.\n"
            f"# Edit freely: the universe is whatever this file lists.\n"
        )
        writer = csv.writer(handle)
        writer.writerow(["ticker", "cik"])
        writer.writerows(rows)
    print(f"wrote {len(rows)} companies to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
