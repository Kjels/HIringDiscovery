"""
ingest.py

Pulls live jobs from Greenhouse + Lever job boards that are stored in the `boards` table
and upserts them into the `jobs` table (same SQLite DB file).

Key features:
- Progress output per board (so it doesn't feel "silent")
- Clear end-of-run summary
- Debug logging + error reporting (no silent failures)
- Safe dedupe: jobs are unique per (board_root, external_job_id)
- Tracks first_seen_at_utc / last_seen_at_utc
- Marks jobs closed when they disappear from the board feed

Requirements:
- db.py must define DB_PATH pointing at the same sqlite file used by discovery
- db.init_db() must create BOTH `boards` and `jobs` tables (see earlier message)
"""

import json
import time
import traceback
import requests
from urllib.parse import urlparse
from db import connect, init_db, DB_PATH

REQUEST_TIMEOUT = 60
SLEEP_BETWEEN_BOARDS_SEC = 0.4

# If True: prints extra details (first job sample, response status, etc.)
DEBUG = True


def parse_board(board_root: str):
    """
    Returns (ats_type, slug) for recognized board roots.
    """
    p = urlparse(board_root)
    host = (p.netloc or "").lower()
    parts = [x for x in (p.path or "").split("/") if x]

    if host == "boards.greenhouse.io" and len(parts) >= 1:
        return "greenhouse", parts[0]
    if host == "jobs.lever.co" and len(parts) >= 1:
        return "lever", parts[0]

    return None, None


# -------- Greenhouse --------
def greenhouse_list_jobs(slug: str):
    """
    Calls Greenhouse public boards API:
    https://boards-api.greenhouse.io/v1/boards/{slug}/jobs

    Returns a list of normalized job dicts.
    """
    url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
    r = requests.get(url, timeout=REQUEST_TIMEOUT)

    if DEBUG:
        print(f"  GET {url} -> {r.status_code}")

    if r.status_code != 200:
        return []

    data = r.json()
    out = []
    for j in data.get("jobs", []) or []:
        # Greenhouse returns absolute_url, internal_job_id, location.name, etc.
        external_id = j.get("id") or j.get("internal_job_id")
        out.append(
            {
                "external_job_id": str(external_id) if external_id is not None else None,
                "title": j.get("title") or "",
                "location_raw": (j.get("location") or {}).get("name"),
                "apply_url": j.get("absolute_url") or j.get("url"),
                # Greenhouse sometimes includes updated_at in other endpoints; here we store what we have
                "posted_at_utc": j.get("updated_at") or j.get("published_at"),
            }
        )
    return out


# -------- Lever --------
def lever_list_jobs(slug: str):
    """
    Calls Lever public postings endpoint:
    https://api.lever.co/v0/postings/{slug}?mode=json

    Returns a list of normalized job dicts.
    """
    url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
    r = requests.get(url, timeout=REQUEST_TIMEOUT)

    if DEBUG:
        print(f"  GET {url} -> {r.status_code}")

    if r.status_code != 200:
        return []

    data = r.json()  # list of postings
    out = []
    for j in data or []:
        external_id = j.get("id") or j.get("postingId") or j.get("hostedUrl")
        categories = j.get("categories") if isinstance(j.get("categories"), dict) else {}
        out.append(
            {
                "external_job_id": str(external_id) if external_id is not None else None,
                "title": j.get("text") or "",
                "location_raw": categories.get("location"),
                "apply_url": j.get("hostedUrl") or j.get("applyUrl"),
                # Often epoch ms; we store raw for now and can normalize later
                "posted_at_utc": j.get("createdAt"),
            }
        )
    return out


def ensure_jobs_table_exists(conn):
    """
    Defensive check: fails fast if jobs table isn't present.
    """
    cur = conn.cursor()
    cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='jobs' LIMIT 1"
    )
    if cur.fetchone() is None:
        raise RuntimeError(
            f"'jobs' table not found in {DB_PATH}. "
            f"Update db.py init_db() to create it, then run: python -c \"import db; db.init_db()\""
        )


def upsert_job(conn, board_root, ats_type, job):
    """
    Upsert a job row and update timestamps.
    """
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO jobs (
            board_root, ats_type, external_job_id,
            title, location_raw, apply_url,
            posted_at_utc, first_seen_at_utc,
            last_seen_at_utc, status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'), 'open')
        ON CONFLICT(board_root, external_job_id) DO UPDATE SET
            title=excluded.title,
            location_raw=excluded.location_raw,
            apply_url=excluded.apply_url,
            posted_at_utc=excluded.posted_at_utc,
            last_seen_at_utc=datetime('now'),
            status='open'
        """,
        (
            board_root,
            ats_type,
            job["external_job_id"],
            job["title"],
            job.get("location_raw"),
            job.get("apply_url"),
            str(job.get("posted_at_utc")) if job.get("posted_at_utc") is not None else None,
        ),
    )


def mark_closed_for_board(conn, board_root, seen_ids):
    """
    Mark any previously-open jobs for this board as closed if not seen in this run.
    """
    cur = conn.cursor()
    cur.execute(
        """
        SELECT external_job_id FROM jobs
        WHERE board_root=? AND status='open'
        """,
        (board_root,),
    )
    currently_open = {row[0] for row in cur.fetchall()}
    to_close = currently_open - seen_ids
    if not to_close:
        return 0

    cur.executemany(
        """
        UPDATE jobs
        SET status='closed'
        WHERE board_root=? AND external_job_id=?
        """,
        [(board_root, jid) for jid in to_close],
    )
    return len(to_close)


def main(limit_boards=50):
    init_db()
    conn = connect()
    ensure_jobs_table_exists(conn)

    cur = conn.cursor()

    # Your current boards schema is minimal: no status / last_crawled columns
    cur.execute(
        """
        SELECT board_root, ats_type
        FROM boards
        ORDER BY discovered_at_utc DESC
        LIMIT ?
        """,
        (limit_boards,),
    )
    boards = cur.fetchall()

    print(f"DB file: {DB_PATH}")
    print(f"Starting ingestion. Boards to process: {len(boards)} (limit={limit_boards})")

    boards_ok = 0
    boards_failed = 0
    total_fetched = 0
    total_upserted = 0
    total_closed = 0

    for idx, (board_root, ats_type) in enumerate(boards, start=1):
        print(f"\n[{idx}/{len(boards)}] {ats_type} {board_root}")

        detected_ats, slug = parse_board(board_root)
        if not detected_ats or detected_ats != ats_type:
            print("  skip: unrecognized board_root or ATS mismatch")
            continue

        try:
            if ats_type == "greenhouse":
                jobs = greenhouse_list_jobs(slug)
            elif ats_type == "lever":
                jobs = lever_list_jobs(slug)
            else:
                jobs = []

            fetched = len(jobs)
            total_fetched += fetched
            print(f"  fetched jobs: {fetched}")

            if DEBUG and fetched > 0:
                # Show a small sample for confidence
                sample = jobs[0]
                print("  sample:", json.dumps(sample, ensure_ascii=False)[:220])

            seen_ids = set()
            upserted_this_board = 0

            for job in jobs:
                if not job.get("external_job_id") or not job.get("title"):
                    continue
                seen_ids.add(job["external_job_id"])
                upsert_job(conn, board_root, ats_type, job)
                upserted_this_board += 1

            closed_now = mark_closed_for_board(conn, board_root, seen_ids)

            conn.commit()

            print(f"  upserted: {upserted_this_board}, closed now: {closed_now}")

            total_upserted += upserted_this_board
            total_closed += closed_now
            boards_ok += 1

        except Exception as e:
            boards_failed += 1
            print(f"  ERROR: {type(e).__name__}: {e}")
            if DEBUG:
                print("  Traceback:")
                print(traceback.format_exc())

        time.sleep(SLEEP_BETWEEN_BOARDS_SEC)

    conn.close()

    print("\nIngestion complete")
    print(f"Boards OK: {boards_ok}, failed: {boards_failed}")
    print(f"Jobs fetched (raw): {total_fetched}")
    print(f"Job rows upserted: {total_upserted}")
    print(f"Jobs marked closed: {total_closed}")
    print(f"DB: {DB_PATH}")


if __name__ == "__main__":
    main(limit_boards=50)
