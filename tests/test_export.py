import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from openjobs_cr.db import close_missing, init_db, save_jobs, upsert_company
from openjobs_cr.export import build_export, write_export
from openjobs_cr.models import Company, Job

EBANX = Company(name="EBANX", ats="greenhouse", token="ebanx")
TODAY = datetime(2026, 12, 25, 12, 17, tzinfo=UTC)
YESTERDAY = datetime(2026, 12, 24, 12, 17, tzinfo=UTC)
PUBLIC_FIELDS = {
    "title",
    "company",
    "location",
    "location_match",
    "remote_type",
    "published_at",
    "first_seen",
    "url",
}


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    """An empty in-memory database with the schema created."""
    connection = sqlite3.connect(":memory:")
    init_db(connection)
    yield connection
    connection.close()


def make_job(source_job_id: str, **fields) -> Job:
    """A valid EBANX job titled "Job <id>"; fields override the defaults."""
    values = {
        "source": "greenhouse",
        "source_job_id": source_job_id,
        "company": "EBANX",
        "title": f"Job {source_job_id}",
        "location_raw": "Costa Rica",
        "remote_type": "remote",
        "url": f"https://example.com/jobs/{source_job_id}",
        "location_match": "cr",
    }
    return Job(**(values | fields))


def titles(data: dict) -> list[str]:
    return [job["title"] for job in data["jobs"]]


def test_exports_only_open_jobs(conn):
    company_id = upsert_company(conn, EBANX)
    save_jobs(conn, [make_job("1"), make_job("2"), make_job("3")], company_id, now=YESTERDAY)
    save_jobs(conn, [make_job("1"), make_job("2")], company_id, now=TODAY)
    close_missing(conn, company_id, now=TODAY)

    data = build_export(conn, TODAY)

    assert data["count"] == 2
    assert "Job 3" not in titles(data)


def test_job_has_only_public_fields(conn):
    company_id = upsert_company(conn, EBANX)
    job = make_job("1", description_text="Long description that must not be republished.")
    save_jobs(conn, [job], company_id, now=TODAY)

    [exported] = build_export(conn, TODAY)["jobs"]

    assert set(exported) == PUBLIC_FIELDS
    assert exported["company"] == "EBANX"
    assert exported["location"] == "Costa Rica"
    assert exported["url"] == "https://example.com/jobs/1"


def test_newest_first(conn):
    company_id = upsert_company(conn, EBANX)
    save_jobs(conn, [make_job("old")], company_id, now=YESTERDAY)
    save_jobs(conn, [make_job("old"), make_job("new")], company_id, now=TODAY)

    assert titles(build_export(conn, TODAY)) == ["Job new", "Job old"]


def test_generated_at_is_included(conn):
    assert build_export(conn, TODAY)["generated_at"] == "2026-12-25T12:17:00+00:00"


def test_write_export_keeps_accents(tmp_path):
    data = {"jobs": [{"location": "San José"}]}
    path = tmp_path / "web" / "jobs.json"

    write_export(data, path)

    text = path.read_text(encoding="utf-8")
    assert "José" in text
    assert json.loads(text) == data
