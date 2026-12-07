"""run_sql tool: validates model-written SQL, then runs it as the read-only user with a row limit."""
import re
from datetime import date, datetime
from decimal import Decimal

from src.db import readonly_conn

# What the model needs to know to write correct SQL. Curated by hand: clearer than raw DDL.
SCHEMA_DOC = """
PostgreSQL database. Prefer the views (v_*): they already compute the common metrics.
All ratios, returns and margins are DECIMALS (0.15 = 15%). Money is USD.

TABLES
- companies(ticker, cik, name, industry)
- daily_prices(ticker, trade_date, open, high, low, close, adj_close, volume)
    ~2 years of trading days. Use adj_close for performance.
- financials(ticker, metric, period_type, calendar_year, calendar_quarter, period_start, period_end,
             value, unit, source_tag, form, filed, is_derived)
    Long format. metric in: revenue, gross_profit, operating_income, net_income, eps_diluted,
    total_assets, total_liabilities, stockholders_equity, cash, long_term_debt.
    period_type in: quarter, annual, instant. Usually use the v_*_financials views instead.

VIEWS
- v_period_returns(ticker, as_of_date, last_price, return_1m, return_3m, return_6m, return_1y, return_ytd)
- v_daily_metrics(ticker, trade_date, adj_close, volume, daily_return, ma_50, ma_200,
                  volatility_30d_annualized, drawdown_from_52w_high)
- v_risk_summary(ticker, annualized_volatility_1y, max_drawdown_1y, worst_day_return_1y,
                 best_day_return_1y, trading_days)
- v_quarterly_financials(ticker, calendar_year, calendar_quarter, period_end, revenue, gross_profit,
                         operating_income, net_income, eps_diluted, gross_margin, operating_margin,
                         net_margin, revenue_growth_yoy, net_income_growth_yoy)
    Calendar quarters (not fiscal). Banks (JPM) have no gross_profit.
- v_annual_financials(ticker, calendar_year, period_end, revenue, gross_profit, operating_income,
                      net_income, eps_diluted, gross_margin, net_margin, revenue_growth_yoy)
- v_balance_sheet(ticker, calendar_year, calendar_quarter, period_end, total_assets,
                  total_liabilities, stockholders_equity, cash, long_term_debt)

Tickers: AAPL, MSFT, NVDA, GOOGL, AMZN, META, TSLA, JPM, V, NFLX.
""".strip()

MAX_ROWS = 200          # results the model reads
CHART_MAX_ROWS = 2000   # charts only go to the screen, so they can use more rows
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|merge|drop|alter|create|truncate|grant|revoke|copy|vacuum|analyze|"
    r"call|do|execute|prepare|listen|notify|set|reset|lock|comment|security|pg_sleep|pg_read_file|"
    r"pg_terminate_backend|dblink)\b", re.IGNORECASE)


def _strip_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    return re.sub(r"--[^\n]*", " ", sql)


def validate_sql(sql: str) -> str | None:
    """Return an error message if the SQL is not a single read-only query, else None."""
    clean = _strip_comments(sql).strip().rstrip(";").strip()
    if not clean:
        return "Empty query."
    if ";" in clean:
        return "Only one statement is allowed."
    if not re.match(r"^(select|with)\b", clean, re.IGNORECASE):
        return "Only SELECT queries (optionally starting with WITH) are allowed."
    no_strings = re.sub(r"'(?:[^']|'')*'", "''", clean)  # don't flag words inside string literals
    m = _FORBIDDEN.search(no_strings)
    if m:
        return f"Keyword not allowed: {m.group(0).upper()}."
    return None


def _jsonable(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def run_sql(sql: str, conn_factory=readonly_conn, max_rows: int = MAX_ROWS) -> dict:
    """Returns {columns, rows, row_count, truncated} or {error}. Errors go back to the model so it can fix the query."""
    err = validate_sql(sql)
    if err:
        return {"error": f"Query blocked: {err}"}
    clean = _strip_comments(sql).strip().rstrip(";")
    try:
        with conn_factory() as conn, conn.cursor() as cur:
            cur.execute(f"SELECT * FROM ({clean}) AS q LIMIT {max_rows + 1}")
            columns = [d.name for d in cur.description]
            rows = [[_jsonable(v) for v in r] for r in cur.fetchall()]
    except Exception as e:  # syntax errors, unknown columns, timeouts
        return {"error": f"{type(e).__name__}: {str(e).strip().splitlines()[0]}"}
    truncated = len(rows) > max_rows
    rows = rows[:max_rows]
    return {"columns": columns, "rows": rows, "row_count": len(rows), "truncated": truncated}
