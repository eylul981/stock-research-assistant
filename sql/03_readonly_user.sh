#!/bin/bash
# Read-only role the chatbot uses to run generated SQL.
# Even if the model writes DELETE or DROP, the database refuses it.
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE ROLE app_readonly LOGIN PASSWORD '${READONLY_PASSWORD}';
    GRANT CONNECT ON DATABASE "${POSTGRES_DB}" TO app_readonly;
    GRANT USAGE ON SCHEMA public TO app_readonly;
    GRANT SELECT ON ALL TABLES IN SCHEMA public TO app_readonly;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO app_readonly;
    ALTER ROLE app_readonly SET statement_timeout = '5s';
    ALTER ROLE app_readonly SET default_transaction_read_only = on;
EOSQL
