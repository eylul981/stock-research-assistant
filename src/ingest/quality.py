"""Data-quality report printed after every load. Each check returns rows that look wrong."""

CHECKS = {
    "companies without prices":
        "SELECT c.ticker FROM companies c LEFT JOIN daily_prices p USING (ticker) "
        "GROUP BY c.ticker HAVING COUNT(p.ticker) = 0",
    "stale prices (latest older than 7 days)":
        "SELECT ticker, MAX(trade_date) FROM daily_prices GROUP BY ticker "
        "HAVING MAX(trade_date) < CURRENT_DATE - 7",
    "suspicious daily moves (> 40%)":
        "SELECT ticker, trade_date, ROUND(daily_return * 100, 1) AS pct FROM v_daily_metrics "
        "WHERE ABS(daily_return) > 0.4",
    "companies without quarterly revenue":
        "SELECT c.ticker FROM companies c WHERE NOT EXISTS (SELECT 1 FROM financials f "
        "WHERE f.ticker = c.ticker AND f.metric = 'revenue' AND f.period_type = 'quarter')",
    "negative revenue":
        "SELECT ticker, period_type, period_end, value FROM financials WHERE metric = 'revenue' AND value < 0",
}

COUNTS = """
SELECT 'companies', COUNT(*) FROM companies UNION ALL
SELECT 'daily_prices', COUNT(*) FROM daily_prices UNION ALL
SELECT 'financials', COUNT(*) FROM financials UNION ALL
SELECT 'financials (derived Q4)', COUNT(*) FROM financials WHERE is_derived
"""


def run_quality_report(conn) -> int:
    """Prints counts and failed checks. Returns the number of failed checks."""
    failed = 0
    with conn.cursor() as cur:
        print("\n=== Row counts ===")
        cur.execute(COUNTS)
        for name, n in cur.fetchall():
            print(f"  {name:<26} {n:>8}")
        print("\n=== Data quality checks ===")
        for name, sql in CHECKS.items():
            cur.execute(sql)
            bad = cur.fetchall()
            if bad:
                failed += 1
                print(f"  WARN  {name}: {bad[:5]}{' ...' if len(bad) > 5 else ''}")
            else:
                print(f"  OK    {name}")
    return failed
