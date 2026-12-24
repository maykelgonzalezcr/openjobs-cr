"""Lever Postings API: download postings and turn them into Job objects."""

from datetime import UTC, datetime

import httpx
from pydantic import ValidationError

from openjobs_cr.http import get_json
from openjobs_cr.models import Company, Job
from openjobs_cr.text import html_to_text

BASE_URL = "https://api.lever.co/v0/postings"

# Lever's docs say "on-site", but the live API answers "onsite": accept both.
WORKPLACE_TYPES = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite", "on-site": "onsite"}


def fetch_lever(token: str, client: httpx.Client) -> list:
    """Download every published posting of a Lever site (a JSON list)."""
    return get_json(client, f"{BASE_URL}/{token}", params={"mode": "json"})


def normalize_lever(raw: list, company: Company) -> list[Job]:
    """Convert a Lever postings list into jobs, skipping invalid ones."""
    jobs = []
    for item in raw:
        try:
            jobs.append(_to_job(item, company))
        except (KeyError, ValidationError):
            # One bad posting must not stop the rest. run.py counts the difference.
            continue
    return jobs


def _to_job(item: dict, company: Company) -> Job:
    """Map one Lever posting to the Job model."""
    categories = item.get("categories") or {}
    created_ms = item.get("createdAt")
    return Job(
        source="lever",
        source_job_id=item["id"],
        company=company.name,
        title=item.get("text") or "",
        location_raw=categories.get("location"),
        country=item.get("country"),
        remote_type=WORKPLACE_TYPES.get(item.get("workplaceType") or "", "unknown"),
        url=item["hostedUrl"],
        description_text=_description(item),
        department=categories.get("department"),
        # createdAt counts milliseconds since 1970 (Unix time).
        published_at=datetime.fromtimestamp(created_ms / 1000, UTC) if created_ms else None,
    )


def _description(item: dict) -> str | None:
    """Plain description plus the lists (requirements, responsibilities) as text."""
    parts = [item.get("descriptionPlain") or ""]
    for section in item.get("lists") or []:
        parts.append(section.get("text") or "")
        parts.append(html_to_text(section.get("content")) or "")
    text = "\n".join(part.strip() for part in parts if part.strip())
    return text or None
