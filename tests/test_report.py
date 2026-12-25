import sqlite3
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest

from openjobs_cr.db import close_missing, init_db, record_run, save_jobs, upsert_company
from openjobs_cr.models import Company, CompanyRun, Job
from openjobs_cr.report import build_report, write_report

EBANX = Company(name="EBANX", ats="greenhouse", token="ebanx")
RUN = datetime(2026, 12, 25, 12, 17, tzinfo=UTC)
YESTERDAY = datetime(2026, 12, 24, 12, 17, tzinfo=UTC)
DAY_BEFORE = datetime(2026, 12, 23, 12, 17, tzinfo=UTC)
RUN_ID = RUN.isoformat()


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    """An empty in-memory database with the schema created."""
    connection = sqlite3.connect(":memory:")
    init_db(connection)
    yield connection
    connection.close()


def make_job(source_job_id: str, match: str = "cr") -> Job:
    """A valid EBANX job titled "Job <id>" that passed the filter as `match`."""
    return Job(
        source="greenhouse",
        source_job_id=source_job_id,
        company="EBANX",
        title=f"Job {source_job_id}",
        location_raw="Costa Rica",
        remote_type="remote",
        url=f"https://example.com/jobs/{source_job_id}",
        location_match=match,
    )


def make_run(company_id: int, **fields) -> CompanyRun:
    """A run row for this run, ok by default; fields override the defaults."""
    values = {
        "run_id": RUN_ID,
        "company_id": company_id,
        "started_at": RUN,
        "finished_at": RUN,
        "status": "ok",
        "jobs_fetched": 10,
        "jobs_kept": 1,
        "jobs_saved": 1,
    }
    return CompanyRun(**(values | fields))


def section(report: str, heading: str) -> str:
    """The text under a "## heading", up to the next section."""
    start = report.index(f"## {heading}")
    end = report.find("\n## ", start + 1)
    return report[start:] if end == -1 else report[start:end]


def test_header_shows_costa_rica_time(conn):
    report = build_report(conn, RUN_ID)

    assert report.startswith("# OpenJobs CR – 2026-12-25")
    assert "6:17 a.m. Costa Rica time" in report


def test_summary_counts_open_jobs_by_match(conn):
    company_id = upsert_company(conn, EBANX)
    jobs = [make_job("1"), make_job("2"), make_job("3", "latam"), make_job("4", "ambiguous")]
    save_jobs(conn, jobs, company_id, now=RUN)

    report = build_report(conn, RUN_ID)

    assert "4 (cr 2 · latam 1 · ambiguous 1)" in section(report, "Summary")


def test_lists_new_jobs_with_link(conn):
    company_id = upsert_company(conn, EBANX)
    save_jobs(conn, [make_job("1")], company_id, now=YESTERDAY)
    save_jobs(conn, [make_job("1"), make_job("2")], company_id, now=RUN)

    new = section(build_report(conn, RUN_ID), "New jobs")

    assert "Job 2" in new
    assert "[open](https://example.com/jobs/2)" in new
    assert "Job 1" not in new


def test_lists_jobs_closed_today(conn):
    company_id = upsert_company(conn, EBANX)
    save_jobs(conn, [make_job("C")], company_id, now=DAY_BEFORE)
    save_jobs(conn, [make_job("A"), make_job("B")], company_id, now=YESTERDAY)
    close_missing(conn, company_id, now=YESTERDAY)  # C closes yesterday
    save_jobs(conn, [make_job("B")], company_id, now=RUN)
    close_missing(conn, company_id, now=RUN)  # A closes today

    closed = section(build_report(conn, RUN_ID), "Closed jobs")

    assert "Job A" in closed
    assert "Job C" not in closed


def test_lists_companies_with_errors(conn):
    company_id = upsert_company(conn, EBANX)
    error = "Client error '404 Not Found'"
    record_run(conn, make_run(company_id, status="error", error=error, jobs_fetched=None))

    errors = section(build_report(conn, RUN_ID), "Companies with errors")

    assert f"EBANX: {error}" in errors


def test_warns_about_empty_answers(conn):
    company_id = upsert_company(conn, EBANX)
    save_jobs(conn, [make_job("1"), make_job("2")], company_id, now=YESTERDAY)
    record_run(conn, make_run(company_id, jobs_fetched=0, jobs_kept=0, jobs_saved=0))

    warnings = section(build_report(conn, RUN_ID), "Warnings")

    assert "EBANX returned 0 jobs but has 2 open" in warnings


def test_flags_inconsistent_counts(conn):
    company_id = upsert_company(conn, EBANX)
    record_run(conn, make_run(company_id, jobs_kept=3, jobs_saved=2))

    warnings = section(build_report(conn, RUN_ID), "Warnings")

    assert "EBANX kept 3 jobs but saved 2" in warnings


def test_empty_sections_say_none(conn):
    report = build_report(conn, RUN_ID)

    for heading in ("New jobs", "Closed jobs", "Warnings", "Companies with errors"):
        assert "None." in section(report, heading)


def test_write_report_creates_dated_file(tmp_path):
    path = write_report("# Report\n", tmp_path / "reports", date(2026, 12, 25))

    assert path == tmp_path / "reports" / "2026-12-25.md"
    assert path.read_text(encoding="utf-8") == "# Report\n"


def test_error_shows_only_first_line(conn):
    company_id = upsert_company(conn, EBANX)
    error = "Client error '404 Not Found'\nFor more information check: https://example.com"
    record_run(conn, make_run(company_id, status="error", error=error, jobs_fetched=None))

    errors = section(build_report(conn, RUN_ID), "Companies with errors")

    assert "- EBANX: Client error '404 Not Found'\n" in errors
    assert "For more information" not in errors
