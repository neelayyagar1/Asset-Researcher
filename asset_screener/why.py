"""Why a figure is blank.

A blank is not one thing. Apple has no PEG because nothing is missing:
its earnings fell, and a price over a negative growth rate is not a
number. Monster has no dividend cover because it pays no dividend.
Freeport had no EPS growth because a tag was not on file. A reader who
sees three dashes cannot tell the company that failed a test from the
one the test does not describe from the one the data does not reach,
and the last of those is the only one that is the screen's fault.

This walks a formula the way the evaluator does and stops at the first
thing that made it come to nothing. It is a second reading of the same
tree, kept apart from `formula.Scope._eval` on purpose: the evaluator
remembers what it has worked out, and a remembered blank has forgotten
its reason.

`cause()` returns a small tuple; `say()` turns it into the sentence the
page prints. The tuple is what the tests check.
"""

from __future__ import annotations

import ast

from asset_screener.formula import FormulaError, Scope

# A line a company does not file because it has none of the thing. The
# sentence says so; "not in its filings" would read as a gap in the data.
_HAS_NONE = {
    "dps": "Pays no dividend",
    "dividends_paid": "Pays no dividend",
    "dividends_declared": "Pays no dividend",
    "rd_expense": "Reports no research and development spending",
    "inventory": "Carries no inventory",
    "deferred_revenue": "Reports no deferred revenue",
    "cogs": "Does not report a cost of revenue",
    "gross_profit": "Does not report a cost of revenue",
    "interest_expense": "Does not report interest expense",
    "sbc": "Reports no share-based pay",
    "operating_lease_cost": "Reports no operating lease cost",
    "operating_lease_liability": "Reports no operating leases",
    "buybacks": "Has bought back no shares",
    "acquisitions_paid": "Has paid for no acquisitions",
    "goodwill": "Carries no goodwill",
    "current_assets": "Does not split its balance sheet into current and long-term",
    "current_liabilities": "Does not split its balance sheet into current and long-term",
}

# What a price-based figure is short of.
_SCALAR = {
    "price": "No price on file",
    "implied_fcf_growth": (
        "No growth rate between \u221210% and +60% a year explains the price"
    ),
}


# Derived line items have no label of their own in the configuration.
_DERIVED = {
    "fcf": "Free cash flow", "ebit": "Operating profit", "ebitda": "EBITDA",
    "nopat": "Operating profit after tax", "ev": "Enterprise value",
    "net_debt": "Net debt", "total_debt": "Debt", "ffo": "Funds from operations",
    "invested_capital": "Invested capital", "fcf_smooth": "Free cash flow",
    "book_value_per_share": "Book value per share", "dpo": "Days payable",
    "dso": "Days sales outstanding", "dio": "Days of inventory",
    "tangible_equity": "Tangible equity", "sound_equity": "Equity",
    "shares_now": "Share count", "market_cap": "Market value",
}

# A guard is a line in a formula that declines to give a figure it does
# not trust. Each says what it declined, by the definition it sits in.
_GUARD = {
    "total_debt": "Its debt cannot be read reliably from the tags it files",
    "sound_equity": "Equity is under a twentieth of its assets, too little to divide by",
    "avg_equity": "Equity is negative or under a twentieth of its assets",
    "avg_invested_capital": "Invested capital is under a twentieth of its assets, too little to divide by",
    "incremental_roic": "Invested capital has not grown enough in five years to measure a return on the addition",
    "fcf_growth_smooth": "Free cash flow four years ago was negative or too small to measure growth from",
    "eps_growth": "EPS a year ago was negative or too close to zero to measure growth from",
    "piotroski_f": "Fewer than seven of the nine tests can be read",
    "m_dsri": "No receivables for the year before",
    "revenue": "Its revenue tag is smaller than its profit and is not the top line",
    "shares_now": "No share count on file agrees with another",
    "market_cap": "No market value could be built",
}

# A criterion that divides by something its formula builds in place.
_OWN_BASE = {
    "price_to_tangible_book": "Tangible equity is negative: goodwill and intangibles exceed equity",
    "tangible_book_growth_5y": "Tangible equity is negative",
    "rotce": "Tangible equity is negative",
    "pe_normalised": "Average earnings over five years are negative",
}

_PRICE_HISTORY = frozenset({
    "mom_12_1", "ret_1m", "ret_3m", "ret_6m", "ret_12m", "vol_1y",
    "beta_universe", "pct_from_high", "max_drawdown_1y", "dollar_volume_20d",
})
_FILING_INDEX = frozenset({
    "late_filings_3y", "restatement_notices_3y", "auditor_changes_3y",
    "officer_changes_1y", "impairment_notices_3y", "next_report_days",
})
_SHORT_INTEREST = frozenset({"short_shares", "days_to_cover", "short_shares_change"})
_INSIDERS = frozenset({
    "insider_net_value_12m", "insider_buyers_12m", "insider_buyers_3m",
    "insider_conviction",
})


def _label(name: str, labels: dict[str, str]) -> str:
    return _DERIVED.get(name) or labels.get(name) or name.replace("_", " ").capitalize()


def _named(node: ast.AST) -> str | None:
    """The one line item an expression is about, if it is about one."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.args:
        if node.func.id in ("fy", "now", "prev", "nz", "pos", "abs", "avg", "med", "total", "cagr", "growth"):
            return _named(node.args[0])
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Div)):
        # `cagr(eps_diluted, 3) * 100`: still about EPS.
        if isinstance(node.right, ast.Constant):
            return _named(node.left)
    return None


class _Reader:
    def __init__(self, scope: Scope, definitions, raw_names) -> None:
        self.scope = scope
        self.definitions = definitions
        self.raw = raw_names
        self.stack: list[str] = []
        # The criterion being explained: a guard written straight into
        # its formula has no definition around it to be named by.
        self.own = ""

    def value(self, node: ast.AST, mode: str, offset: int):
        try:
            return self.scope._eval(node, mode, offset)
        except FormulaError:
            return None

    def cause(self, node: ast.AST, mode: str, offset: int) -> tuple:
        if isinstance(node, ast.Name):
            return self._name(node.id, mode, offset)
        if isinstance(node, ast.UnaryOp):
            return self.cause(node.operand, mode, offset)
        if isinstance(node, ast.BinOp):
            left = self.value(node.left, mode, offset)
            if left is None:
                return self.cause(node.left, mode, offset)
            right = self.value(node.right, mode, offset)
            if right is None:
                return self.cause(node.right, mode, offset)
            if isinstance(node.op, ast.Div) and right == 0:
                return ("zero", _named(node.right))
            return ("number",)
        if isinstance(node, (ast.Compare, ast.BoolOp)):
            parts = (
                [node.left, *node.comparators] if isinstance(node, ast.Compare)
                else node.values
            )
            for part in parts:
                if self.value(part, mode, offset) is None:
                    return self.cause(part, mode, offset)
            return ("number",)
        if isinstance(node, ast.IfExp):
            return self._branch(node.test, node.body, node.orelse, mode, offset)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            return self._call(node, mode, offset)
        return ("number",)

    def _name(self, name: str, mode: str, offset: int) -> tuple:
        inside = name in self.stack
        if name in self.definitions and not inside:
            self.stack.append(name)
            try:
                return self.cause(self.definitions[name].body, mode, offset)
            finally:
                self.stack.pop()
        if name in self.raw:
            # Absent altogether, or only not far enough back.
            anywhere = (
                self.scope._lookup(name, "now", 0) is not None
                or self.scope._lookup(name, "fy", 0) is not None
            )
            if anywhere and mode == "fy" and offset > 0:
                return ("history", name, offset + 1)
            return ("absent", name)
        if name == "implied_fcf_growth":
            # The price implies a growth rate in free cash flow, and
            # there has to be some to grow.
            try:
                cash = self.scope.value("fcf", "now", 0)
            except FormulaError:
                cash = None
            if cash is None:
                return self._name("fcf", "now", 0)
            if cash <= 0:
                return ("not_positive", "fcf", self.own)
        return ("scalar", name)

    def _branch(self, test, yes, no, mode, offset) -> tuple:
        result = self.value(test, mode, offset)
        if result is None:
            return self.cause(test, mode, offset)
        taken = yes if result else no
        if (
            isinstance(taken, ast.Call) and isinstance(taken.func, ast.Name)
            and taken.func.id == "na"
        ):
            return ("guard", self.stack[-1] if self.stack else (self.own or None))
        return self.cause(taken, mode, offset)

    def _years(self, node: ast.Call, default: int | None = None) -> int:
        if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
            return int(node.args[1].value)
        return default if default is not None else 1

    def _call(self, node: ast.Call, mode: str, offset: int) -> tuple:
        name, args = node.func.id, node.args
        if not args:
            return ("guard", self.stack[-1] if self.stack else (self.own or None)) if name == "na" else ("number",)
        first = args[0]
        if name == "fy":
            return self.cause(first, "fy", offset + self._years(node, 0))
        if name == "now":
            return self.cause(first, "year" if mode == "year" else "now", offset)
        if name == "prev":
            return self.cause(first, mode, offset + self._years(node, 1))
        if name in ("chg", "growth"):
            back = self._years(node, 1)
            if self.value(first, mode, offset) is None:
                return self.cause(first, mode, offset)
            before = self.value(first, mode, offset + back)
            if before is None:
                inner = self.cause(first, mode, offset + back)
                return ("year_ago", _named(first)) if inner[0] in ("absent", "history") else inner
            return ("base", _named(first))
        if name == "cagr":
            years = self._years(node)
            same = self.scope._same_company
            if same and not same(offset, offset + years):
                return ("recast", years)
            last = self.value(first, "fy", offset)
            if last is None:
                return self.cause(first, "fy", offset)
            base = self.value(first, "fy", offset + years)
            if base is None:
                inner = self.cause(first, "fy", offset + years)
                return ("history", _named(first), years + 1) if inner[0] in ("absent", "history") else inner
            return ("base", _named(first)) if base <= 0 else ("fell_below", _named(first))
        if name in ("avg", "med", "std", "lo", "hi", "total", "slope", "count"):
            years = self._years(node)
            for back in range(years):
                if self.value(first, "fy", offset + back) is None:
                    inner = self.cause(first, "fy", offset + back)
                    if back and inner[0] in ("absent", "history"):
                        return ("history", _named(first) or inner[1], years)
                    return inner
            return ("number",)
        if name == "coalesce":
            return self.cause(first, mode, offset)
        if name == "if_" and len(args) == 3:
            return self._branch(args[0], args[1], args[2], mode, offset)
        for arg in args:
            if self.value(arg, mode, offset) is None:
                return self.cause(arg, mode, offset)
        if name in ("pos", "ln", "sqrt"):
            # A rate that came out negative is a different statement
            # from a level that did: "EPS is negative" is false of a
            # profitable company whose EPS merely fell.
            for inner in ast.walk(first):
                if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name) \
                        and inner.func.id in ("cagr", "growth", "chg", "slope"):
                    return ("no_growth", _named(inner))
            return ("not_positive", _named(first), self.own)
        return ("number",)


def cause(scope: Scope, tree: ast.Expression, definitions, raw_names, name: str = "") -> tuple:
    """The first thing that left `tree` without a value for this company.
    `name` is the criterion's own id, so a guard written into its formula
    is known by it."""
    reader = _Reader(scope, definitions, raw_names)
    reader.own = name
    try:
        found = reader.cause(tree.body, "now", 0)
        # A formula read from the fiscal year (formula.Scope.evaluate)
        # may be blank there for a reason the trailing reading hides.
        if found == ("number",):
            found = reader.cause(tree.body, "year", 0)
        return found
    except (FormulaError, RecursionError):
        return ("number",)


def say(found: tuple, labels: dict[str, str]) -> str:
    """One short sentence for the page. Never empty."""
    kind = found[0]
    name = found[1] if len(found) > 1 else None
    what = _label(name, labels) if isinstance(name, str) else ""
    if kind == "absent":
        # "Under a standard tag": a company may state the line under a
        # tag of its own, which the SEC's data feed does not carry.
        return _HAS_NONE.get(name) or f"{what} is not filed under a standard tag"
    if kind == "history":
        years = found[2]
        if name in _HAS_NONE and name not in ("cogs", "gross_profit", "interest_expense"):
            return _HAS_NONE[name]
        return (
            f"Fewer than {years} fiscal years of {what[0].lower() + what[1:]} on file"
            if what else f"Fewer than {years} fiscal years on file"
        )
    if kind == "year_ago":
        return f"No {what[0].lower() + what[1:]} for the year before" if what else "No figure for the year before"
    if kind == "recast":
        return "Recast after a spin-off or disposal; no rate is given across it"
    if kind == "base":
        return f"{what} was zero or negative at the start" if what else "The starting figure was zero or negative"
    if kind == "fell_below":
        return f"{what} is zero or negative" if what else "The figure is zero or negative"
    if kind == "no_growth":
        return f"{what} has not grown over the period" if what else "No growth over the period"
    if kind in ("not_positive", "base") and name in ("dividends_paid", "dps", "div_ps_12m"):
        return "Pays no dividend" if kind == "not_positive" else "Paid no dividend five years ago"
    if kind == "not_positive":
        if what:
            return f"{what} is zero or negative"
        own = found[2] if len(found) > 2 else ""
        return _OWN_BASE.get(own) or "The figure it divides by is zero or negative"
    if kind == "zero":
        return f"{what} is zero" if what else "The figure it divides by is zero"
    if kind == "guard":
        return _GUARD.get(name) or "No reliable reading"
    if kind == "scalar":
        if name in _PRICE_HISTORY:
            return "Too little price history"
        if name in _FILING_INDEX:
            return "Its filing index does not reach back far enough"
        if name in _SHORT_INTEREST:
            return "No short interest reported"
        if name in _INSIDERS:
            return "No insider filings on file"
        if name in ("div_ps_12m", "div_ps_growth_5y"):
            return "Pays no dividend"
        return _SCALAR.get(name) or "No reading"
    return "No reading"
