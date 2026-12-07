import os
from dotenv import load_dotenv

load_dotenv()

PG_HOST = os.getenv("POSTGRES_HOST", "localhost")
PG_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
PG_DB = os.getenv("POSTGRES_DB", "stocks")
PG_ADMIN_USER = os.getenv("POSTGRES_USER", "stock_admin")
PG_ADMIN_PASSWORD = os.getenv("POSTGRES_PASSWORD", "change_me")
PG_READONLY_USER = "app_readonly"
PG_READONLY_PASSWORD = os.getenv("READONLY_PASSWORD", "readonly_change_me")

SEC_USER_AGENT = os.getenv("SEC_USER_AGENT", "")

TICKERS = [t.strip().upper() for t in os.getenv(
    "TICKERS", "AAPL,MSFT,NVDA,GOOGL,AMZN,META,TSLA,JPM,V,NFLX").split(",") if t.strip()]
