"""Daily prices from Yahoo Finance (yfinance), with basic data-quality checks."""
import math

import pandas as pd


def clean_prices(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Drop bad rows and report what was dropped. Expects yfinance history() columns."""
    issues = {}
    df = df.copy()
    if "Adj Close" not in df.columns:
        df["Adj Close"] = df["Close"]

    n0 = len(df)
    df = df.dropna(subset=["Close", "Adj Close"])
    issues["missing_close"] = n0 - len(df)

    bad = (df[["Open", "High", "Low", "Close", "Adj Close"]] <= 0).any(axis=1)
    issues["non_positive_price"] = int(bad.sum())
    df = df[~bad]

    bad = df["High"] < df["Low"]
    issues["high_below_low"] = int(bad.sum())
    df = df[~bad]

    df = df[~df.index.duplicated(keep="last")]
    return df, issues


def _num(x):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else float(x)


def load_prices(conn, tickers: list[str], period: str = "2y") -> None:
    import yfinance as yf

    with conn.cursor() as cur:
        for t in tickers:
            raw = yf.Ticker(t).history(period=period, auto_adjust=False, actions=False)
            if raw.empty:
                print(f"  ! {t}: no price data returned")
                continue
            df, issues = clean_prices(raw)
            rows = [(t, idx.date(), _num(r["Open"]), _num(r["High"]), _num(r["Low"]),
                     _num(r["Close"]), _num(r["Adj Close"]),
                     None if pd.isna(r["Volume"]) else int(r["Volume"]))
                    for idx, r in df.iterrows()]
            cur.executemany(
                """INSERT INTO daily_prices (ticker, trade_date, open, high, low, close, adj_close, volume)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (ticker, trade_date) DO UPDATE SET
                     open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
                     close = EXCLUDED.close, adj_close = EXCLUDED.adj_close, volume = EXCLUDED.volume""",
                rows)
            dropped = {k: v for k, v in issues.items() if v}
            print(f"  prices {t}: {len(rows)} rows" + (f", dropped {dropped}" if dropped else ""))
    conn.commit()
