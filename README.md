# Stock Research Assistant

A text-to-SQL chatbot that answers questions about 10 large US public companies from real data.
Ask *"Which stock had the best return over the last year?"* and an LLM writes the SQL, my code
validates and runs it against PostgreSQL, and the LLM answers from the result.
It does **not** predict prices or give investment advice.

## Architecture

```
 Yahoo Finance ─┐   Python ETL                                   ┌──────────────┐
 (prices)       ├─► clean, derive Q4, ──► PostgreSQL ◄── run_sql ─┤  LLM agent   │◄──► Streamlit chat
 SEC EDGAR    ──┘   quality checks        tables + views          │ (Claude API) │
 (financials)                                                     └──────────────┘
```

Two independent flows meet in PostgreSQL:
1. **Data pipeline** (scheduled daily with Airflow): extract from APIs, clean and transform, load.
2. **Question flow** (every question): the agent turns the question into SQL, reads the result, answers.

## Data

| Table / view | What it holds |
|---|---|
| `companies` | ticker, CIK, name, industry |
| `daily_prices` | 2 years of daily OHLCV, split/dividend-adjusted close |
| `financials` | Revenue, gross profit, operating income, net income, EPS, balance-sheet items from SEC XBRL, aligned to calendar quarters |
| `v_period_returns` | 1m / 3m / 6m / 1y / YTD returns per ticker |
| `v_daily_metrics` | Daily return, 50/200-day moving averages, 30-day volatility, drawdown from 52-week high |
| `v_risk_summary` | 1-year volatility, max drawdown, best and worst day |
| `v_quarterly_financials`, `v_annual_financials` | Income statement with margins and year-over-year growth |
| `v_balance_sheet` | Assets, liabilities, equity, cash, long-term debt per quarter |

### Data engineering details
- **Q4 derivation:** companies don't report the 4th fiscal quarter on its own. It is derived as
  annual − (Q1+Q2+Q3) and flagged `is_derived = TRUE` (not for EPS, which isn't additive).
- **Tag mapping:** companies use different XBRL tags for the same metric (banks report revenue as
  `RevenuesNetOfInterestExpense`). A priority list maps them to one `revenue` metric.
- **De-duplication:** SEC "frames" pick one value per calendar period, so repeated values don't double count.
- **Idempotent loads:** every insert is an upsert, so the pipeline can be rerun safely.
- **Data-quality checks** after every run: missing or stale prices, >40% daily moves, missing or
  negative revenue. (These caught the bank revenue tag issue.)
- **API etiquette:** SEC User-Agent header, 10 requests/second limit, retries with exponential backoff.

## How the assistant answers
An LLM agent with two tools, looping until it can answer (max 8 tool calls):
- **`run_sql`**: the model writes SQL from a curated description of the schema (clear names like
  `return_1y`, units, hints). Database errors go back to the model so it can fix its own query.
- **`make_chart`**: runs a query and draws a line or bar chart in the UI.

**Safety, in layers:**
1. Every query is validated in Python: a single `SELECT`/`WITH` only, write and admin keywords blocked.
2. It runs as a read-only database user with a 5 s timeout, wrapped in a 200-row limit.
3. The system prompt requires every number to come from a query, and rules out investment advice.
4. The UI shows the exact SQL and result behind every answer.

## Setup

Requires Docker and Python 3.11+.

```bash
cp .env.example .env          # set SEC_USER_AGENT (name + email, SEC requires it) and ANTHROPIC_API_KEY
docker compose up -d          # PostgreSQL; schema, views and read-only user are created automatically
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m src.ingest.run_all  # loads prices and financials (~1 minute)
pytest -q                     # unit tests: Q4 derivation, tag mapping, price cleaning, SQL guard, agent loop
streamlit run app.py          # chat UI in the browser
```

## Scheduling with Airflow (optional)
`dags/stock_pipeline.py` refreshes the data every weekday at 6 pm Toronto time, after the US market closes:

```
load_companies ──┬──> load_prices ──────┬──> quality_checks
                 └──> load_financials ──┘
```
- Reuses the same functions as `run_all`, so the pipeline logic lives in one place.
- Prices and financials load in parallel. Daily runs only fetch the last 5 trading days; upserts make
  reruns and retries safe (2 retries, 5 minutes apart, for API hiccups).
- `quality_checks` fails the run, with no retry, if any check finds a problem, so bad data shows up red in the UI.

```bash
docker compose --profile airflow up -d   # Airflow 3 in standalone mode; first start takes a few minutes
```
Open http://localhost:8081, switch the `stock_daily_refresh` DAG on, or trigger it by hand.
Airflow stores its own metadata in a separate `airflow` database on the same Postgres.
Without `--profile airflow`, only the database starts.

One question from the terminal: `python -m src.ask "Which stock had the best 1-year return?"`

Pipeline options: `--tickers AAPL,MSFT`, `--skip-prices`, `--skip-financials`, `--period 5y`.
To use OpenAI instead of Claude: `LLM_PROVIDER=openai` and `OPENAI_API_KEY` in `.env`.

## Roadmap
- [x] ETL pipeline, schema, metric views, data-quality checks, tests
- [x] Text-to-SQL agent with validation, read-only execution and charts; Streamlit UI
- [x] Daily refresh scheduled with Airflow, failing the run on data-quality problems
- [ ] Evaluation set: questions with known answers, scored automatically
- [ ] Document search (RAG) over the companies' 10-K annual reports

*Not investment advice. Data from SEC EDGAR and Yahoo Finance.*
