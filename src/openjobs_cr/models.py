"""Data models shared by the whole pipeline."""

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, HttpUrl, StringConstraints, field_validator

# Supported recruiting systems. Add a name here when its connector is built.
Ats = Literal["greenhouse", "lever", "ashby", "smartrecruiters", "recruitee"]

# Why a job passed the Costa Rica filter (see filters.py).
LocationMatch = Literal["cr", "latam", "ambiguous"]

# Text with surrounding spaces removed that cannot end up empty.
NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Company(BaseModel):
    """A company from config/companies.yaml and where to find its jobs."""

    # A misspelled key in the YAML must fail loudly instead of being ignored.
    model_config = ConfigDict(extra="forbid")

    name: str
    ats: Ats
    token: str
    careers_url: HttpUrl | None = None  # official careers page: evidence for the token
    verified: date | None = None  # when the token was last confirmed there


class Job(BaseModel):
    """A job opening, in the same shape for every recruiting system."""

    source: Ats
    source_job_id: str
    company: str
    title: NonEmptyText
    location_raw: str | None = None
    country: str | None = None
    remote_type: Literal["remote", "hybrid", "onsite", "unknown"]
    url: HttpUrl
    description_text: str | None = None
    department: str | None = None
    published_at: datetime | None = None
    location_match: LocationMatch | None = None

    @field_validator("published_at")
    @classmethod
    def convert_to_utc(cls, value: datetime | None) -> datetime | None:
        """Store publication times in UTC."""
        if value is None:
            return None
        return value.astimezone(UTC)


class CompanyRun(BaseModel):
    """What happened with one company in one run: a row of the runs table."""

    run_id: str  # shared by every company of the same run
    company_id: int
    started_at: datetime
    finished_at: datetime
    jobs_fetched: int | None = None  # valid jobs the API returned
    jobs_kept: int | None = None  # after the location filter
    jobs_saved: int | None = None
    status: Literal["ok", "error"]
    error: str | None = None
