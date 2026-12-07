"""Small SEC EDGAR client with the required User-Agent, throttling and retries."""
import time

import requests

from src import config

_MIN_INTERVAL = 0.12  # SEC allows 10 requests/second
_last_call = 0.0


def _session() -> requests.Session:
    if not config.SEC_USER_AGENT or "@" not in config.SEC_USER_AGENT:
        raise RuntimeError(
            "Set SEC_USER_AGENT in .env to 'Your Name your.email@example.com' (SEC requires it).")
    s = requests.Session()
    s.headers.update({"User-Agent": config.SEC_USER_AGENT, "Accept-Encoding": "gzip, deflate"})
    return s


_SESSION = None


def get(url: str, as_json: bool = True, retries: int = 4):
    global _SESSION, _last_call
    if _SESSION is None:
        _SESSION = _session()
    for attempt in range(retries):
        wait = _MIN_INTERVAL - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()
        resp = _SESSION.get(url, timeout=60)
        if resp.status_code == 200:
            return resp.json() if as_json else resp.text
        if resp.status_code in (429, 500, 502, 503, 504):
            time.sleep(2 ** attempt)
            continue
        resp.raise_for_status()
    raise RuntimeError(f"SEC request failed after {retries} attempts: {url}")


def ticker_map() -> dict:
    """{'AAPL': {'cik': '0000320193', 'name': 'Apple Inc.'}, ...}"""
    data = get("https://www.sec.gov/files/company_tickers.json")
    return {row["ticker"].upper(): {"cik": str(row["cik_str"]).zfill(10), "name": row["title"]}
            for row in data.values()}


def submissions(cik: str) -> dict:
    return get(f"https://data.sec.gov/submissions/CIK{cik}.json")


def company_facts(cik: str) -> dict:
    return get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
