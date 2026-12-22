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

Form 4 is XML and every one is on EDGAR. Parsing is pure and tested;
only `build_insider_transactions` touches the network.
"""

from __future__ import annotations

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
    owner = root.find(".//reportingOwner")
    if owner is None:
        return []
    name = _text(owner, ".//rptOwnerName")
    relationship = owner.find(".//reportingOwnerRelationship")
    is_officer = _flag(relationship, "isOfficer") if relationship is not None else 0
    is_director = _flag(relationship, "isDirector") if relationship is not None else 0
    title = _text(relationship, "officerTitle") if relationship is not None else ""
    # The 10b5-1 checkbox was added to the form in 2023. Before it, a
    # plan was disclosed in a footnote, which is searched as a fallback.
    planned = _flag(root, "aff10b5One")
    if not planned:
        footnotes = " ".join(
            (note.text or "") for note in root.findall(".//footnote")
        ).lower()
        planned = 1 if "10b5-1" in footnotes else 0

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
    return 0.5  # a ten-percent holder who is neither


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
        if t["code"] != PURCHASE:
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


def insider_scalars(
    store: Store, cik: int, today: date
) -> dict[str, float | None]:
    """The insider criteria for one company, or {} if none are loaded."""
    if not store.get_meta(f"insiders_from:{cik}"):
        return {}
    rows = [dict(row) for row in store.insider_transactions(cik)]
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
    bought = [r for r in recent if r["code"] == PURCHASE]
    sold = [r for r in recent if r["code"] == SALE]

    def value(transactions: list[dict]) -> float:
        return sum(t["shares"] * (t["price"] or 0.0) for t in transactions)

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
    for index, (ticker, cik) in enumerate(universe, 1):
        if store.get_meta(f"insiders_built:{cik}") == today.isoformat() and not force:
            continue
        forms = [
            f for f in store.filings(cik)
            if f.form in ("4", "4/A") and f.filed >= since
        ]
        rows = []
        for filing in forms:
            folder = filing.accn.replace("-", "")
            # The complete submission, which carries the ownership XML
            # inline. One request a filing rather than an index lookup
            # and then the document, which halves a build that is
            # twenty thousand filings long.
            try:
                submission = client.fetch_bytes(
                    f"https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/"
                    f"{filing.accn}.txt"
                )
            except EdgarError:
                failures += 1
                continue
            xml = ownership_xml(submission)
            if xml is None:
                continue
            for t in parse_form4(xml):
                rows.append((
                    cik, filing.accn, t["line"], filing.filed,
                    t["transaction_date"], t["owner"], t["is_officer"],
                    t["is_director"], t["officer_title"], t["code"],
                    t["acquired"], t["shares"], t["price"],
                    t["shares_after"], t["planned"],
                ))
        store.replace_insider_transactions(cik, rows)
        # The window these transactions cover starts where the filing
        # index starts, or 400 days back, whichever is later.
        reach = store.get_meta(f"filings_from:{cik}") or since
        store.set_meta(f"insiders_from:{cik}", max(reach, since))
        store.set_meta(f"insiders_built:{cik}", today.isoformat())
        if index % 10 == 0 or index == len(universe):
            print(
                f"[{index}/{len(universe)}] {ticker}: {len(forms)} forms, "
                f"{len(rows)} transactions",
                flush=True,
            )
    store.set_meta("insiders_built", today.isoformat())
    print(f"insiders: done, {failures} fetch failures", flush=True)
    return 0
