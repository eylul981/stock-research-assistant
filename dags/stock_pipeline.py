"""Daily refresh of the stock database.

    load_companies ──┬──> load_prices ──────┬──> quality_checks
                     └──> load_financials ──┘

Runs on weekdays at 6 pm Toronto time, after the US market closes. It reuses the same functions
as `python -m src.ingest.run_all`, so the pipeline logic lives in one place.
Loads are idempotent (upserts), so retries and reruns are safe.
"""
from datetime import timedelta

import pendulum
from airflow.sdk import dag, task


@dag(
    dag_id="stock_daily_refresh",
    schedule="0 18 * * 1-5",
    start_date=pendulum.datetime(2026, 12, 1, tz="America/Toronto"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["stocks"],
    doc_md=__doc__,
)
def stock_daily_refresh():
    # Imports are inside the tasks so the scheduler can parse this file quickly.

    @task
    def load_companies() -> dict:
        """Ticker -> CIK for the companies in TICKERS. Other tables depend on this one."""
        from src import config
        from src.db import admin_conn
        from src.ingest.companies import load_companies as load
        with admin_conn() as conn:
            return load(conn, config.TICKERS)

    @task
    def load_prices(companies: dict):
        """Last 5 trading days is enough for a daily run: upserts fix any revised prices."""
        from src.db import admin_conn
        from src.ingest.prices import load_prices as load
        with admin_conn() as conn:
            load(conn, list(companies), period="5d")

    @task
    def load_financials(companies: dict):
        from src.db import admin_conn
        from src.ingest.financials import load_financials as load
        with admin_conn() as conn:
            load(conn, companies)

    @task(retries=0)  # retrying can't fix bad data, so fail straight away
    def quality_checks():
        """Fails the run if any check finds a problem, so it shows up red in the Airflow UI."""
        from src.db import admin_conn
        from src.ingest.quality import run_quality_report
        with admin_conn() as conn:
            failed = run_quality_report(conn)
        if failed:
            raise ValueError(f"{failed} data quality check(s) failed. See the log above for details.")

    companies = load_companies()
    [load_prices(companies), load_financials(companies)] >> quality_checks()


stock_daily_refresh()
