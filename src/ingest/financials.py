"""Financial metrics from SEC XBRL company facts.

SEC assigns a 'frame' to the fact that best represents a calendar period:
  CY2024    -> annual duration
  CY2024Q2  -> quarterly duration
  CY2024Q2I -> instant (balance sheet) at quarter end
Using frames gives one clean, de-duplicated value per period.

Companies usually don't report the 4th fiscal quarter on its own (it is inside the 10-K),
so it is derived as annual - (other three quarters) and flagged is_derived = TRUE.
"""
import re
from datetime import date, timedelta

from src import sec_client

# metric -> (XBRL tags in priority order, unit, kind)
METRICS = {
    "revenue": (["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
                 "RevenueFromContractWithCustomerIncludingAssessedTax", "RevenuesNetOfInterestExpense"], "USD", "duration"),
    "gross_profit": (["GrossProfit"], "USD", "duration"),
    "operating_income": (["OperatingIncomeLoss"], "USD", "duration"),
    "net_income": (["NetIncomeLoss"], "USD", "duration"),
    "eps_diluted": (["EarningsPerShareDiluted"], "USD/shares", "duration"),
    "total_assets": (["Assets"], "USD", "instant"),
    "total_liabilities": (["Liabilities"], "USD", "instant"),
    "stockholders_equity": (["StockholdersEquity",
                             "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"], "USD", "instant"),
    "cash": (["CashAndCashEquivalentsAtCarryingValue"], "USD", "instant"),
    "long_term_debt": (["LongTermDebtNoncurrent", "LongTermDebt"], "USD", "instant"),
}
NOT_ADDITIVE = {"eps_diluted"}  # can't derive Q4 EPS by subtraction

_FRAME = re.compile(r"^CY(\d{4})(?:Q([1-4]))?(I)?$")


def _d(s):
    return date.fromisoformat(s) if s else None


def parse_company_facts(facts: dict, min_year: int = 2018) -> list[dict]:
    """Turn a companyfacts JSON into a list of clean metric rows (pure function, unit-tested)."""
    gaap = facts.get("facts", {}).get("us-gaap", {})
    rows = []
    for metric, (tags, unit, kind) in METRICS.items():
        seen = {}  # (period_type, year, quarter) -> row ; first tag in priority order wins
        for tag in tags:
            for f in gaap.get(tag, {}).get("units", {}).get(unit, []):
                m = _FRAME.match(f.get("frame", ""))
                if not m:
                    continue
                year, q, inst = int(m.group(1)), m.group(2), m.group(3)
                if year < min_year:
                    continue
                if kind == "instant":
                    if not inst:
                        continue
                    ptype = "instant"
                else:
                    if inst:
                        continue
                    ptype = "quarter" if q else "annual"
                key = (ptype, year, int(q) if q else None)
                if key in seen:
                    continue
                seen[key] = {
                    "metric": metric, "period_type": ptype, "calendar_year": year,
                    "calendar_quarter": int(q) if q else None,
                    "period_start": _d(f.get("start")), "period_end": _d(f["end"]),
                    "value": f["val"], "unit": unit, "source_tag": tag,
                    "form": f.get("form"), "filed": _d(f.get("filed")), "is_derived": False,
                }
        metric_rows = list(seen.values())
        if kind == "duration" and metric not in NOT_ADDITIVE:
            metric_rows += derive_missing_quarters(metric_rows)
        rows += metric_rows
    return rows


def derive_missing_quarters(rows: list[dict]) -> list[dict]:
    """If an annual period contains exactly 3 reported quarters, derive the 4th (the last one)."""
    quarters = [r for r in rows if r["period_type"] == "quarter"]
    existing = {(r["calendar_year"], r["calendar_quarter"]) for r in quarters}
    derived = []
    for a in (r for r in rows if r["period_type"] == "annual"):
        if not a["period_start"]:
            continue
        inside = [q for q in quarters
                  if q["period_start"] and q["period_start"] >= a["period_start"] - timedelta(days=7)
                  and q["period_end"] <= a["period_end"] + timedelta(days=7)]
        if len(inside) != 3:
            continue
        last_end = max(q["period_end"] for q in inside)
        if (a["period_end"] - last_end).days < 60:  # missing quarter isn't the last one; skip
            continue
        start = last_end + timedelta(days=1)
        mid = start + (a["period_end"] - start) / 2
        cy, cq = mid.year, (mid.month - 1) // 3 + 1
        if (cy, cq) in existing:
            continue
        derived.append({
            **a, "period_type": "quarter", "calendar_year": cy, "calendar_quarter": cq,
            "period_start": start, "value": a["value"] - sum(q["value"] for q in inside),
            "is_derived": True,
        })
        existing.add((cy, cq))
    return derived


def load_financials(conn, companies: dict) -> None:
    with conn.cursor() as cur:
        for ticker, cik in companies.items():
            rows = parse_company_facts(sec_client.company_facts(cik))
            cur.executemany(
                """INSERT INTO financials (ticker, metric, period_type, calendar_year, calendar_quarter,
                       period_start, period_end, value, unit, source_tag, form, filed, is_derived)
                   VALUES (%(ticker)s, %(metric)s, %(period_type)s, %(calendar_year)s, %(calendar_quarter)s,
                       %(period_start)s, %(period_end)s, %(value)s, %(unit)s, %(source_tag)s, %(form)s,
                       %(filed)s, %(is_derived)s)
                   ON CONFLICT (ticker, metric, period_type, period_end) DO UPDATE SET
                       value = EXCLUDED.value, calendar_year = EXCLUDED.calendar_year,
                       calendar_quarter = EXCLUDED.calendar_quarter, source_tag = EXCLUDED.source_tag,
                       form = EXCLUDED.form, filed = EXCLUDED.filed, is_derived = EXCLUDED.is_derived""",
                [{**r, "ticker": ticker} for r in rows])
            n_derived = sum(r["is_derived"] for r in rows)
            print(f"  financials {ticker}: {len(rows)} rows ({n_derived} derived Q4 values)")
    conn.commit()
