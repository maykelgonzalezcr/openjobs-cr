from datetime import date, datetime

import pytest
from pydantic import ValidationError

from openjobs_cr.models import Company, Job

MINIMAL_JOB = {
    "source": "greenhouse",
    "source_job_id": "123",
    "company": "EBANX",
    "title": "Data Engineer",
    "remote_type": "unknown",
    "url": "https://example.com/jobs/123",
}


def test_company_optional_fields_default_to_none():
    company = Company(name="EBANX", ats="greenhouse", token="ebanx")

    assert company.name == "EBANX"
    assert company.target_group is None
    assert company.priority is None


def test_company_keeps_evidence():
    company = Company(
        name="EBANX",
        ats="greenhouse",
        token="ebanx",
        careers_url="https://www.ebanx.com/en/careers/",
        verified="2026-12-23",
    )

    assert str(company.careers_url) == "https://www.ebanx.com/en/careers/"
    assert company.verified == date(2026, 12, 23)


def test_company_rejects_unknown_ats():
    with pytest.raises(ValidationError):
        Company(name="EBANX", ats="linkedin", token="ebanx")


def test_company_rejects_misspelled_field():
    with pytest.raises(ValidationError):
        Company(name="EBANX", ats="greenhouse", token="ebanx", target_gruop="A")


def test_job_optional_fields_default_to_none():
    job = Job(**MINIMAL_JOB)

    assert job.title == "Data Engineer"
    assert job.location_raw is None
    assert job.country is None
    assert job.description_text is None
    assert job.department is None
    assert job.published_at is None
    assert job.location_match is None


def test_job_title_is_stripped():
    job = Job(**{**MINIMAL_JOB, "title": "  Data Engineer "})

    assert job.title == "Data Engineer"


def test_job_rejects_blank_title():
    with pytest.raises(ValidationError):
        Job(**{**MINIMAL_JOB, "title": "   "})


def test_job_published_at_is_converted_to_utc():
    costa_rica_time = datetime.fromisoformat("2026-12-20T06:00:00-06:00")

    job = Job(**{**MINIMAL_JOB, "published_at": costa_rica_time})

    assert job.published_at.isoformat() == "2026-12-20T12:00:00+00:00"
