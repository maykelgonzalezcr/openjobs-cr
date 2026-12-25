"""SQLite schema and idempotent loading of companies and jobs."""

import sqlite3
from collections.abc import Iterable
from datetime import datetime

from openjobs_cr.models import Company, CompanyRun, Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  ats TEXT NOT NULL,
  ats_token TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY,
  source TEXT NOT NULL,
  source_job_id TEXT NOT NULL,
  company_id INTEGER NOT NULL REFERENCES companies(id),
  title TEXT NOT NULL,
  location_raw TEXT,
  country TEXT,
  remote_type TEXT NOT NULL,
  url TEXT NOT NULL,
  description_text TEXT,
  department TEXT,
  published_at TEXT,
  location_match TEXT,
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  closed_at TEXT,
  UNIQUE (source, source_job_id)
);

CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY,
  run_id TEXT NOT NULL,
  company_id INTEGER REFERENCES companies(id),
  started_at TEXT NOT NULL,
  finished_at TEXT,
  jobs_fetched INTEGER,
  jobs_kept INTEGER,
  jobs_saved INTEGER,
  status TEXT NOT NULL,
  error TEXT
);
"""

UPSERT_COMPANY = """
INSERT INTO companies (name, ats, ats_token)
VALUES (:name, :ats, :token)
ON CONFLICT (name) DO UPDATE SET
  ats = excluded.ats,
  ats_token = excluded.ats_token
RETURNING id
"""

# first_seen is only written on insert, so a second load keeps the original date.
UPSERT_JOB = """
INSERT INTO jobs (
  source, source_job_id, company_id, title, location_raw, country, remote_type,
  url, description_text, department, published_at, location_match, first_seen, last_seen
) VALUES (
  :source, :source_job_id, :company_id, :title, :location_raw, :country, :remote_type,
  :url, :description_text, :department, :published_at, :location_match, :now, :now
)
ON CONFLICT (source, source_job_id) DO UPDATE SET
  company_id = excluded.company_id,
  title = excluded.title,
  location_raw = excluded.location_raw,
  country = excluded.country,
  remote_type = excluded.remote_type,
  url = excluded.url,
  description_text = excluded.description_text,
  department = excluded.department,
  published_at = excluded.published_at,
  location_match = excluded.location_match,
  last_seen = excluded.last_seen,
  closed_at = NULL  -- a job that shows up again is open again
"""


def init_db(conn: sqlite3.Connection) -> None:
    """Create the tables if they do not exist yet."""
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)


def upsert_company(conn: sqlite3.Connection, company: Company) -> int:
    """Insert or update a company and return its id."""
    with conn:
        row = conn.execute(UPSERT_COMPANY, company.model_dump()).fetchone()
    return row[0]


def save_jobs(conn: sqlite3.Connection, jobs: Iterable[Job], company_id: int, now: datetime) -> int:
    """Insert new jobs, update known ones, and return how many rows were saved."""
    rows = [_job_row(job, company_id, now) for job in jobs]
    with conn:
        cursor = conn.executemany(UPSERT_JOB, rows)
    return cursor.rowcount


# save_jobs just stamped last_seen = now on every job it received,
# so an open job with an older last_seen did not come in this run.
CLOSE_MISSING = """
UPDATE jobs SET closed_at = :now
WHERE company_id = :company_id
  AND closed_at IS NULL
  AND last_seen < :now
"""


def close_missing(conn: sqlite3.Connection, company_id: int, now: datetime) -> int:
    """Close the company's open jobs that were not saved at `now`; return how many."""
    params = {"company_id": company_id, "now": now.isoformat()}
    with conn:
        cursor = conn.execute(CLOSE_MISSING, params)
    return cursor.rowcount


INSERT_RUN = """
INSERT INTO runs (
  run_id, company_id, started_at, finished_at,
  jobs_fetched, jobs_kept, jobs_saved, status, error
) VALUES (
  :run_id, :company_id, :started_at, :finished_at,
  :jobs_fetched, :jobs_kept, :jobs_saved, :status, :error
)
"""


def record_run(conn: sqlite3.Connection, run: CompanyRun) -> None:
    """Save what happened with one company in this run."""
    row = run.model_dump()
    row["started_at"] = run.started_at.isoformat()
    row["finished_at"] = run.finished_at.isoformat()
    with conn:
        conn.execute(INSERT_RUN, row)


LAST_FETCHED = """
SELECT jobs_fetched FROM runs
WHERE company_id = ? AND status = 'ok'
ORDER BY id DESC
LIMIT 1
"""


def last_fetched(conn: sqlite3.Connection, company_id: int) -> int | None:
    """How many jobs the company's last successful run fetched; None if it never ran."""
    row = conn.execute(LAST_FETCHED, (company_id,)).fetchone()
    return row[0] if row else None


def _job_row(job: Job, company_id: int, now: datetime) -> dict:
    """Turn a Job into the named parameters of UPSERT_JOB."""
    return {
        "source": job.source,
        "source_job_id": job.source_job_id,
        "company_id": company_id,
        "title": job.title,
        "location_raw": job.location_raw,
        "country": job.country,
        "remote_type": job.remote_type,
        "url": str(job.url),
        "description_text": job.description_text,
        "department": job.department,
        "published_at": job.published_at.isoformat() if job.published_at else None,
        "location_match": job.location_match,
        "now": now.isoformat(),
    }
