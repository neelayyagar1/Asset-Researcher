"""The point-in-time fact store.

One SQLite file. Every fact is kept with the date it was FILED as well
as the period it describes, and that second date is the reason this
module exists.

Asset Researcher builds each series from the most recently filed value
for a period, because a note written today should use the best current
understanding of what happened. A screen cannot borrow that rule. Rank
the universe "as of March 2023" on figures restated in 2024 and the
ranking has read tomorrow's newspaper: it uses numbers nobody could
have had, and any test of the screen against history comes out
flattered by exactly the amount of that leak. The quantitative name for
it is look-ahead bias, and it is the first thing a quant asks about.

So the question this store answers is never "what is revenue for
FY2022" but "what was revenue for FY2022 KNOWN TO BE on this date" -
the row with the latest `filed` on or before it. Asking with today's
date gives the researcher's answer; asking with an old one gives the
world as it stood.

Rows are deduplicated on the way in without losing that property: a
period's value is stored when it is first filed and again only when a
later filing CHANGES it. A comparative column repeating last year's
figure unchanged carries no information about what was known when, and
is two thirds of the raw data.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

SCHEMA_VERSION = "1"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS companies (
    cik INTEGER PRIMARY KEY,
    ticker TEXT NOT NULL,
    name TEXT NOT NULL,
    sic TEXT NOT NULL DEFAULT '',
    sic_description TEXT NOT NULL DEFAULT '',
    statement_model TEXT NOT NULL DEFAULT 'standard',
    sector TEXT NOT NULL DEFAULT 'Unclassified',
    exchange TEXT NOT NULL DEFAULT '',
    fiscal_year_end TEXT NOT NULL DEFAULT '',
    foreign_currency TEXT NOT NULL DEFAULT '',
    ingested TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS companies_ticker ON companies (ticker);
CREATE TABLE IF NOT EXISTS facts (
    cik INTEGER NOT NULL,
    metric TEXT NOT NULL,
    tag TEXT NOT NULL,
    start TEXT NOT NULL DEFAULT '',
    end TEXT NOT NULL,
    value REAL NOT NULL,
    filed TEXT NOT NULL,
    accn TEXT NOT NULL,
    form TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (cik, metric, tag, start, end, filed, accn)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS filings (
    cik INTEGER NOT NULL,
    accn TEXT NOT NULL,
    form TEXT NOT NULL,
    filed TEXT NOT NULL,
    period TEXT NOT NULL DEFAULT '',
    items TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (cik, accn)
);
CREATE INDEX IF NOT EXISTS filings_by_form ON filings (cik, form, filed);
CREATE TABLE IF NOT EXISTS quotes (
    ticker TEXT PRIMARY KEY,
    price REAL NOT NULL,
    as_of TEXT NOT NULL,
    source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS market_reference (
    ticker TEXT PRIMARY KEY,
    market_cap REAL NOT NULL,
    as_of TEXT NOT NULL,
    source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reference_metrics (
    ticker TEXT PRIMARY KEY,
    as_of TEXT NOT NULL,
    source TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS prices (
    ticker TEXT NOT NULL,
    date TEXT NOT NULL,
    close REAL NOT NULL,
    volume REAL,
    PRIMARY KEY (ticker, date)
);
CREATE TABLE IF NOT EXISTS dividends (
    ticker TEXT NOT NULL,
    ex_date TEXT NOT NULL,
    pay_date TEXT NOT NULL DEFAULT '',
    amount REAL NOT NULL,
    kind TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (ticker, ex_date, kind, amount)
);
CREATE TABLE IF NOT EXISTS splits (
    ticker TEXT NOT NULL,
    date TEXT NOT NULL,
    ratio REAL NOT NULL,
    PRIMARY KEY (ticker, date)
);
CREATE TABLE IF NOT EXISTS short_interest (
    ticker TEXT NOT NULL,
    settlement_date TEXT NOT NULL,
    short_shares REAL NOT NULL,
    avg_daily_volume REAL,
    days_to_cover REAL,
    PRIMARY KEY (ticker, settlement_date)
);
CREATE TABLE IF NOT EXISTS insider_transactions (
    cik INTEGER NOT NULL,
    accn TEXT NOT NULL,
    line INTEGER NOT NULL,
    filed TEXT NOT NULL,
    transaction_date TEXT NOT NULL,
    owner TEXT NOT NULL,
    is_officer INTEGER NOT NULL DEFAULT 0,
    is_director INTEGER NOT NULL DEFAULT 0,
    officer_title TEXT NOT NULL DEFAULT '',
    code TEXT NOT NULL,
    acquired INTEGER NOT NULL,
    shares REAL NOT NULL,
    price REAL,
    shares_after REAL,
    planned INTEGER NOT NULL DEFAULT 0,
    reinvested INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (cik, accn, line)
);
"""

# Columns added after the first store was built. A store is a few hours
# of fetching, so an older one gains the column in place.
_ADDED_COLUMNS = (
    ("insider_transactions", "reinvested", "INTEGER NOT NULL DEFAULT 0"),
)


@dataclass(frozen=True)
class CompanyRow:
    cik: int
    ticker: str
    name: str
    sic: str = ""
    sic_description: str = ""
    statement_model: str = "standard"
    sector: str = "Unclassified"
    exchange: str = ""
    fiscal_year_end: str = ""
    foreign_currency: str = ""
    ingested: str = ""


@dataclass(frozen=True)
class FactRow:
    metric: str
    tag: str
    start: str  # '' for an instant
    end: str
    value: float
    filed: str
    accn: str
    form: str = ""


@dataclass(frozen=True)
class FilingRow:
    accn: str
    form: str
    filed: str
    period: str = ""
    items: str = ""


class Store:
    """A thin, explicit wrapper. No ORM: the queries are the design."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)
        for table, column, kind in _ADDED_COLUMNS:
            have = {row[1] for row in self._db.execute(f"PRAGMA table_info({table})")}
            if column not in have:
                self._db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        self._db.execute(
            "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema', ?)",
            (SCHEMA_VERSION,),
        )
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self._db
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise

    # ------------------------------------------------------------- meta

    def set_meta(self, key: str, value: str) -> None:
        with self.transaction() as db:
            db.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_meta(self, key: str, default: str = "") -> str:
        row = self._db.execute(
            "SELECT value FROM meta WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default

    # -------------------------------------------------------- companies

    def upsert_company(self, company: CompanyRow) -> None:
        with self.transaction() as db:
            # The ticker is unique, and a ticker can move between filers
            # (a spin-off keeping the parent's symbol). The old holder
            # gives it up rather than the write failing.
            db.execute(
                "DELETE FROM companies WHERE ticker = ? AND cik != ?",
                (company.ticker, company.cik),
            )
            db.execute(
                "INSERT INTO companies (cik, ticker, name, sic, "
                "sic_description, statement_model, sector, exchange, "
                "fiscal_year_end, foreign_currency, ingested) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(cik) DO UPDATE SET ticker = excluded.ticker, "
                "name = excluded.name, sic = excluded.sic, "
                "sic_description = excluded.sic_description, "
                "statement_model = excluded.statement_model, "
                "sector = excluded.sector, exchange = excluded.exchange, "
                "fiscal_year_end = excluded.fiscal_year_end, "
                "foreign_currency = excluded.foreign_currency, "
                "ingested = excluded.ingested",
                (
                    company.cik, company.ticker, company.name, company.sic,
                    company.sic_description, company.statement_model,
                    company.sector, company.exchange,
                    company.fiscal_year_end, company.foreign_currency,
                    company.ingested,
                ),
            )

    def companies(self) -> list[CompanyRow]:
        rows = self._db.execute(
            "SELECT * FROM companies ORDER BY ticker"
        ).fetchall()
        return [CompanyRow(**dict(row)) for row in rows]

    def company(self, ticker: str) -> CompanyRow | None:
        row = self._db.execute(
            "SELECT * FROM companies WHERE ticker = ?", (ticker.upper(),)
        ).fetchone()
        return CompanyRow(**dict(row)) if row else None

    # ------------------------------------------------------------ facts

    def replace_facts(self, cik: int, facts: Iterable[FactRow]) -> int:
        """All of one company's facts, atomically.

        Replace rather than merge: an ingest is a complete statement of
        what the SEC currently publishes for the filer, and a merge
        would keep rows the SEC has since withdrawn.
        """
        rows = [
            (cik, f.metric, f.tag, f.start, f.end, f.value, f.filed,
             f.accn, f.form)
            for f in facts
        ]
        with self.transaction() as db:
            db.execute("DELETE FROM facts WHERE cik = ?", (cik,))
            db.executemany(
                "INSERT OR REPLACE INTO facts (cik, metric, tag, start, "
                "end, value, filed, accn, form) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

    def facts(self, cik: int, as_of: str | None = None) -> list[FactRow]:
        """Every fact for a filer that had been filed by `as_of`.

        `as_of` is an ISO date. None means now. The filter is on the
        FILING date, which is the whole point: a figure restated later
        is invisible until the day the restatement was filed.
        """
        if as_of is None:
            cursor = self._db.execute(
                "SELECT metric, tag, start, end, value, filed, accn, form "
                "FROM facts WHERE cik = ?",
                (cik,),
            )
        else:
            cursor = self._db.execute(
                "SELECT metric, tag, start, end, value, filed, accn, form "
                "FROM facts WHERE cik = ? AND filed <= ?",
                (cik, as_of),
            )
        return [FactRow(**dict(row)) for row in cursor.fetchall()]

    def fact_count(self) -> int:
        return self._db.execute("SELECT COUNT(*) FROM facts").fetchone()[0]

    # ---------------------------------------------------------- filings

    def replace_filings(self, cik: int, filings: Iterable[FilingRow]) -> None:
        rows = [
            (cik, f.accn, f.form, f.filed, f.period, f.items)
            for f in filings
        ]
        with self.transaction() as db:
            db.execute("DELETE FROM filings WHERE cik = ?", (cik,))
            db.executemany(
                "INSERT OR REPLACE INTO filings (cik, accn, form, filed, "
                "period, items) VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )

    def filings(self, cik: int, as_of: str | None = None) -> list[FilingRow]:
        if as_of is None:
            cursor = self._db.execute(
                "SELECT accn, form, filed, period, items FROM filings "
                "WHERE cik = ? ORDER BY filed",
                (cik,),
            )
        else:
            cursor = self._db.execute(
                "SELECT accn, form, filed, period, items FROM filings "
                "WHERE cik = ? AND filed <= ? ORDER BY filed",
                (cik, as_of),
            )
        return [FilingRow(**dict(row)) for row in cursor.fetchall()]

    # ----------------------------------------------------------- market

    def set_quote(self, ticker: str, price: float, as_of: str, source: str) -> None:
        with self.transaction() as db:
            db.execute(
                "INSERT INTO quotes (ticker, price, as_of, source) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(ticker) DO UPDATE SET "
                "price = excluded.price, as_of = excluded.as_of, "
                "source = excluded.source",
                (ticker, price, as_of, source),
            )

    def quotes(self) -> dict[str, tuple[float, str, str]]:
        return {
            row["ticker"]: (row["price"], row["as_of"], row["source"])
            for row in self._db.execute("SELECT * FROM quotes").fetchall()
        }

    def set_reference_cap(
        self, ticker: str, market_cap: float, as_of: str, source: str
    ) -> None:
        with self.transaction() as db:
            db.execute(
                "INSERT INTO market_reference (ticker, market_cap, as_of, "
                "source) VALUES (?, ?, ?, ?) ON CONFLICT(ticker) DO UPDATE "
                "SET market_cap = excluded.market_cap, as_of = excluded.as_of, "
                "source = excluded.source",
                (ticker, market_cap, as_of, source),
            )

    def reference_caps(self) -> dict[str, float]:
        return {
            row["ticker"]: row["market_cap"]
            for row in self._db.execute(
                "SELECT ticker, market_cap FROM market_reference"
            ).fetchall()
        }

    def set_reference_metrics(
        self, ticker: str, metrics: dict, as_of: str, source: str
    ) -> None:
        """A second provider's own figures, kept only to audit ours."""
        with self.transaction() as db:
            db.execute(
                "INSERT INTO reference_metrics (ticker, as_of, source, payload) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(ticker) DO UPDATE SET "
                "as_of = excluded.as_of, source = excluded.source, "
                "payload = excluded.payload",
                (ticker, as_of, source, json.dumps(metrics, sort_keys=True)),
            )

    def reference_metrics(self) -> dict[str, dict]:
        return {
            row["ticker"]: json.loads(row["payload"])
            for row in self._db.execute(
                "SELECT ticker, payload FROM reference_metrics"
            ).fetchall()
        }

    def replace_prices(
        self, ticker: str, bars: Iterable[tuple[str, float, float | None]]
    ) -> int:
        rows = [(ticker, d, c, v) for d, c, v in bars]
        with self.transaction() as db:
            db.execute("DELETE FROM prices WHERE ticker = ?", (ticker,))
            db.executemany(
                "INSERT OR REPLACE INTO prices (ticker, date, close, volume) "
                "VALUES (?, ?, ?, ?)",
                rows,
            )
        return len(rows)

    # The exchange's record of what each common share was paid, and of
    # each split. A company the record was asked about and that has paid
    # nothing is marked as asked, so "none" can be told from "not known".

    def replace_dividends(
        self, ticker: str, rows: Iterable[tuple[str, str, float, str]],
        splits: Iterable[tuple[str, float]], asked: str,
    ) -> None:
        """(ex date, pay date, amount, kind) and (date, new shares per old)."""
        with self.transaction() as db:
            db.execute("DELETE FROM dividends WHERE ticker = ?", (ticker,))
            db.execute("DELETE FROM splits WHERE ticker = ?", (ticker,))
            db.executemany(
                "INSERT OR REPLACE INTO dividends (ticker, ex_date, pay_date, amount, kind) "
                "VALUES (?, ?, ?, ?, ?)",
                [(ticker, ex, pay, amount, kind) for ex, pay, amount, kind in rows],
            )
            db.executemany(
                "INSERT OR REPLACE INTO splits (ticker, date, ratio) VALUES (?, ?, ?)",
                [(ticker, day, ratio) for day, ratio in splits],
            )
            db.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (f"dividends_asked:{ticker}", asked),
            )

    def dividend_record(self) -> dict[str, list[tuple[str, float, str]]]:
        """ticker -> [(ex date, amount per share on TODAY's share basis,
        kind)], oldest first, for every company the record was asked
        about. A company that has paid nothing is here with an empty
        list. Kind is the exchange's: "CD" a regular dividend, "SC" a
        special one."""
        asked = [
            row["key"].split(":", 1)[1]
            for row in self._db.execute(
                "SELECT key FROM meta WHERE key LIKE 'dividends_asked:%'"
            ).fetchall()
        ]
        splits: dict[str, list[tuple[str, float]]] = {}
        for row in self._db.execute("SELECT ticker, date, ratio FROM splits").fetchall():
            splits.setdefault(row["ticker"], []).append((row["date"], row["ratio"]))
        out: dict[str, list[tuple[str, float, str]]] = {ticker: [] for ticker in asked}
        for row in self._db.execute(
            "SELECT ticker, ex_date, amount, kind FROM dividends ORDER BY ticker, ex_date"
        ).fetchall():
            if row["ticker"] not in out:
                continue
            since = 1.0
            for day, ratio in splits.get(row["ticker"], ()):
                # A dividend that went ex before a split was paid on
                # the old, fewer shares.
                if day > row["ex_date"] and ratio > 0:
                    since *= ratio
            out[row["ticker"]].append((row["ex_date"], row["amount"] / since, row["kind"]))
        return out

    def prices(self, ticker: str) -> list[tuple[str, float]]:
        return [
            (row["date"], row["close"])
            for row in self._db.execute(
                "SELECT date, close FROM prices WHERE ticker = ? "
                "ORDER BY date",
                (ticker,),
            ).fetchall()
        ]

    def turnover(self, ticker: str, sessions: int = 20) -> float | None:
        """Average value traded a day over the last `sessions` sessions
        that have a volume. None where fewer than half of them do."""
        rows = self._db.execute(
            "SELECT close, volume FROM prices WHERE ticker = ? "
            "ORDER BY date DESC LIMIT ?",
            (ticker, sessions),
        ).fetchall()
        traded = [r["close"] * r["volume"] for r in rows if r["volume"]]
        if len(traded) < max(1, sessions // 2):
            return None
        return sum(traded) / len(traded)

    def tickers_with_prices(self) -> set[str]:
        return {
            row[0]
            for row in self._db.execute(
                "SELECT DISTINCT ticker FROM prices"
            ).fetchall()
        }

    def upsert_short_interest(
        self, rows: Iterable[tuple[str, str, float, float | None, float | None]]
    ) -> int:
        rows = list(rows)
        with self.transaction() as db:
            db.executemany(
                "INSERT OR REPLACE INTO short_interest (ticker, "
                "settlement_date, short_shares, avg_daily_volume, "
                "days_to_cover) VALUES (?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

    def latest_settlement(self) -> str | None:
        """The last FINRA settlement date on record, for saying how old
        a short-interest figure is."""
        row = self._db.execute("SELECT MAX(settlement_date) FROM short_interest").fetchone()
        return row[0] if row else None

    def short_interest(self, ticker: str) -> list[sqlite3.Row]:
        return self._db.execute(
            "SELECT * FROM short_interest WHERE ticker = ? "
            "ORDER BY settlement_date",
            (ticker,),
        ).fetchall()

    def replace_insider_transactions(self, cik: int, rows: Iterable[tuple]) -> int:
        rows = list(rows)
        with self.transaction() as db:
            db.execute(
                "DELETE FROM insider_transactions WHERE cik = ?", (cik,)
            )
            db.executemany(
                "INSERT OR REPLACE INTO insider_transactions (cik, accn, "
                "line, filed, transaction_date, owner, is_officer, "
                "is_director, officer_title, code, acquired, shares, price, "
                "shares_after, planned, reinvested) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

    def insider_transactions(self, cik: int) -> list[sqlite3.Row]:
        return self._db.execute(
            "SELECT * FROM insider_transactions WHERE cik = ? "
            "ORDER BY transaction_date",
            (cik,),
        ).fetchall()
