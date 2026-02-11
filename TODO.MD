# Hiring Discovery – TODO (Living Notes)

This file captures **everything discussed so far**: what already exists, what is intentionally deferred, and future ideas worth preserving so nothing has to be re-dumped later. This is not a commitment list. It is a memory + direction document.

---

## Current State (What Exists Today)

### Core Engine

* [x] Discovery of ATS-backed careers pages using SerpAPI
* [x] Support for Greenhouse and Lever boards
* [x] Deduplication of discovered boards
* [x] Boards stored in SQLite as canonical identifiers (`board_root`)

### Ingest & Monitoring

* [x] Polling-based ingestion (no webhooks assumed)
* [x] Greenhouse ingestion via public boards API
* [x] Lever ingestion via public postings API
* [x] Normalized jobs table with:

  * `external_job_id`
  * `title`
  * `location_raw`
  * `apply_url`
  * `first_seen_at_utc`
  * `last_seen_at_utc`
  * `status` (open / closed)
* [x] Job lifecycle handling

  * jobs marked closed when they disappear from board feed
  * historical rows retained

### UI (Read-only Visual Layer)

* [x] Streamlit-based local web UI
* [x] Companies as default landing view
* [x] One row per company (board_root)
* [x] Company summary shows:

  * ATS type
  * board_root
  * open roles count
  * last updated timestamp (derived from last_seen_at_utc)
* [x] Company detail via dropdown selection
* [x] Roles table per company

  * keyword filter
  * location filter
* [x] Clickable apply links
* [x] Per-company CSV export

---

## Known Design Decisions (Intentional)

* Board root URL is the **canonical company identifier** (stable, deduped)
* No enrichment logic yet (titles, buckets, scoring intentionally deferred)
* UI is **read-only** for now
* Discovery and ingest are intentionally not user-triggered in the UI yet
* SQLite is sufficient at current scale

---

## Company Identity & Display Names

Problem:

* Companies are currently represented as raw board URLs
* This is correct technically, but not ideal for human use

To do:

* [ ] Add a user-friendly `company_name` concept (display-only)
* [ ] Preserve `board_root` as the stable primary key
* [ ] Attempt automatic name extraction:

  * Greenhouse: infer from slug or board metadata if available
  * Lever: infer from postings metadata when present
  * Fallback: title-case slug
* [ ] Allow manual overrides if name inference is poor
* [ ] Display friendly name prominently, board_root secondary

---

## Discovery Engine – Scaling & Orchestration

Conceptual model:

* Discovery = broad, expensive, SerpAPI-backed
* Ingest = cheap, frequent, ATS API-backed

To do:

* [ ] Formalize separation between discovery and ingest jobs
* [ ] Define rotating keyword sets

  * software engineer, backend, platform, ML engineer, data engineer, product manager, etc.
* [ ] Define modifier sets

  * remote, NYC, SF, startup, series A, etc.
* [ ] Budget discovery runs

  * max queries per run
  * max runs per day
* [ ] Rotate queries over time instead of re-running everything
* [ ] Track discovery runs

  * timestamp
  * query text
  * results count
  * new boards discovered

---

## Monitoring Strategy

* [ ] Tier companies by importance (later)

  * high-signal boards crawled more frequently
  * low-signal boards crawled daily
* [ ] Track ingest runs

  * boards processed
  * failures
  * duration
* [ ] Add retry / backoff logic for flaky boards

---

## Handling Closed Jobs & Retention

Current behavior:

* Jobs marked closed when removed from board
* Closed jobs retained indefinitely

Future considerations:

* [ ] Define retention policy

  * archive or delete closed jobs after X days (30 / 60 / 90)
* [ ] Ensure closed jobs are excluded from default UI views
* [ ] Preserve enough history for trend analysis

---

## Historical Insights & Hiring Intelligence

Already possible (using existing fields):

* new roles since last ingest
* roles open longer than N days
* recently closed roles

Future extensions:

* [ ] Add `board_snapshots` table

  * board_root
  * snapshot_at_utc
  * open_jobs_count
* [ ] Optional `job_events` table

  * opened / closed / updated
  * timestamped
* [ ] Company-level hiring timelines
* [ ] Observed time-open per role (proxy for time-to-fill)
* [ ] Hiring momentum trends (spikes, drops)

Notes:

* This is **observed public hiring footprint**, not internal HR truth
* Valuable as a signal, not a guarantee

---

## ATS Change Detection

Why it matters:

* ATS migrations correlate with hiring scale, ops changes, or new leadership
* Also prevents silent ingestion failures

To do:

* [ ] Detect ATS mismatch between stored board and observed board
* [ ] Mark boards stale after repeated failures
* [ ] Trigger targeted re-discovery for stale boards
* [ ] Track ATS change events as signals

---

## UI Enhancements (Still Read-only)

* [ ] Add small health panel

  * total companies
  * total open roles
  * last ingest timestamp
* [ ] Add min open roles filter (e.g. show companies with ≥ N roles)
* [ ] Add limit roles shown slider for large companies
* [ ] Add global CSV export

---

## Workflow Layer (Deferred, But Likely)

Potential future additions:

* ownership (who is working this company)
* status (new, triaged, working, paused)
* notes
* tags

Intentionally not implemented yet to avoid premature structure.

---

## Downstream Enrichment & Integrations (Later)

* [ ] Contact enrichment when company is marked relevant
* [ ] Pull company domain and LinkedIn URL
* [ ] Salesforce mapping

  * map board_root to Account
  * sync status one-way or bidirectional

---

## Operational & Scaling Notes

* SQLite acceptable for current scope
* Monitor size and performance over time
* [ ] Define Postgres migration path if dataset grows
* [ ] Add basic monitoring / alerts for pipeline failures

---

Guiding principle:

> Build only what usage demands. The engine compounds over time.


Additional Notes:
- start parsing job descriptions as raw text.