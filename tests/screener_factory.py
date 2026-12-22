"""Small, hand-written companies for the screen's tests.

Every test of the screen runs on figures written out here, so an
expected value in a test can be checked by reading this file and doing
the arithmetic. Nothing touches the network.
"""

from __future__ import annotations

from datetime import date, timedelta

from asset_screener.store import CompanyRow, FactRow, Store

TODAY = date(2026, 3, 1)


def fact(metric, tag, end, value, start="", filed=None, accn=None, form="10-K"):
    filed = filed or (date.fromisoformat(end) + timedelta(days=45)).isoformat()
    return FactRow(
        metric=metric, tag=tag, start=start, end=end, value=float(value),
        filed=filed, accn=accn or f"acc-{filed}", form=form,
    )


def year_fact(metric, tag, year, value, **kwargs):
    """A calendar-year duration fact."""
    return fact(metric, tag, f"{year}-12-31", value, start=f"{year}-01-01", **kwargs)


def balance(metric, tag, year, value, **kwargs):
    return fact(metric, tag, f"{year}-12-31", value, **kwargs)


# One company's figures for one year, scaled. Chosen so the ratios are
# round numbers: a 40% gross margin, a 20% operating margin, and so on.
def year_of_facts(year: int, scale: float = 1.0, shares: float = 100.0) -> list[FactRow]:
    s = scale
    return [
        year_fact("revenue", "Revenues", year, 1000 * s),
        year_fact("cogs", "CostOfRevenue", year, 600 * s),
        year_fact("operating_income", "OperatingIncomeLoss", year, 200 * s),
        year_fact("pretax_income",
                  "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                  year, 190 * s),
        year_fact("income_tax", "IncomeTaxExpenseBenefit", year, 38 * s),
        year_fact("net_income", "NetIncomeLoss", year, 152 * s),
        year_fact("interest_expense", "InterestExpense", year, 10 * s),
        year_fact("operating_cash_flow", "NetCashProvidedByUsedInOperatingActivities", year, 220 * s),
        year_fact("capex", "PaymentsToAcquirePropertyPlantAndEquipment", year, 60 * s),
        year_fact("depreciation_amortization", "DepreciationDepletionAndAmortization", year, 50 * s),
        year_fact("shares_diluted", "WeightedAverageNumberOfDilutedSharesOutstanding", year, shares),
        year_fact("eps_diluted", "EarningsPerShareDiluted", year, 152 * s / shares),
        balance("total_assets", "Assets", year, 2000 * s),
        balance("current_assets", "AssetsCurrent", year, 800 * s),
        balance("current_liabilities", "LiabilitiesCurrent", year, 400 * s),
        balance("total_liabilities", "Liabilities", year, 1000 * s),
        balance("total_equity", "StockholdersEquity", year, 1000 * s),
        balance("cash", "CashAndCashEquivalentsAtCarryingValue", year, 100 * s),
        balance("receivables", "AccountsReceivableNetCurrent", year, 100 * s),
        balance("inventory", "InventoryNet", year, 120 * s),
        balance("payables", "AccountsPayableCurrent", year, 90 * s),
        balance("retained_earnings", "RetainedEarningsAccumulatedDeficit", year, 500 * s),
        balance("debt_long_incl_current", "LongTermDebt", year, 300 * s),
    ]


def growing_company(growth: float = 0.10, years: int = 7, last: int = 2025,
                    shares: float = 100.0) -> list[FactRow]:
    """`years` fiscal years ending in `last`, each `growth` above the one before."""
    rows: list[FactRow] = []
    for back in range(years):
        year = last - back
        rows.extend(year_of_facts(year, scale=(1 + growth) ** -back, shares=shares))
    return rows


def store_with(companies: dict[str, dict]) -> Store:
    """An in-memory store. Each value: facts, and optionally price, model,
    sector, cik, filings."""
    store = Store(":memory:")
    for index, (ticker, spec) in enumerate(companies.items(), 1):
        cik = spec.get("cik", index)
        store.upsert_company(CompanyRow(
            cik=cik, ticker=ticker, name=spec.get("name", f"{ticker} Corp"),
            sic=spec.get("sic", "3571"),
            statement_model=spec.get("model", "standard"),
            sector=spec.get("sector", "Technology"),
            fiscal_year_end=spec.get("fye", "1231"),
        ))
        store.replace_facts(cik, spec.get("facts", []))
        store.replace_filings(cik, spec.get("filings", []))
        store.set_meta(f"filings_from:{cik}", spec.get("filings_from", "2015-01-01"))
        if "price" in spec:
            store.set_quote(ticker, spec["price"], "2026-02-27", "test")
    return store
