"""Load everything: python -m src.ingest.run_all [--tickers AAPL,MSFT] [--skip-prices]"""
import argparse
import time

from src import config
from src.db import admin_conn
from src.ingest.companies import load_companies
from src.ingest.financials import load_financials
from src.ingest.prices import load_prices
from src.ingest.quality import run_quality_report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", help="Comma separated, overrides TICKERS in .env")
    ap.add_argument("--period", default="2y", help="Price history length for yfinance (default 2y)")
    ap.add_argument("--skip-prices", action="store_true")
    ap.add_argument("--skip-financials", action="store_true")
    args = ap.parse_args()

    tickers = [t.strip().upper() for t in args.tickers.split(",")] if args.tickers else config.TICKERS
    t0 = time.time()
    with admin_conn() as conn:
        print("1/3 Companies")
        companies = load_companies(conn, tickers)
        if not args.skip_prices:
            print("2/3 Prices")
            load_prices(conn, list(companies), args.period)
        if not args.skip_financials:
            print("3/3 Financials")
            load_financials(conn, companies)
        run_quality_report(conn)
    print(f"\nDone in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
