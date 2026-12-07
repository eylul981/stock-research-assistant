# 📈 Stock Research Assistant

**Ask questions about public companies in plain English, and get answers computed from real data.**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Apache Airflow](https://img.shields.io/badge/Apache%20Airflow-3.4-017CEE?logo=apacheairflow&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Claude](https://img.shields.io/badge/LLM-Claude%20API-D97757)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)

A **text-to-SQL LLM agent** on top of a data pipeline I built end to end. Ask
*"Which stock had the best return over the last year?"* and the agent writes the SQL, my code validates
and runs it safely against PostgreSQL, and the model answers from the actual result, showing the
query behind every number.

It covers 10 large US companies (AAPL, MSFT, NVDA, GOOGL, AMZN, META, TSLA, JPM, V, NFLX) with two years
of daily prices and quarterly financials from the SEC, refreshed every weekday by Airflow.

🔗 **Repository:** https://github.com/eylul981/stock-research-assistant

> Not investment advice: the assistant only reports historical data and declines to predict prices.

![Stock Research Assistant answering a question](docs/images/chat_best_return.png)

---

## ✨ Highlights

| | |
|---|---|
| 🔄 **End-to-end ETL** | Python pipeline pulls prices (Yahoo Finance) and financials (SEC EDGAR XBRL), cleans them and loads PostgreSQL with idempotent upserts |
| ⏰ **Orchestrated with Airflow** | Daily DAG with parallel loads, retries for API hiccups, and a data-quality gate that fails the run on bad data |
| 🧮 **Analytics-ready views** | Returns (1m–YTD), moving averages, volatility, drawdowns, margins and YoY growth, computed in SQL |
| 🤖 **Text-to-SQL agent** | Claude with tool calling writes SQL from a curated schema description and fixes its own errors |
| 🛡️ **Safe by design** | Query validation, read-only database role, timeouts and row limits: the model can never change data |
| 🔍 **Transparent answers** | Every answer shows the SQL and result behind it, plus charts when a trend is easier to see |
| ✅ **Tested** | Unit tests for the data transforms, the SQL guard, the agent loop and the DAG structure |

---

## 🏗️ Architecture

```mermaid
flowchart LR
    subgraph Sources
        Y[Yahoo Finance<br/>daily prices]
        S[SEC EDGAR<br/>XBRL financials]
    end

    subgraph Pipeline["Data pipeline (Airflow, weekdays 6 pm)"]
        E[Extract] --> T[Clean & transform<br/>derive Q4, map tags]
        T --> L[Load<br/>idempotent upserts]
        L --> Q[Data-quality checks]
    end

    subgraph DB["PostgreSQL 16"]
        TB[(Tables<br/>companies · daily_prices · financials)]
        V[(Views<br/>returns · risk · margins)]
    end

    subgraph App["Question flow (every question)"]
        U[User] --> UI[Streamlit chat]
        UI --> AG[LLM agent<br/>Claude + tool calling]
        AG -->|run_sql / make_chart| G[SQL guard<br/>read-only role]
    end

    Y --> E
    S --> E
    L --> TB
    TB --> V
    G --> V
```

Two independent flows meet in PostgreSQL: the pipeline writes, the chatbot reads. Either side can change
(for example a different LLM, or a managed Airflow) without touching the other.

---

## 💬 How a question is answered

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent (Claude)
    participant G as SQL guard
    participant DB as PostgreSQL (read-only)

    U->>A: "Which stock had the best 1-year return?"
    Note over A: Reads the schema description:<br/>v_period_returns has return_1y
    A->>G: run_sql: SELECT ticker, return_1y<br/>FROM v_period_returns ORDER BY return_1y DESC
    G->>G: single SELECT? no write keywords?
    G->>DB: run with 5 s timeout, 200-row limit
    DB-->>A: rows
    A-->>U: "[ticker] had the best 1-year return at [x]% (as of [date]) …" + the SQL behind it
```

If the query fails (say, a wrong column name), the database error goes back to the model, which fixes the
SQL and retries. The loop is capped at 8 tool calls.

---

## 🖼️ Screenshots

**Chat: every number is traceable.** The "How I answered" panel shows the SQL the agent wrote and the rows it got back.

![The SQL behind the ranking answer](docs/images/chat_best_return_sql.png)

**Chat: comparing risk.** The agent picks the right view (`v_risk_summary`) and turns decimals into readable percentages.

![Comparing volatility and drawdown of TSLA and NVDA](docs/images/chat_risk_compare.png)

![The SQL behind the risk comparison](docs/images/chat_risk_compare_sql.png)

**Airflow: daily refresh DAG.** Companies load first, then prices and financials in parallel, then data-quality checks.

![Airflow DAG run](docs/images/airflow_dag_run.png)

**Airflow: task logs.** The price load for all ten tickers, in about four seconds.

![Airflow task logs](docs/images/airflow_task_logs.png)

---

## 🗄️ Data model

| Table / view | What it holds |
|---|---|
| `companies` | Ticker, SEC CIK, name, industry |
| `daily_prices` | 2 years of daily OHLCV with split/dividend-adjusted close |
| `financials` | Revenue, gross profit, operating income, net income, EPS and balance-sheet items, aligned to calendar quarters |
| `v_period_returns` | 1m / 3m / 6m / 1y / YTD returns per ticker |
| `v_daily_metrics` | Daily return, 50/200-day moving averages, 30-day volatility, drawdown from 52-week high |
| `v_risk_summary` | 1-year volatility, max drawdown, best and worst day |
| `v_quarterly_financials`, `v_annual_financials` | Income statement with margins and year-over-year growth |
| `v_balance_sheet` | Assets, liabilities, equity, cash and long-term debt per quarter |

### Data engineering details
- **Missing Q4, derived:** companies report quarters 1–3 in 10-Qs but Q4 only inside the annual 10-K.
  The pipeline derives Q4 as *annual − (Q1 + Q2 + Q3)* and flags it `is_derived = TRUE` (not for EPS, which isn't additive).
- **XBRL tag mapping:** the same metric is reported under different tags. Banks, for example, report revenue
  as `RevenuesNetOfInterestExpense`. A priority list maps them all to one `revenue` metric.
  *The data-quality checks are what caught the bank case.*
- **De-duplication:** SEC "frames" select one value per calendar period, so restated figures don't double count.
- **Idempotent loads:** every insert is an upsert, so reruns and retries are always safe.
- **Lineage:** `source_tag`, `form`, `filed` and `is_derived` record where each number came from.
- **API etiquette:** SEC User-Agent header, 10 requests/second limit, exponential backoff on errors.

---

## ⏰ Orchestration with Airflow

```
load_companies ──┬──> load_prices ──────┬──> quality_checks
                 └──> load_financials ──┘
```

- Runs weekdays at 6 pm Toronto time, after the US market closes.
- Reuses the same functions as the manual loader (`run_all`), so the pipeline logic lives in one place.
- Daily runs fetch only the last 5 trading days; upserts make overlaps harmless.
- Load tasks retry twice for transient API errors. `quality_checks` has **no retries**, because retrying
  can't fix bad data, so a problem turns the run red right away.

---

## 🛡️ Safety

The model writes the SQL, so it is never trusted blindly. Defense in depth:

1. **Validation in Python:** a single `SELECT`/`WITH` statement only; write, admin and file-access keywords
   (`DELETE`, `DROP`, `COPY`, `pg_sleep` …) are blocked, even when hidden in comments.
2. **Read-only database role:** the chatbot connects as `app_readonly` with read-only transactions, so even a
   missed case is refused by PostgreSQL itself.
3. **Limits:** 5-second statement timeout, 200-row cap on results the model reads (2,000 for charts, which only go to the screen), 8 tool calls per question.
4. **Grounding rules:** every number must come from a query result; no investment advice or price predictions.
5. **Transparency:** the UI shows the exact SQL and rows behind each answer.

---

## 🧰 Tech stack

| Layer | Tools |
|---|---|
| Data sources | Yahoo Finance (`yfinance`), SEC EDGAR APIs |
| Pipeline | Python, pandas, `requests`, `psycopg` |
| Storage | PostgreSQL 16 (Docker) |
| Orchestration | Apache Airflow 3 (Docker) |
| AI | Claude API with tool calling (OpenAI also supported) |
| UI | Streamlit |
| Testing | pytest |

The agent loop is written directly on the model API (about 150 lines), without an agent framework,
so every step is visible and easy to debug.

---

## 📁 Project structure

```
stock-research-assistant/
├── app.py                    # Streamlit chat UI
├── dags/
│   └── stock_pipeline.py     # Airflow DAG: daily refresh
├── sql/
│   ├── 01_schema.sql         # tables
│   ├── 02_metric_views.sql   # returns, risk, margins, growth
│   ├── 03_readonly_user.sh   # read-only role for the chatbot
│   └── 04_airflow_db.sql     # Airflow metadata database
├── src/
│   ├── agent.py              # LLM agent: tools + loop
│   ├── tools/sql_tool.py     # schema description + SQL guard + execution
│   ├── ingest/               # ETL: companies, prices, financials, quality checks
│   ├── sec_client.py         # SEC API client (rate limit, retries)
│   └── ask.py                # ask one question from the terminal
├── tests/                    # pytest
└── docker-compose.yml        # PostgreSQL (+ optional Airflow)
```

---

## 🚀 Getting started

Requires Docker and Python 3.11+.

```bash
git clone https://github.com/eylul981/stock-research-assistant.git
cd stock-research-assistant
cp .env.example .env          # set SEC_USER_AGENT (name + email, SEC requires it) and ANTHROPIC_API_KEY
docker compose up -d          # PostgreSQL; schema, views and read-only role are created automatically
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m src.ingest.run_all  # initial load (~1 minute)
streamlit run app.py          # chat UI on http://localhost:8501
```

**Airflow (optional):**
```bash
docker compose --profile airflow up -d   # UI on http://localhost:8081, switch on stock_daily_refresh
```

**Where to open things** (once running, on your machine):

| Service | URL |
|---|---|
| 💬 Stock Research Assistant (chat UI) | http://localhost:8501 |
| ⏰ Airflow UI | http://localhost:8081 |
| 🗄️ PostgreSQL | `localhost:5432`, database `stocks` (psql, DBeaver, …) |

**Other commands:**
```bash
python -m src.ask "Which stock had the best 1-year return?"   # one question from the terminal
pytest -q                                                      # tests
python -m src.ingest.run_all --tickers AAPL,MSFT --skip-prices # partial reloads
```
To use OpenAI instead of Claude, set `LLM_PROVIDER=openai` and `OPENAI_API_KEY` in `.env`.

---

## 🗺️ Roadmap

- [x] ETL pipeline, schema, metric views, data-quality checks
- [x] Text-to-SQL agent with validation, read-only execution and charts
- [x] Daily refresh orchestrated with Airflow
- [ ] Evaluation set: questions with known answers, scored automatically
- [ ] Document search (RAG) over the companies' 10-K annual reports
- [ ] Deploy to the cloud (managed Postgres + hosted UI)

Next steps

"There are two things I'd add next.

First, an evaluation set. That's a list of questions where I already know the correct answer. A script asks the chatbot each question and compares the results, so I get an accuracy score. If I change the prompt or the model and the score drops, I know I broke something.

Second, embedding-based retrieval. Right now the chatbot only answers numeric questions with SQL. I'd add 10-K filings from the SEC: split them into small chunks, turn each chunk into an embedding, and store them in PostgreSQL with pgvector. When someone asks a text question like 'What are Apple's main risks?', the system finds the most relevant chunks and the model answers from them. Numeric questions still go to SQL, and text questions go to document search.

To keep it reliable, the answer would show which part of the filing it came from, and I'd add text questions to the evaluation set too.

---

*Data from SEC EDGAR and Yahoo Finance. For research and learning; not investment advice.*
