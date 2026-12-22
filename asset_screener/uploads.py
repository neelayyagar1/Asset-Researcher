"""A reader's own data, read from an uploaded CSV.

The file comes from an upload box, so everything about it is treated as
hostile until shown otherwise: its size is capped before it is parsed,
its text is decoded strictly, a cell that is not a finite number is
skipped rather than coerced, and a column name becomes a criterion id
only after it has been reduced to letters, digits and underscores.
"""

from __future__ import annotations

import csv
import io
import math
import re

MAX_BYTES = 2_000_000
MAX_COLUMNS = 40
MAX_ROWS = 20_000


def slug(text: str) -> str:
    """A name a formula can use: lower case, underscores, 40 characters."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")
    if cleaned and cleaned[0].isdigit():
        cleaned = f"c_{cleaned}"
    return cleaned[:40]


def _number(cell: str) -> float | None:
    cleaned = cell.strip().replace(",", "").replace("%", "").replace("$", "")
    if not cleaned:
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def read_columns(
    raw: bytes, universe: set[str]
) -> tuple[dict[str, dict[str, float]], list[str]]:
    """(column name -> ticker -> value, problems).

    The first column is the ticker. Every other column that holds at
    least one number for a company in the universe comes back; a column
    of text, or of tickers the screen does not cover, does not.
    """
    if len(raw) > MAX_BYTES:
        return {}, ["The file is larger than 2 MB."]
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return {}, ["The file is not UTF-8 text."]
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except (StopIteration, csv.Error):
        return {}, ["The file is empty."]
    if len(header) < 2:
        return {}, [
            "The file needs a ticker column and at least one column of numbers."
        ]
    problems: list[str] = []
    names = [h.strip() for h in header[1:MAX_COLUMNS + 1]]
    if len(header) - 1 > MAX_COLUMNS:
        problems.append(f"Only the first {MAX_COLUMNS} columns were read.")
    columns: dict[str, dict[str, float]] = {name: {} for name in names if name}
    outside = 0
    try:
        for line, row in enumerate(reader):
            if line >= MAX_ROWS:
                problems.append(f"Only the first {MAX_ROWS:,} rows were read.")
                break
            if not row:
                continue
            ticker = re.sub(r"[.\-/ ]", "-", row[0].strip().upper().lstrip("$"))
            if ticker not in universe:
                outside += 1
                continue
            for name, cell in zip(names, row[1:]):
                if not name:
                    continue
                value = _number(cell)
                if value is not None:
                    columns[name][ticker] = value
    except csv.Error:
        problems.append("The file stopped being readable part-way through.")
    if outside:
        problems.append(
            f"{outside:,} rows named a ticker outside the universe."
        )
    return {name: col for name, col in columns.items() if col}, problems
