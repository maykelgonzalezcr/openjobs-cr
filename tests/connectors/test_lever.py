import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from openjobs_cr.connectors.lever import fetch_lever, normalize_lever
from openjobs_cr.models import Company, Job

FIXTURE = Path(__file__).parent.parent / "fixtures" / "lever_freebalance.json"
FREEBALANCE = Company(name="FreeBalance", ats="lever", token="freebalance.com")
CR_JOB = "00ba14db-9d25-489f-8f10-a4e21a5adca1"


@pytest.fixture
def raw() -> list:
    """A real Lever response for FreeBalance, trimmed to four postings."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def jobs_by_id(raw: list) -> dict[str, Job]:
    """Normalize the response and index the jobs by their Lever id."""
    return {job.source_job_id: job for job in normalize_lever(raw, FREEBALANCE)}


def test_maps_basic_fields(raw):
    jobs = jobs_by_id(raw)
    job = jobs[CR_JOB]

    assert len(jobs) == 4
    assert job.source == "lever"
    assert job.company == "FreeBalance"
    assert job.title == "Professional Services Consultant - Treasury"
    assert job.location_raw == "San Jose, Costa Rica"
    assert job.country == "CR"
    assert job.department == "Professional Services & Support"
    assert str(job.url) == f"https://jobs.lever.co/freebalance.com/{CR_JOB}"


def test_published_at_comes_from_created_at_in_utc(raw):
    job = jobs_by_id(raw)[CR_JOB]

    assert job.published_at == datetime(2026, 9, 24, 19, 21, 11, 366000, tzinfo=UTC)


@pytest.mark.parametrize(
    "workplace_type, expected",
    [
        ("onsite", "onsite"),
        ("on-site", "onsite"),
        ("remote", "remote"),
        ("hybrid", "hybrid"),
        ("unspecified", "unknown"),
        (None, "unknown"),
    ],
)
def test_remote_type_from_workplace_type(raw, workplace_type, expected):
    raw[0]["workplaceType"] = workplace_type

    assert jobs_by_id(raw)[CR_JOB].remote_type == expected


def test_description_includes_lists_as_text(raw):
    description = jobs_by_id(raw)[CR_JOB].description_text

    assert description.startswith("FreeBalance is looking for")
    assert "University degree in Accounting, Finance" in description
    assert "<" not in description


def test_missing_country_is_none(raw):
    general = jobs_by_id(raw)["f23b8609-2caf-4140-8e38-641b2d3f83ec"]

    assert general.location_raw == "Any Location"
    assert general.country is None


def test_invalid_job_is_skipped(raw):
    del raw[0]["hostedUrl"]

    assert len(normalize_lever(raw, FREEBALANCE)) == 3


def test_fetch_calls_postings_url():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=[{"id": "1"}])

    data = fetch_lever("freebalance.com", httpx.Client(transport=httpx.MockTransport(handler)))

    assert data == [{"id": "1"}]
    assert str(requests[0].url) == "https://api.lever.co/v0/postings/freebalance.com?mode=json"
