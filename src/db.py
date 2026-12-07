import psycopg

from src import config


def _conninfo(user: str, password: str) -> str:
    return psycopg.conninfo.make_conninfo(
        host=config.PG_HOST, port=config.PG_PORT, dbname=config.PG_DB,
        user=user, password=password,
    )


def admin_conn() -> psycopg.Connection:
    """Read/write connection, used only by the ingestion pipeline."""
    return psycopg.connect(_conninfo(config.PG_ADMIN_USER, config.PG_ADMIN_PASSWORD))


def readonly_conn() -> psycopg.Connection:
    """Read-only connection with a 5s statement timeout, used by the chatbot."""
    return psycopg.connect(_conninfo(config.PG_READONLY_USER, config.PG_READONLY_PASSWORD))
