import sqlite3

DB_PATH = "discovery.sqlite3"

def connect():
    return sqlite3.connect(DB_PATH)

def init_db():
    conn = connect()
    cur = conn.cursor()

    # Boards discovered via SerpAPI
    cur.execute("""
    CREATE TABLE IF NOT EXISTS boards (
        board_root TEXT PRIMARY KEY,
        ats_type TEXT NOT NULL,
        discovered_at_utc TEXT NOT NULL,
        example_url TEXT
    )
    """)

    # Jobs ingested from Greenhouse/Lever
    cur.execute("""
    CREATE TABLE IF NOT EXISTS jobs (
        board_root TEXT NOT NULL,
        ats_type TEXT NOT NULL,
        external_job_id TEXT NOT NULL,
        title TEXT NOT NULL,
        location_raw TEXT,
        apply_url TEXT,
        posted_at_utc TEXT,
        first_seen_at_utc TEXT NOT NULL,
        last_seen_at_utc TEXT NOT NULL,
        status TEXT NOT NULL,
        PRIMARY KEY (board_root, external_job_id)
    )
    """)

    conn.commit()
    conn.close()