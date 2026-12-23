import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from openjobs_cr.db import init_db
from openjobs_cr.models import Company
from openjobs_cr.run import make_client, run_company

FIXTURE = Path(__file__).parent / "fixtures" / "greenhouse_ebanx.json"
EBANX = Company(name="EBANX", ats="greenhouse", token="ebanx")
TODAY = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    """An empty in-memory database with the schema created."""
    connection = sqlite3.connect(":memory:")
    init_db(connection)
    yield connection
    connection.close()


@pytest.fixture
def raw() -> dict:
    """A real Greenhouse response for EBANX, trimmed to four jobs."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def fake_client(body: dict) -> httpx.Client:
    """A client that never uses the network: it always answers 200 with this body."""
    return httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body)))


def test_run_company_saves_only_costa_rica_jobs(conn, raw, tmp_path):
    saved = run_company(EBANX, fake_client(raw), conn, tmp_path, TODAY)

    rows = conn.execute("SELECT location_raw, location_match FROM jobs").fetchall()
    assert saved == 1
    assert rows == [("Costa Rica", "cr")]


def test_run_company_keeps_raw_json(conn, raw, tmp_path):
    run_company(EBANX, fake_client(raw), conn, tmp_path, TODAY)

    raw_file = tmp_path / "2026-12-20" / "greenhouse" / "ebanx.json"
    assert json.loads(raw_file.read_text(encoding="utf-8")) == raw


def test_client_identifies_itself():
    with make_client() as client:
        assert client.headers["User-Agent"].startswith("openjobs-cr/")
