"""Run the pipeline: download, keep the raw answer, normalize, filter and save."""

import json
import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
import yaml

from openjobs_cr import __version__
from openjobs_cr.connectors.greenhouse import fetch_greenhouse, normalize_greenhouse
from openjobs_cr.connectors.lever import fetch_lever, normalize_lever
from openjobs_cr.connectors.smartrecruiters import (
    fetch_smartrecruiters,
    normalize_smartrecruiters,
)
from openjobs_cr.db import (
    close_missing,
    init_db,
    last_fetched,
    record_run,
    save_jobs,
    upsert_company,
)
from openjobs_cr.export import build_export, write_export
from openjobs_cr.filters import apply_filter
from openjobs_cr.models import Company, CompanyRun, Job
from openjobs_cr.report import COSTA_RICA, build_report, write_report

Fetch = Callable[[str, httpx.Client], dict | list]
Normalize = Callable[[dict | list, Company], list[Job]]

CONFIG_PATH = Path("config/companies.yaml")
DB_PATH = Path("data/openjobs.db")
RAW_DIR = Path("data/raw")
REPORTS_DIR = Path("reports")
EXPORT_PATH = Path("web/jobs.json")
PAUSE_SECONDS = 1  # between companies, to be polite with the APIs

# Which functions handle each recruiting system. Add a line per new connector.
CONNECTORS: dict[str, tuple[Fetch, Normalize]] = {
    "greenhouse": (fetch_greenhouse, normalize_greenhouse),
    "lever": (fetch_lever, normalize_lever),
    "smartrecruiters": (fetch_smartrecruiters, normalize_smartrecruiters),
}


def load_companies(path: Path) -> list[Company]:
    """Read the companies to follow from the YAML config."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [Company(**entry) for entry in data["companies"]]


def make_client() -> httpx.Client:
    """An HTTP client that tells the APIs who is calling."""
    return httpx.Client(headers={"User-Agent": f"openjobs-cr/{__version__}"})


def run_company(
    company: Company, client: httpx.Client, conn: sqlite3.Connection, raw_dir: Path, now: datetime
) -> CompanyRun:
    """Process one company end to end and return what happened."""
    started_at = datetime.now(UTC)
    fetch, normalize = CONNECTORS[company.ats]
    raw = fetch(company.token, client)
    _save_raw(raw, raw_dir / now.date().isoformat() / company.ats / f"{company.token}.json")
    fetched = normalize(raw, company)
    kept = apply_filter(fetched)
    company_id = upsert_company(conn, company)
    saved = save_jobs(conn, kept, company_id, now)
    # Only reached when the fetch worked: a failing company closes nothing.
    # An empty answer may be a glitch, so jobs close only on the second one in a row.
    if fetched or last_fetched(conn, company_id) == 0:
        close_missing(conn, company_id, now)
    return CompanyRun(
        run_id=now.isoformat(),
        company_id=company_id,
        started_at=started_at,
        finished_at=datetime.now(UTC),
        jobs_fetched=len(fetched),
        jobs_kept=len(kept),
        jobs_saved=saved,
        status="ok",
    )


def _save_raw(raw: dict | list, path: Path) -> None:
    """Write the API answer as it came, so it can be processed again later."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")


def run_all(
    companies: list[Company],
    client: httpx.Client,
    conn: sqlite3.Connection,
    raw_dir: Path,
    now: datetime,
) -> dict[str, int | str]:
    """Process every company; one failure does not stop the rest."""
    summary: dict[str, int | str] = {}
    fetched_before = False
    for company in companies:
        if company.ats not in CONNECTORS:
            summary[company.name] = "skipped"  # connector not built yet
            continue
        if fetched_before:
            time.sleep(PAUSE_SECONDS)
        fetched_before = True
        started_at = datetime.now(UTC)
        try:
            run = run_company(company, client, conn, raw_dir, now)
            summary[company.name] = run.jobs_saved
        except httpx.HTTPError as error:
            run = CompanyRun(
                run_id=now.isoformat(),
                company_id=upsert_company(conn, company),
                started_at=started_at,
                finished_at=datetime.now(UTC),
                status="error",
                error=str(error),
            )
            summary[company.name] = f"error: {error}"
        record_run(conn, run)
    return summary


def main() -> None:
    """Run the whole pipeline once and print what happened with each company."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)
    now = datetime.now(UTC)
    with make_client() as client:
        summary = run_all(load_companies(CONFIG_PATH), client, conn, RAW_DIR, now)
    report = build_report(conn, now.isoformat())
    write_export(build_export(conn, now), EXPORT_PATH)
    conn.close()
    for name, result in summary.items():
        print(f"{name}: {result}")
    print(f"Report: {write_report(report, REPORTS_DIR, now.astimezone(COSTA_RICA).date())}")


if __name__ == "__main__":
    main()
