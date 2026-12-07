from src import sec_client


def load_companies(conn, tickers: list[str]) -> dict:
    """Insert company rows (FK target for every other table). Returns {ticker: cik}."""
    tmap = sec_client.ticker_map()
    missing = [t for t in tickers if t not in tmap]
    if missing:
        print(f"  ! Not found in SEC ticker list, skipping: {missing}")

    result = {}
    with conn.cursor() as cur:
        for t in tickers:
            if t not in tmap:
                continue
            cik = tmap[t]["cik"]
            industry = sec_client.submissions(cik).get("sicDescription")
            cur.execute(
                """INSERT INTO companies (ticker, cik, name, industry) VALUES (%s, %s, %s, %s)
                   ON CONFLICT (ticker) DO UPDATE SET cik = EXCLUDED.cik, name = EXCLUDED.name,
                                                      industry = EXCLUDED.industry""",
                (t, cik, tmap[t]["name"], industry))
            result[t] = cik
    conn.commit()
    print(f"  companies: {len(result)} loaded")
    return result
