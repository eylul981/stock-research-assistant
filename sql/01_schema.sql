-- Companies -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS companies (
    ticker      TEXT PRIMARY KEY,
    cik         TEXT NOT NULL,          -- 10-digit, zero padded
    name        TEXT NOT NULL,
    industry    TEXT                    -- SEC SIC description
);
COMMENT ON TABLE companies IS 'One row per company. ticker is the join key for every other table.';

-- Daily prices ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_prices (
    ticker      TEXT    NOT NULL REFERENCES companies(ticker),
    trade_date  DATE    NOT NULL,
    open        NUMERIC(14,4),
    high        NUMERIC(14,4),
    low         NUMERIC(14,4),
    close       NUMERIC(14,4),
    adj_close   NUMERIC(14,4),          -- adjusted for splits and dividends; use for returns
    volume      BIGINT,
    PRIMARY KEY (ticker, trade_date)
);
COMMENT ON TABLE daily_prices IS 'Daily OHLCV prices in USD. Use adj_close for any return or performance calculation.';

-- Financials (long format, from SEC XBRL company facts) -----------------
CREATE TABLE IF NOT EXISTS financials (
    ticker            TEXT    NOT NULL REFERENCES companies(ticker),
    metric            TEXT    NOT NULL,   -- revenue, net_income, gross_profit, operating_income, eps_diluted, total_assets, ...
    period_type       TEXT    NOT NULL CHECK (period_type IN ('quarter','annual','instant')),
    calendar_year     INT     NOT NULL,
    calendar_quarter  INT,                -- 1-4 for quarter/instant, NULL for annual
    period_start      DATE,
    period_end        DATE    NOT NULL,
    value             NUMERIC(24,4) NOT NULL,
    unit              TEXT,               -- USD, USD/shares
    source_tag        TEXT,               -- original XBRL tag
    form              TEXT,               -- 10-K / 10-Q
    filed             DATE,
    is_derived        BOOLEAN NOT NULL DEFAULT FALSE,  -- TRUE when Q4 = annual - (Q1+Q2+Q3)
    PRIMARY KEY (ticker, metric, period_type, period_end)
);
COMMENT ON TABLE financials IS 'Reported financial metrics. Periods are aligned to calendar quarters by SEC (frames), not company fiscal years.';
