import os
import re
import time
import sqlite3
import requests
from urllib.parse import urlparse

SERPAPI_KEY = os.getenv("SERPAPI_KEY")
if not SERPAPI_KEY:
    raise SystemExit("Missing SERPAPI_KEY env var")


DB_PATH = "discovery.sqlite3"

ATS_QUERIES = [
    # Greenhouse
    'site:boards.greenhouse.io ("software engineer" OR "backend engineer" OR "frontend engineer" OR "full stack")',
    'site:boards.greenhouse.io ("platform engineer" OR "infrastructure" OR "SRE")',

    # Lever
    'site:jobs.lever.co ("software engineer" OR "backend engineer" OR "frontend engineer" OR "full stack")',
    'site:jobs.lever.co ("platform engineer" OR "data engineer" OR "machine learning")',
]

SERP_ENDPOINT = "https://serpapi.com/search.json"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS boards (
            board_root TEXT PRIMARY KEY,
            ats_type TEXT NOT NULL,
            discovered_at_utc TEXT NOT NULL,
            example_url TEXT
        )
    """)
    conn.commit()
    return conn

def normalize_board_root(url: str):
    """
    Returns (ats_type, board_root) or (None, None) if not recognized.
    """
    try:
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        path = parsed.path.strip("/")
        parts = path.split("/") if path else []
    except Exception:
        return (None, None)

    # Greenhouse: https://boards.greenhouse.io/<slug>/jobs/<id>
    if host == "boards.greenhouse.io" and len(parts) >= 1:
        slug = parts[0]
        return ("greenhouse", f"https://boards.greenhouse.io/{slug}")

    # Lever: https://jobs.lever.co/<slug>/<posting-id>
    if host == "jobs.lever.co" and len(parts) >= 1:
        slug = parts[0]
        return ("lever", f"https://jobs.lever.co/{slug}")

    return (None, None)

def serp_search(query: str, start: int = 0) -> dict:
    """
    start is the pagination offset for Google results.
    """
    params = {
        "engine": "google",
        "q": query,
        "gl": "us",
        "hl": "en",
        "start": start,
        "api_key": SERPAPI_KEY,
    }
    r = requests.get(SERP_ENDPOINT, params=params, timeout=60)
    r.raise_for_status()
    return r.json()

def upsert_board(conn, ats_type: str, board_root: str, example_url: str):
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO boards (board_root, ats_type, discovered_at_utc, example_url)
        VALUES (?, ?, datetime('now'), ?)
        ON CONFLICT(board_root) DO NOTHING
    """, (board_root, ats_type, example_url))
    conn.commit()

def run():
    conn = init_db()

    inserted = 0
    for q in ATS_QUERIES:
        # Keep pagination tiny on free tier.
        # start=0 is first page. start=10 is second page.
        for start in (0, 10):
            data = serp_search(q, start=start)

            for item in data.get("organic_results", []) or []:
                url = item.get("link")
                if not url:
                    continue

                ats_type, board_root = normalize_board_root(url)
                if not board_root:
                    continue

                before = conn.total_changes
                upsert_board(conn, ats_type, board_root, url)
                after = conn.total_changes
                if after > before:
                    inserted += 1

            # Be polite and also keep under throughput limits.
            time.sleep(1.0)

    print(f"Done. New boards discovered: {inserted}")
    print(f"DB: {DB_PATH}")

if __name__ == "__main__":
    run()
