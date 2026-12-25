import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from openjobs_cr.db import close_missing, init_db, save_jobs, upsert_company
from openjobs_cr.models import Company, Job

EBANX = Company(name="EBANX", ats="greenhouse", token="ebanx")
TODAY = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
TOMORROW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
DAY_AFTER = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
CLOUDBEDS = Company(name="Cloudbeds", ats="greenhouse", token="cloudbeds")


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    """An empty in-memory database with the schema created."""
    connection = sqlite3.connect(":memory:")
    init_db(connection)
    yield connection
    connection.close()


def make_job(source_job_id: str, title: str = "Data Engineer") -> Job:
    """A valid job for EBANX with the given id and title."""
    return Job(
        source="greenhouse",
        source_job_id=source_job_id,
        company="EBANX",
        title=title,
        remote_type="unknown",
        url=f"https://example.com/jobs/{source_job_id}",
    )


def count_jobs(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]


def test_init_db_creates_tables(conn):
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()

    assert {"companies", "jobs", "runs"} <= {name for (name,) in rows}


def test_upsert_company_returns_same_id_twice(conn):
    first_id = upsert_company(conn, EBANX)
    second_id = upsert_company(conn, EBANX)

    assert first_id == second_id
    assert conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 1


def test_first_load_saves_jobs_with_run_time(conn):
    company_id = upsert_company(conn, EBANX)

    saved = save_jobs(conn, [make_job("1"), make_job("2")], company_id, now=TODAY)

    assert saved == 2
    assert count_jobs(conn) == 2
    first_seen, last_seen = conn.execute(
        "SELECT first_seen, last_seen FROM jobs WHERE source_job_id = '1'"
    ).fetchone()
    assert first_seen == last_seen == TODAY.isoformat()


def test_loading_twice_does_not_duplicate(conn):
    company_id = upsert_company(conn, EBANX)
    jobs = [make_job("1"), make_job("2")]

    save_jobs(conn, jobs, company_id, now=TODAY)
    save_jobs(conn, jobs, company_id, now=TOMORROW)

    assert count_jobs(conn) == 2
    first_seen, last_seen = conn.execute(
        "SELECT first_seen, last_seen FROM jobs WHERE source_job_id = '1'"
    ).fetchone()
    assert first_seen == TODAY.isoformat()
    assert last_seen == TOMORROW.isoformat()


def test_changed_job_is_updated(conn):
    company_id = upsert_company(conn, EBANX)

    save_jobs(conn, [make_job("1", title="Data Engineer")], company_id, now=TODAY)
    save_jobs(conn, [make_job("1", title="Senior Data Engineer")], company_id, now=TOMORROW)

    title = conn.execute("SELECT title FROM jobs WHERE source_job_id = '1'").fetchone()[0]
    assert title == "Senior Data Engineer"


def test_location_match_is_saved(conn):
    company_id = upsert_company(conn, EBANX)
    job = make_job("1").model_copy(update={"location_match": "latam"})

    save_jobs(conn, [job], company_id, now=TODAY)

    saved = conn.execute("SELECT location_match FROM jobs WHERE source_job_id = '1'").fetchone()[0]
    assert saved == "latam"


def closed_at(conn: sqlite3.Connection, source_job_id: str) -> str | None:
    query = "SELECT closed_at FROM jobs WHERE source_job_id = ?"
    return conn.execute(query, (source_job_id,)).fetchone()[0]


def test_missing_job_is_closed(conn):
    company_id = upsert_company(conn, EBANX)
    save_jobs(conn, [make_job("1"), make_job("2")], company_id, now=TODAY)

    save_jobs(conn, [make_job("1")], company_id, now=TOMORROW)
    closed = close_missing(conn, company_id, now=TOMORROW)

    assert closed == 1
    assert closed_at(conn, "1") is None
    assert closed_at(conn, "2") == TOMORROW.isoformat()


def test_reappearing_job_is_reopened(conn):
    company_id = upsert_company(conn, EBANX)
    save_jobs(conn, [make_job("1")], company_id, now=TODAY)
    save_jobs(conn, [], company_id, now=TOMORROW)
    close_missing(conn, company_id, now=TOMORROW)

    save_jobs(conn, [make_job("1")], company_id, now=DAY_AFTER)

    assert closed_at(conn, "1") is None


def test_closing_only_touches_that_company(conn):
    ebanx_id = upsert_company(conn, EBANX)
    cloudbeds_id = upsert_company(conn, CLOUDBEDS)
    save_jobs(conn, [make_job("1")], ebanx_id, now=TODAY)
    save_jobs(conn, [make_job("2")], cloudbeds_id, now=TODAY)

    save_jobs(conn, [], ebanx_id, now=TOMORROW)
    close_missing(conn, ebanx_id, now=TOMORROW)

    assert closed_at(conn, "1") == TOMORROW.isoformat()
    assert closed_at(conn, "2") is None


def test_closed_job_keeps_its_closing_date(conn):
    company_id = upsert_company(conn, EBANX)
    save_jobs(conn, [make_job("1")], company_id, now=TODAY)
    close_missing(conn, company_id, now=TOMORROW)

    closed = close_missing(conn, company_id, now=DAY_AFTER)

    assert closed == 0
    assert closed_at(conn, "1") == TOMORROW.isoformat()
