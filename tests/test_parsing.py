import pandas as pd

from src.ingest.financials import parse_company_facts
from src.ingest.prices import clean_prices


def _fact(val, start, end, frame, form="10-Q"):
    return {"val": val, "start": start, "end": end, "frame": frame, "form": form, "filed": end}


def test_fiscal_year_q4_is_derived():
    # Apple-style fiscal year Oct 2022 - Sep 2023: Jul-Sep quarter is only inside the 10-K
    facts = {"facts": {"us-gaap": {"RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [
        _fact(117, "2022-09-25", "2022-12-31", "CY2022Q4"),
        _fact(95, "2023-01-01", "2023-04-01", "CY2023Q1"),
        _fact(82, "2023-04-02", "2023-07-01", "CY2023Q2"),
        _fact(383, "2022-09-25", "2023-09-30", "CY2023", "10-K"),
        _fact(999, "2022-09-25", "2023-04-01", ""),  # 6-month YTD value, no frame -> ignored
    ]}}}}}
    rows = parse_company_facts(facts)
    derived = [r for r in rows if r["is_derived"]]
    assert len(derived) == 1
    q4 = derived[0]
    assert q4["value"] == 383 - 117 - 95 - 82
    assert (q4["calendar_year"], q4["calendar_quarter"]) == (2023, 3)
    assert q4["period_type"] == "quarter"
    assert not any(r["value"] == 999 for r in rows)


def test_tag_priority_and_instant():
    facts = {"facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [_fact(10, "2024-01-01", "2024-03-31", "CY2024Q1"),
                                       _fact(11, "2024-04-01", "2024-06-30", "CY2024Q2")]}},
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [
            _fact(12, "2024-01-01", "2024-03-31", "CY2024Q1")]}},
        "Assets": {"units": {"USD": [{"val": 500, "end": "2024-03-31", "frame": "CY2024Q1I"}]}},
    }}}
    rows = {(r["metric"], r["calendar_quarter"]): r for r in parse_company_facts(facts)}
    assert rows[("revenue", 1)]["value"] == 12        # priority tag wins
    assert rows[("revenue", 2)]["value"] == 11        # fallback tag fills the gap
    assert rows[("total_assets", 1)]["period_type"] == "instant"


def test_clean_prices_drops_bad_rows():
    df = pd.DataFrame({
        "Open": [10, 10, -1, 10], "High": [11, 9, 11, 11], "Low": [9, 10, 9, 9],
        "Close": [10, 10, 10, None], "Adj Close": [10, 10, 10, None], "Volume": [1, 1, 1, 1],
    }, index=pd.date_range("2024-01-01", periods=4))
    clean, issues = clean_prices(df)
    assert len(clean) == 1
    assert issues == {"missing_close": 1, "non_positive_price": 1, "high_below_low": 1}
