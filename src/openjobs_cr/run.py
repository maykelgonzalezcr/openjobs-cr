"""Run the pipeline: download, keep the raw answer, normalize, filter and save."""

import json
import sqlite3
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import httpx

from openjobs_cr import __version__
from openjobs_cr.connectors.greenhouse import fetch_greenhouse, normalize_greenhouse
from openjobs_cr.db import save_jobs, upsert_company
from openjobs_cr.filters import apply_filter
from openjobs_cr.models import Company, Job

Fetch = Callable[[str, httpx.Client], dict]
Normalize = Callable[[dict, Company], list[Job]]

# Which functions handle each recruiting system. Add a line per new connector.
CONNECTORS: dict[str, tuple[Fetch, Normalize]] = {
    "greenhouse": (fetch_greenhouse, normalize_greenhouse),
}


def make_client() -> httpx.Client:
    """An HTTP client that tells the APIs who is calling."""
    return httpx.Client(headers={"User-Agent": f"openjobs-cr/{__version__}"})


def run_company(
    company: Company, client: httpx.Client, conn: sqlite3.Connection, raw_dir: Path, now: datetime
) -> int:
    """Process one company end to end and return how many jobs were saved."""
    fetch, normalize = CONNECTORS[company.ats]
    raw = fetch(company.token, client)
    _save_raw(raw, raw_dir / now.date().isoformat() / company.ats / f"{company.token}.json")
    jobs = apply_filter(normalize(raw, company))
    company_id = upsert_company(conn, company)
    return save_jobs(conn, jobs, company_id, now)


def _save_raw(raw: dict, path: Path) -> None:
    """Write the API answer as it came, so it can be processed again later."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
