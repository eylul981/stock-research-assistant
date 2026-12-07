-- Ready-made metrics the chatbot can query instead of writing complex window SQL.
-- All price metrics use adj_close (split and dividend adjusted).

-- Daily metrics: return, moving averages, rolling volatility, drawdown --------
CREATE OR REPLACE VIEW v_daily_metrics AS
WITH r AS (
    SELECT ticker, trade_date, adj_close, volume,
           adj_close / NULLIF(LAG(adj_close) OVER (PARTITION BY ticker ORDER BY trade_date), 0) - 1 AS daily_return
    FROM daily_prices
)
SELECT
    ticker,
    trade_date,
    adj_close,
    volume,
    daily_return,
    CASE WHEN COUNT(*) OVER w50 = 50
         THEN AVG(adj_close) OVER w50 END                       AS ma_50,
    CASE WHEN COUNT(*) OVER w200 = 200
         THEN AVG(adj_close) OVER w200 END                      AS ma_200,
    CASE WHEN COUNT(daily_return) OVER w30 = 30
         THEN STDDEV_SAMP(daily_return) OVER w30 * SQRT(252) END AS volatility_30d_annualized,
    adj_close / NULLIF(MAX(adj_close) OVER w252, 0) - 1         AS drawdown_from_52w_high
FROM r
WINDOW
    w30  AS (PARTITION BY ticker ORDER BY trade_date ROWS BETWEEN 29  PRECEDING AND CURRENT ROW),
    w50  AS (PARTITION BY ticker ORDER BY trade_date ROWS BETWEEN 49  PRECEDING AND CURRENT ROW),
    w200 AS (PARTITION BY ticker ORDER BY trade_date ROWS BETWEEN 199 PRECEDING AND CURRENT ROW),
    w252 AS (PARTITION BY ticker ORDER BY trade_date ROWS BETWEEN 251 PRECEDING AND CURRENT ROW);

COMMENT ON VIEW v_daily_metrics IS
  'Per ticker per day: daily_return (decimal, 0.02 = 2%), ma_50, ma_200, volatility_30d_annualized (decimal), drawdown_from_52w_high (decimal, negative).';

-- Period returns as of the latest trading day ------------------------------
CREATE OR REPLACE VIEW v_period_returns AS
WITH latest AS (
    SELECT ticker, MAX(trade_date) AS as_of_date FROM daily_prices GROUP BY ticker
),
base AS (
    SELECT l.ticker, l.as_of_date,
           (SELECT adj_close FROM daily_prices p WHERE p.ticker = l.ticker AND p.trade_date = l.as_of_date) AS last_price,
           (SELECT adj_close FROM daily_prices p WHERE p.ticker = l.ticker AND p.trade_date <= l.as_of_date - INTERVAL '1 month'
             ORDER BY trade_date DESC LIMIT 1) AS price_1m,
           (SELECT adj_close FROM daily_prices p WHERE p.ticker = l.ticker AND p.trade_date <= l.as_of_date - INTERVAL '3 months'
             ORDER BY trade_date DESC LIMIT 1) AS price_3m,
           (SELECT adj_close FROM daily_prices p WHERE p.ticker = l.ticker AND p.trade_date <= l.as_of_date - INTERVAL '6 months'
             ORDER BY trade_date DESC LIMIT 1) AS price_6m,
           (SELECT adj_close FROM daily_prices p WHERE p.ticker = l.ticker AND p.trade_date <= l.as_of_date - INTERVAL '1 year'
             ORDER BY trade_date DESC LIMIT 1) AS price_1y,
           (SELECT adj_close FROM daily_prices p WHERE p.ticker = l.ticker AND p.trade_date < date_trunc('year', l.as_of_date)
             ORDER BY trade_date DESC LIMIT 1) AS price_prev_year_end
    FROM latest l
)
SELECT ticker, as_of_date, last_price,
       last_price / NULLIF(price_1m, 0) - 1            AS return_1m,
       last_price / NULLIF(price_3m, 0) - 1            AS return_3m,
       last_price / NULLIF(price_6m, 0) - 1            AS return_6m,
       last_price / NULLIF(price_1y, 0) - 1            AS return_1y,
       last_price / NULLIF(price_prev_year_end, 0) - 1 AS return_ytd
FROM base;

COMMENT ON VIEW v_period_returns IS
  'One row per ticker: price returns over 1m, 3m, 6m, 1y and year-to-date as of the latest trading day. Decimals (0.15 = 15%).';

-- Risk summary over the last 252 trading days (about 1 year) ----------------
CREATE OR REPLACE VIEW v_risk_summary AS
WITH last_year AS (
    SELECT ticker, trade_date, adj_close, daily_return
    FROM (
        SELECT ticker, trade_date, adj_close,
               adj_close / NULLIF(LAG(adj_close) OVER (PARTITION BY ticker ORDER BY trade_date), 0) - 1 AS daily_return,
               ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY trade_date DESC) AS rn
        FROM daily_prices
    ) x
    WHERE rn <= 252
),
dd AS (
    SELECT ticker, daily_return,
           adj_close / MAX(adj_close) OVER (PARTITION BY ticker ORDER BY trade_date) - 1 AS drawdown
    FROM last_year
)
SELECT ticker,
       STDDEV_SAMP(daily_return) * SQRT(252) AS annualized_volatility_1y,
       MIN(drawdown)                         AS max_drawdown_1y,
       MIN(daily_return)                     AS worst_day_return_1y,
       MAX(daily_return)                     AS best_day_return_1y,
       COUNT(*)                              AS trading_days
FROM dd
GROUP BY ticker;

COMMENT ON VIEW v_risk_summary IS
  'One row per ticker, last ~1 year: annualized volatility, max drawdown (negative decimal), worst and best single-day returns.';

-- Quarterly income statement with margins and growth ------------------------
CREATE OR REPLACE VIEW v_quarterly_financials AS
WITH q AS (
    SELECT ticker, calendar_year, calendar_quarter,
           MAX(period_end)                                         AS period_end,
           MAX(value) FILTER (WHERE metric = 'revenue')            AS revenue,
           MAX(value) FILTER (WHERE metric = 'gross_profit')       AS gross_profit,
           MAX(value) FILTER (WHERE metric = 'operating_income')   AS operating_income,
           MAX(value) FILTER (WHERE metric = 'net_income')         AS net_income,
           MAX(value) FILTER (WHERE metric = 'eps_diluted')        AS eps_diluted
    FROM financials
    WHERE period_type = 'quarter'
    GROUP BY ticker, calendar_year, calendar_quarter
)
SELECT q.ticker, q.calendar_year, q.calendar_quarter, q.period_end,
       q.revenue, q.gross_profit, q.operating_income, q.net_income, q.eps_diluted,
       q.gross_profit     / NULLIF(q.revenue, 0)      AS gross_margin,
       q.operating_income / NULLIF(q.revenue, 0)      AS operating_margin,
       q.net_income       / NULLIF(q.revenue, 0)      AS net_margin,
       q.revenue          / NULLIF(prev_y.revenue, 0) - 1 AS revenue_growth_yoy,
       q.net_income       / NULLIF(prev_y.net_income, 0) - 1 AS net_income_growth_yoy
FROM q
LEFT JOIN q prev_y
       ON prev_y.ticker = q.ticker
      AND prev_y.calendar_year = q.calendar_year - 1
      AND prev_y.calendar_quarter = q.calendar_quarter;

COMMENT ON VIEW v_quarterly_financials IS
  'Quarterly income statement per ticker (USD). Quarters are calendar quarters. Margins and growth are decimals. revenue_growth_yoy compares with the same quarter a year earlier.';

-- Annual income statement --------------------------------------------------
CREATE OR REPLACE VIEW v_annual_financials AS
WITH a AS (
    SELECT ticker, calendar_year,
           MAX(period_end)                                         AS period_end,
           MAX(value) FILTER (WHERE metric = 'revenue')            AS revenue,
           MAX(value) FILTER (WHERE metric = 'gross_profit')       AS gross_profit,
           MAX(value) FILTER (WHERE metric = 'operating_income')   AS operating_income,
           MAX(value) FILTER (WHERE metric = 'net_income')         AS net_income,
           MAX(value) FILTER (WHERE metric = 'eps_diluted')        AS eps_diluted
    FROM financials
    WHERE period_type = 'annual'
    GROUP BY ticker, calendar_year
)
SELECT a.*,
       a.gross_profit / NULLIF(a.revenue, 0)      AS gross_margin,
       a.net_income   / NULLIF(a.revenue, 0)      AS net_margin,
       a.revenue      / NULLIF(p.revenue, 0) - 1  AS revenue_growth_yoy
FROM a
LEFT JOIN a p ON p.ticker = a.ticker AND p.calendar_year = a.calendar_year - 1;

COMMENT ON VIEW v_annual_financials IS
  'Annual income statement per ticker (USD). calendar_year is the calendar year the fiscal year mostly falls in.';

-- Balance sheet snapshots --------------------------------------------------
CREATE OR REPLACE VIEW v_balance_sheet AS
SELECT ticker, calendar_year, calendar_quarter,
       MAX(period_end)                                            AS period_end,
       MAX(value) FILTER (WHERE metric = 'total_assets')          AS total_assets,
       MAX(value) FILTER (WHERE metric = 'total_liabilities')     AS total_liabilities,
       MAX(value) FILTER (WHERE metric = 'stockholders_equity')   AS stockholders_equity,
       MAX(value) FILTER (WHERE metric = 'cash')                  AS cash,
       MAX(value) FILTER (WHERE metric = 'long_term_debt')        AS long_term_debt
FROM financials
WHERE period_type = 'instant'
GROUP BY ticker, calendar_year, calendar_quarter;

COMMENT ON VIEW v_balance_sheet IS 'Balance sheet values at the end of each calendar quarter (USD).';
