"""Insider transactions from Form 4, and what they are worth as a signal.

The question the screen was asked: is an insider buy valuable, or noise?
The filings answer most of it, because a Form 4 says more than "bought":

  the transaction code    P is an open-market purchase and S a sale.
                          Everything else - option exercises (M), grants
                          (A), shares withheld for tax (F), gifts (G) -
                          is compensation or housekeeping, not a view on
                          the price, and is not counted as buying.
  who                     an officer's title and whether they sit on the
                          board
  how much, against what  shares bought and shares held afterwards, so a
                          purchase can be sized against the stake it
                          added to
  planned or not          a trade under a Rule 10b5-1 plan was scheduled
                          months earlier and carries no information
                          about today

And three things a Form 4 does not say unless it is asked:

  which company           a company's filing index lists every Form 4 it
                          is party to, including the ones where it is
                          the owner. Bank of America's index holds 64
                          "purchases" in a year, all of other issuers'
                          shares by its own trading desks.
  whether an insider      anyone above ten percent files one. LS Power
                          selling $2.6bn of NRG it was paid in a deal
                          is a Form 4, and so is Berkshire buying
                          Lennar. Neither is an officer or a director.
  whether it was said     joint filers each report the same shares:
  twice                   Silver Lake's funds each file Dell's sales.
  whether anyone chose    a dividend reinvested on restricted stock is
                          filed under P by some companies. Eleven Simon
                          Property directors "bought" every quarter-end;
                          the footnote on each line says what it was.

Form 4 is XML and every one is on EDGAR. Parsing is pure and tested;
only `build_insider_transactions` touches the network.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from lxml import etree

from asset_screener.store import Store

PURCHASE = "P"
SALE = "S"

# How much a purchase by each kind of insider counts. The chief
# executive and the finance chief know most and are watched most; a
# director's purchase is real but further from the numbers.
_ROLE_WEIGHTS = (
    (("chief executive", "ceo", "chief financial", "cfo", "principal executive",
      "principal financial"), 3.0),
    (("president", "chief operating", "coo", "chairman", "chair"), 2.0),
)
_OFFICER_WEIGHT = 1.5
_DIRECTOR_WEIGHT = 1.0

# Filings fetched at once. The client's limiter is shared and holds the
# total under the SEC's ceiling whatever this is; without it the build
# waits on one response at a time and runs at a third of the limit.
_WORKERS = 8


def _text(node, path: str) -> str:
    found = node.find(path)
    if found is None or found.text is None:
        return ""
    return found.text.strip()


def _number(node, path: str) -> float | None:
    raw = _text(node, path)
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def _flag(node, path: str) -> int:
    return 1 if _text(node, path).lower() in ("1", "true") else 0


def _reinvested(row, notes: dict[str, str]) -> int:
    """Whether the footnotes on this line call it a reinvested dividend."""
    said = " ".join(notes.get(ref.get("id"), "") for ref in row.iter("footnoteId"))
    return 1 if "dividend" in said and "reinvest" in said else 0


def _owner(node) -> tuple[str, int, int, str]:
    """A reporting owner: name, officer, director, title."""
    relationship = node.find(".//reportingOwnerRelationship")
    if relationship is None:
        return _text(node, ".//rptOwnerName"), 0, 0, ""
    return (
        _text(node, ".//rptOwnerName"),
        _flag(relationship, "isOfficer"),
        _flag(relationship, "isDirector"),
        _text(relationship, "officerTitle"),
    )


def parse_form4(xml: bytes | str) -> list[dict]:
    """The non-derivative transactions in one Form 4.

    Derivative transactions (the option grant itself) are left out: the
    signal is in shares changing hands for cash, and those sit in the
    non-derivative table.
    """
    if isinstance(xml, str):
        xml = xml.encode("utf-8")
    try:
        root = etree.fromstring(xml, parser=etree.XMLParser(
            resolve_entities=False, no_network=True, recover=True,
        ))
    except etree.XMLSyntaxError:
        return []
    if root is None:
        return []
    owners = [_owner(node) for node in root.findall(".//reportingOwner")]
    if not owners:
        return []
    # A form can be filed jointly - a director and the fund they sit
    # for. The insider is whichever filer is flagged as one, wherever
    # they come in the list.
    lead = next((o for o in owners if o[1] or o[2]), owners[0])
    name, title = lead[0], lead[3]
    is_officer = 1 if any(o[1] for o in owners) else 0
    is_director = 1 if any(o[2] for o in owners) else 0
    raw_issuer = _text(root, ".//issuer/issuerCik")
    issuer_cik = int(raw_issuer) if raw_issuer.isdigit() else None
    # The 10b5-1 checkbox was added to the form in 2023. Before it, a
    # plan was disclosed in a footnote, which is searched as a fallback.
    planned = _flag(root, "aff10b5One")
    if not planned:
        footnotes = " ".join(
            (note.text or "") for note in root.findall(".//footnote")
        ).lower()
        planned = 1 if "10b5-1" in footnotes else 0

    notes = {
        note.get("id"): " ".join((note.text or "").lower().split())
        for note in root.findall(".//footnote")
    }
    out = []
    for line, row in enumerate(root.findall(".//nonDerivativeTransaction")):
        code = _text(row, ".//transactionCoding/transactionCode")
        shares = _number(row, ".//transactionAmounts/transactionShares/value")
        when = _text(row, ".//transactionDate/value")
        if not code or not shares or not when:
            continue
        acquired = _text(
            row, ".//transactionAmounts/transactionAcquiredDisposedCode/value"
        ).upper()
        out.append({
            "line": line,
            "transaction_date": when[:10],
            "issuer_cik": issuer_cik,
            "owner": name,
            "is_officer": is_officer,
            "is_director": is_director,
            "officer_title": title,
            "code": code.upper(),
            "acquired": 1 if acquired == "A" else 0,
            "shares": shares,
            "price": _number(
                row, ".//transactionAmounts/transactionPricePerShare/value"
            ),
            "shares_after": _number(
                row, ".//postTransactionAmounts/sharesOwnedFollowingTransaction/value"
            ),
            "planned": planned,
            "reinvested": _reinvested(row, notes),
        })
    return out


def ownership_xml(submission: bytes) -> bytes | None:
    """The ownership document inside a complete submission file."""
    start = submission.find(b"<ownershipDocument>")
    end = submission.find(b"</ownershipDocument>")
    if start < 0 or end < start:
        return None
    return submission[start:end + len(b"</ownershipDocument>")]


def role_weight(is_officer: int, is_director: int, title: str) -> float:
    lowered = title.lower()
    for words, weight in _ROLE_WEIGHTS:
        if any(word in lowered for word in words):
            return weight
    if is_officer:
        return _OFFICER_WEIGHT
    if is_director:
        return _DIRECTOR_WEIGHT
    return 0.0  # a large holder who is neither is not an insider here


def conviction(transactions: list[dict]) -> float:
    """One number for how much the open-market buying says.

    Each purchase scores its role weight, times how much it added to the
    buyer's existing stake (capped at doubling it), halved if it was
    made under a scheduled plan. A chief executive adding forty percent
    to their holding outweighs ten directors adding half a percent each,
    which is the ranking a person reading the filings would give.
    """
    score = 0.0
    for t in transactions:
        if t["code"] != PURCHASE or t.get("reinvested"):
            continue
        after = t["shares_after"] or 0.0
        before = max(after - t["shares"], 0.0)
        if before > 0:
            added = min(t["shares"] / before, 1.0)
        else:
            added = 1.0  # a first purchase is the whole stake
        weight = role_weight(t["is_officer"], t["is_director"], t["officer_title"])
        score += weight * added * (0.5 if t["planned"] else 1.0)
    return score


def by_insiders(rows: list[dict]) -> list[dict]:
    """Officers' and directors' trades, each counted once.

    A holder above ten percent who is neither files the same form, and
    one such sale can be a fifth of the company. That is a fact about
    who owns it, not about what the people running it think of the
    price, and the criteria are described as the second.

    Joint filers each report the same shares. The same date, code,
    share count and price under two names is one trade; under one name
    it is two lots, and both stand.
    """
    first: dict[tuple, str] = {}
    out = []
    for row in rows:
        if not (row["is_officer"] or row["is_director"]):
            continue
        key = (row["transaction_date"], row["code"], row["shares"], row["price"])
        if first.setdefault(key, row["owner"]) != row["owner"]:
            continue
        out.append(row)
    return out


def whole_reinvestments(rows: list[dict]) -> list[dict]:
    """Mark every lot of a reinvested dividend, not only the footnoted one.

    A reinvestment fills in several lots at prices a few cents apart,
    and some filers footnote the first line only. A purchase on the
    same form and the same day as a line the form calls a reinvested
    dividend is the rest of it.
    """
    marked = {
        (r["accn"], r["transaction_date"])
        for r in rows if r["code"] == PURCHASE and r["reinvested"]
    }
    return [
        {**r, "reinvested": 1}
        if r["code"] == PURCHASE and (r["accn"], r["transaction_date"]) in marked
        else r
        for r in rows
    ]


def without_superseded(rows: list[dict], amendments: set[str]) -> list[dict]:
    """Drop a line that a later Form 4/A restates.

    An amendment repeats the line it corrects. A Phillips 66 officer's
    sale was filed at $2,110,482 a share and amended to $211.0482; with
    both counted she had sold $7.4bn of stock. The original goes where
    an amended line by the same person on the same day, of the same
    kind, matches it in shares or in price. An amended line that
    matches nothing is a trade the original left out, and both stand.
    """
    amended = [r for r in rows if r["accn"] in amendments]
    if not amended:
        return rows

    def restated(row: dict) -> bool:
        return any(
            a["owner"] == row["owner"]
            and a["transaction_date"] == row["transaction_date"]
            and a["code"] == row["code"]
            and (a["shares"] == row["shares"] or a["price"] == row["price"])
            for a in amended
        )

    return [r for r in rows if r["accn"] in amendments or not restated(r)]


# A stock that has since split a hundred for one is rarer than a price
# typed without its decimal point, so a price this far from the day's
# close (which is adjusted for later splits) is not a price.
_PRICE_BAND = 100.0


def believable_price(row: dict, closes: dict[str, float] | None) -> float | None:
    """The trade's price, or None where it cannot have been one."""
    price = row["price"]
    if not price:
        return None
    close = (closes or {}).get(row["transaction_date"])
    if close and not (close / _PRICE_BAND <= price <= close * _PRICE_BAND):
        return None
    return price


def insider_scalars(
    store: Store, cik: int, today: date,
    closes: dict[str, float] | None = None,
    as_of: str | None = None,
) -> dict[str, float | None]:
    """The insider criteria for one company, or {} if none are loaded.

    `closes` is the company's closing price by date, where there is one,
    and is used only to refuse a price that cannot be right. `as_of`
    leaves out every trade reported after that day.
    """
    if not store.get_meta(f"insiders_from:{cik}"):
        return {}
    amendments = {f.accn for f in store.filings(cik, as_of) if f.form == "4/A"}
    rows = by_insiders(whole_reinvestments(without_superseded(
        [dict(row) for row in store.insider_transactions(cik)
         if as_of is None or row["filed"] <= as_of], amendments
    )))
    year_ago = (today - timedelta(days=365)).isoformat()
    quarter_ago = (today - timedelta(days=91)).isoformat()
    covered_from = store.get_meta(f"insiders_from:{cik}")
    if covered_from > year_ago:
        # The index does not reach back a year, so a count of the year's
        # buying would be a count of part of it.
        return {name: None for name in (
            "insider_net_value_12m", "insider_buyers_12m",
            "insider_buyers_3m", "insider_conviction",
        )}
    recent = [r for r in rows if r["transaction_date"] >= year_ago]
    # A reinvested dividend is shares arriving, not a decision to buy.
    bought = [r for r in recent if r["code"] == PURCHASE and not r["reinvested"]]
    sold = [r for r in recent if r["code"] == SALE]

    def value(transactions: list[dict]) -> float:
        return sum(
            t["shares"] * (believable_price(t, closes) or 0.0)
            for t in transactions
        )

    return {
        "insider_net_value_12m": value(bought) - value(sold),
        "insider_buyers_12m": float(len({r["owner"] for r in bought})),
        "insider_buyers_3m": float(len({
            r["owner"] for r in bought if r["transaction_date"] >= quarter_ago
        })),
        "insider_conviction": conviction(recent),
    }


def build_insider_transactions(
    store: Store, client, universe: list[tuple[str, int]], force: bool = False
) -> int:
    """Fetch and parse the last year's Form 4s for each company."""
    from asset_researcher.sources.edgar.client import EdgarError

    today = date.today()
    since = (today - timedelta(days=400)).isoformat()
    failures = 0
    incomplete: list[str] = []
    pool = ThreadPoolExecutor(max_workers=_WORKERS)
    for index, (ticker, cik) in enumerate(universe, 1):
        if store.get_meta(f"insiders_built:{cik}") == today.isoformat() and not force:
            continue
        forms = [
            f for f in store.filings(cik)
            if f.form in ("4", "4/A") and f.filed >= since
        ]
        rows = []
        unread: list[str] = []

        def read(filing, cik=cik) -> bytes | None:
            folder = filing.accn.replace("-", "")
            # The complete submission, which carries the ownership XML
            # inline. One request a filing rather than an index lookup
            # and then the document, which halves a build that is
            # forty thousand filings long.
            try:
                return client.fetch_bytes(
                    f"https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/"
                    f"{filing.accn}.txt"
                )
            except EdgarError:
                return None

        for filing, submission in zip(forms, pool.map(read, forms)):
            if submission is None:
                failures += 1
                unread.append(filing.accn)
                continue
            xml = ownership_xml(submission)
            if xml is None:
                continue
            trades = parse_form4(xml)
            if any(t["issuer_cik"] not in (None, cik) for t in trades):
                # The company is the owner here, not the issuer: these
                # are another company's shares.
                continue
            for t in trades:
                rows.append((
                    cik, filing.accn, t["line"], filing.filed,
                    t["transaction_date"], t["owner"], t["is_officer"],
                    t["is_director"], t["officer_title"], t["code"],
                    t["acquired"], t["shares"], t["price"],
                    t["shares_after"], t["planned"], t["reinvested"],
                ))
        store.replace_insider_transactions(cik, rows)
        # The window these transactions cover starts where the filing
        # index starts, or 400 days back, whichever is later.
        reach = store.get_meta(f"filings_from:{cik}") or since
        store.set_meta(f"insiders_from:{cik}", max(reach, since))
        if unread:
            # A filing that could not be fetched is a purchase or a sale
            # the screen would not know about. The company is not marked
            # as built, so the next run reads it again, and it is named
            # here so the gap is not a number at the end of a log.
            incomplete.append(ticker)
            print(
                f"{ticker}: {len(unread)} of {len(forms)} filings could not "
                f"be fetched ({', '.join(unread[:3])}); not marked as built",
                flush=True,
            )
        else:
            store.set_meta(f"insiders_built:{cik}", today.isoformat())
        if index % 10 == 0 or index == len(universe):
            print(
                f"[{index}/{len(universe)}] {ticker}: {len(forms)} forms, "
                f"{len(rows)} transactions",
                flush=True,
            )
    pool.shutdown()
    if incomplete:
        print(
            f"insiders: {failures} filings could not be fetched for "
            f"{', '.join(incomplete)}. Run the stage again to read them.",
            flush=True,
        )
        return 1
    store.set_meta("insiders_built", today.isoformat())
    print("insiders: done, every filing read", flush=True)
    return 0
