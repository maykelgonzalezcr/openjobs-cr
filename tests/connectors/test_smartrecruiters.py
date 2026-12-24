import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from openjobs_cr.connectors.smartrecruiters import fetch_smartrecruiters, normalize_smartrecruiters
from openjobs_cr.models import Company, Job

FIXTURE = Path(__file__).parent.parent / "fixtures" / "smartrecruiters_experian.json"
EXPERIAN = Company(name="Experian", ats="smartrecruiters", token="Experian")
CR_JOB = "744000168812241"


@pytest.fixture
def page() -> dict:
    """One real page of Experian postings, trimmed to three."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def jobs_by_id(raw: list) -> dict[str, Job]:
    """Normalize the pages and index the jobs by their SmartRecruiters id."""
    return {job.source_job_id: job for job in normalize_smartrecruiters(raw, EXPERIAN)}


def test_maps_basic_fields(page):
    jobs = jobs_by_id([page])
    job = jobs[CR_JOB]

    assert len(jobs) == 3
    assert job.source == "smartrecruiters"
    assert job.company == "Experian"
    assert job.title == "Gen AI Software Engineer Senior"
    assert job.location_raw == "Heredia, Heredia, Costa Rica"
    assert job.country == "CR"
    assert job.department == "Technology"
    assert str(job.url) == f"https://jobs.smartrecruiters.com/Experian/{CR_JOB}"


def test_published_at_in_utc(page):
    job = jobs_by_id([page])[CR_JOB]

    assert job.published_at == datetime(2026, 12, 23, 21, 12, 16, 718000, tzinfo=UTC)


@pytest.mark.parametrize(
    "flags, expected",
    [
        ({"remote": True, "hybrid": False}, "remote"),
        ({"remote": False, "hybrid": True}, "hybrid"),
        ({"remote": False, "hybrid": False}, "onsite"),
        ({}, "unknown"),
    ],
)
def test_remote_type_from_flags(page, flags, expected):
    location = page["content"][0]["location"]
    location.pop("remote")
    location.pop("hybrid")
    location.update(flags)

    assert jobs_by_id([page])[CR_JOB].remote_type == expected


def test_reads_every_page(page):
    first = {**page, "content": page["content"][:1]}
    second = {**page, "offset": 1, "content": page["content"][1:]}

    assert len(normalize_smartrecruiters([first, second], EXPERIAN)) == 3


def test_invalid_job_is_skipped(page):
    del page["content"][0]["id"]

    assert len(normalize_smartrecruiters([page], EXPERIAN)) == 2


def paging_client(total: int, sizes: list[int], requests: list[httpx.Request]) -> httpx.Client:
    """A fake API that answers page i with sizes[i] postings and the given totalFound."""

    def handler(request: httpx.Request) -> httpx.Response:
        size = sizes[len(requests)]
        requests.append(request)
        content = [{"id": str(n)} for n in range(size)]
        return httpx.Response(200, json={"totalFound": total, "content": content})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_follows_offset_until_total():
    requests: list[httpx.Request] = []

    pages = fetch_smartrecruiters("Experian", paging_client(150, [100, 50], requests))

    assert len(pages) == 2
    assert [r.url.params["offset"] for r in requests] == ["0", "100"]
    assert all(r.url.params["limit"] == "100" for r in requests)
    assert requests[0].url.path == "/v1/companies/Experian/postings"


def test_fetch_stops_on_empty_page():
    requests: list[httpx.Request] = []

    pages = fetch_smartrecruiters("Experian", paging_client(500, [100, 0], requests))

    assert len(pages) == 2
    assert len(requests) == 2
