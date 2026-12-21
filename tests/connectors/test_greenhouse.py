import json
from pathlib import Path

import pytest

from openjobs_cr.connectors.greenhouse import normalize_greenhouse
from openjobs_cr.models import Company, Job

FIXTURE = Path(__file__).parent.parent / "fixtures" / "greenhouse_ebanx.json"
EBANX = Company(name="EBANX", ats="greenhouse", token="ebanx")


@pytest.fixture
def raw() -> dict:
    """A real Greenhouse response for EBANX, trimmed to four jobs."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def jobs_by_id(raw: dict) -> dict[str, Job]:
    """Normalize the response and index the jobs by their Greenhouse id."""
    return {job.source_job_id: job for job in normalize_greenhouse(raw, EBANX)}


def test_maps_basic_fields(raw):
    jobs = jobs_by_id(raw)
    job = jobs["8217209003"]

    assert len(jobs) == 4
    assert job.source == "greenhouse"
    assert job.company == "EBANX"
    assert job.title == "Payments Performance & Operations Specialist"
    assert job.location_raw == "Costa Rica"
    assert job.department == "Operations"
    assert str(job.url) == "https://job-boards.greenhouse.io/ebanx/jobs/8217209003"


def test_published_at_comes_from_first_published_in_utc(raw):
    job = jobs_by_id(raw)["8217209003"]

    assert job.published_at.isoformat() == "2026-12-10T18:32:11+00:00"


def test_description_has_no_html(raw):
    for job in jobs_by_id(raw).values():
        assert job.description_text
        assert "<" not in job.description_text
        assert "&lt;" not in job.description_text
        assert "&gt;" not in job.description_text


def test_remote_type_comes_from_location(raw):
    jobs = jobs_by_id(raw)

    assert jobs["7566225003"].remote_type == "remote"  # "Buenos Aires | Remote "
    assert jobs["7801102003"].remote_type == "onsite"  # "Curitiba | On-site"
    assert jobs["8217209003"].remote_type == "unknown"  # "Costa Rica"


def test_title_is_stripped(raw):
    job = jobs_by_id(raw)["7801102003"]

    assert job.title == "Senior Software Engineer"


def test_invalid_job_is_skipped(raw):
    raw["jobs"][0]["title"] = "   "

    jobs = jobs_by_id(raw)

    assert len(jobs) == 3
    assert "8217209003" not in jobs
