"""SmartRecruiters Posting API: download postings and turn them into Job objects."""

import httpx
from pydantic import ValidationError

from openjobs_cr.http import get_json
from openjobs_cr.models import Company, Job

BASE_URL = "https://api.smartrecruiters.com/v1/companies"
# Not documented, but it is the address the API itself returns as postingUrl
# (with the title appended), and it answers without it.
JOBS_URL = "https://jobs.smartrecruiters.com"
PAGE_SIZE = 100  # the documented maximum


def fetch_smartrecruiters(token: str, client: httpx.Client) -> list:
    """Download every page of a company's public postings, as the API sent them."""
    pages = []
    offset = 0
    while True:
        params = {"limit": PAGE_SIZE, "offset": offset}
        page = get_json(client, f"{BASE_URL}/{token}/postings", params=params)
        pages.append(page)
        offset += len(page.get("content", []))
        # An empty page also stops the loop, in case totalFound is wrong.
        if not page.get("content") or offset >= page.get("totalFound", 0):
            return pages


def normalize_smartrecruiters(raw: list, company: Company) -> list[Job]:
    """Convert the pages of a postings list into jobs, skipping invalid ones."""
    jobs = []
    for page in raw:
        for item in page.get("content", []):
            try:
                jobs.append(_to_job(item, company))
            except (KeyError, ValidationError):
                # One bad posting must not stop the rest. run.py counts the difference.
                continue
    return jobs


def _to_job(item: dict, company: Company) -> Job:
    """Map one SmartRecruiters posting to the Job model."""
    location = item.get("location") or {}
    country = location.get("country")
    return Job(
        source="smartrecruiters",
        source_job_id=item["id"],
        company=company.name,
        title=item.get("name") or "",
        location_raw=_location_text(location),
        country=country.upper() if country else None,
        remote_type=_remote_type(location),
        url=f"{JOBS_URL}/{company.token}/{item['id']}",
        # The list has no description: only the detail endpoint does (see SPEC, V2).
        description_text=None,
        department=(item.get("department") or {}).get("label"),
        published_at=item.get("releasedDate"),
    )


def _location_text(location: dict) -> str | None:
    """Prefer "Heredia, Heredia, Costa Rica"; else build it from the parts."""
    if location.get("fullLocation"):
        return location["fullLocation"]
    parts = [location.get(key) for key in ("city", "region", "country")]
    return ", ".join(part for part in parts if part) or None


def _remote_type(location: dict) -> str:
    """Read the work mode from the remote and hybrid flags."""
    if location.get("remote"):
        return "remote"
    if location.get("hybrid"):
        return "hybrid"
    # Both flags present and false: the job is in an office.
    if "remote" in location and "hybrid" in location:
        return "onsite"
    return "unknown"
