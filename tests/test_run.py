import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from openjobs_cr.db import init_db
from openjobs_cr.models import Company
from openjobs_cr.run import load_companies, make_client, run_all, run_company

FIXTURE = Path(__file__).parent / "fixtures" / "greenhouse_ebanx.json"
EBANX = Company(name="EBANX", ats="greenhouse", token="ebanx")
TODAY = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
TOMORROW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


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
    run = run_company(EBANX, fake_client(raw), conn, tmp_path, TODAY)

    rows = conn.execute("SELECT location_raw, location_match FROM jobs").fetchall()
    assert run.jobs_saved == 1
    assert rows == [("Costa Rica", "cr")]


def test_run_company_keeps_raw_json(conn, raw, tmp_path):
    run_company(EBANX, fake_client(raw), conn, tmp_path, TODAY)

    raw_file = tmp_path / "2026-12-20" / "greenhouse" / "ebanx.json"
    assert json.loads(raw_file.read_text(encoding="utf-8")) == raw


def test_client_identifies_itself():
    with make_client() as client:
        assert client.headers["User-Agent"].startswith("openjobs-cr/")


@pytest.fixture
def waits(monkeypatch) -> list[float]:
    """Replace time.sleep so tests do not wait; return the waits it was asked for."""
    recorded: list[float] = []
    monkeypatch.setattr("time.sleep", recorded.append)
    return recorded


def client_by_token(raw: dict, requests: list[httpx.Request]) -> httpx.Client:
    """A client that answers 404 for the board "broken" and the EBANX response otherwise."""

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if "/broken/" in request.url.path:
            return httpx.Response(404)
        return httpx.Response(200, json=raw)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_load_companies_reads_yaml(tmp_path):
    config = tmp_path / "companies.yaml"
    config.write_text(
        "companies:\n"
        "  - {name: EBANX, ats: greenhouse, token: ebanx}\n"
        "  - {name: Bluelight, ats: lever, token: bluelight}\n",
        encoding="utf-8",
    )

    companies = load_companies(config)

    assert companies == [
        Company(name="EBANX", ats="greenhouse", token="ebanx"),
        Company(name="Bluelight", ats="lever", token="bluelight"),
    ]


def test_run_all_pauses_between_companies(conn, raw, tmp_path, waits):
    companies = [EBANX, Company(name="Other", ats="greenhouse", token="other")]

    run_all(companies, client_by_token(raw, []), conn, tmp_path, TODAY)

    assert waits == [1]


def test_one_failing_company_does_not_stop_the_rest(conn, raw, tmp_path, waits):
    broken = Company(name="Broken", ats="greenhouse", token="broken")

    summary = run_all([broken, EBANX], client_by_token(raw, []), conn, tmp_path, TODAY)

    assert summary["Broken"].startswith("error")
    assert summary["EBANX"] == 1


def test_companies_without_connector_are_skipped(conn, raw, tmp_path, waits):
    requests: list[httpx.Request] = []
    recruitee = Company(name="First Factory", ats="recruitee", token="firstfactory")

    summary = run_all([recruitee], client_by_token(raw, requests), conn, tmp_path, TODAY)

    assert summary == {"First Factory": "skipped"}
    assert requests == []


def test_failed_fetch_closes_nothing(conn, raw, tmp_path, waits):
    run_company(EBANX, fake_client(raw), conn, tmp_path, TODAY)
    failing = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(500)))

    with pytest.raises(httpx.HTTPStatusError):
        run_company(EBANX, failing, conn, tmp_path, TOMORROW)

    open_jobs = conn.execute("SELECT COUNT(*) FROM jobs WHERE closed_at IS NULL").fetchone()[0]
    assert open_jobs == 1


def run_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Every row of the runs table, readable by column name."""
    conn.row_factory = sqlite3.Row
    return conn.execute("SELECT * FROM runs ORDER BY id").fetchall()


def test_successful_company_records_run(conn, raw, tmp_path, waits):
    run_all([EBANX], client_by_token(raw, []), conn, tmp_path, TODAY)

    [row] = run_rows(conn)
    assert row["run_id"] == TODAY.isoformat()
    assert row["status"] == "ok"
    assert (row["jobs_fetched"], row["jobs_kept"], row["jobs_saved"]) == (4, 1, 1)
    assert row["error"] is None
    assert row["started_at"] <= row["finished_at"]


def test_failed_company_records_error(conn, raw, tmp_path, waits):
    broken = Company(name="Broken", ats="greenhouse", token="broken")

    run_all([broken], client_by_token(raw, []), conn, tmp_path, TODAY)

    [row] = run_rows(conn)
    assert row["status"] == "error"
    assert "404" in row["error"]
    assert (row["jobs_fetched"], row["jobs_kept"], row["jobs_saved"]) == (None, None, None)


def test_rows_of_one_run_share_run_id(conn, raw, tmp_path, waits):
    other = Company(name="Other", ats="greenhouse", token="other")

    run_all([EBANX, other], client_by_token(raw, []), conn, tmp_path, TODAY)

    assert {row["run_id"] for row in run_rows(conn)} == {TODAY.isoformat()}
    assert len(run_rows(conn)) == 2


def test_skipped_company_records_nothing(conn, raw, tmp_path, waits):
    recruitee = Company(name="First Factory", ats="recruitee", token="firstfactory")

    run_all([recruitee], client_by_token(raw, []), conn, tmp_path, TODAY)

    assert run_rows(conn) == []


DAY_3 = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
EMPTY = {"jobs": []}


def open_job_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM jobs WHERE closed_at IS NULL").fetchone()[0]


def test_first_empty_response_closes_nothing(conn, raw, tmp_path, waits):
    run_all([EBANX], fake_client(raw), conn, tmp_path, TODAY)

    run_all([EBANX], fake_client(EMPTY), conn, tmp_path, TOMORROW)

    assert open_job_count(conn) == 1


def test_second_empty_response_closes_jobs(conn, raw, tmp_path, waits):
    run_all([EBANX], fake_client(raw), conn, tmp_path, TODAY)
    run_all([EBANX], fake_client(EMPTY), conn, tmp_path, TOMORROW)

    run_all([EBANX], fake_client(EMPTY), conn, tmp_path, DAY_3)

    closed_at = conn.execute("SELECT closed_at FROM jobs").fetchone()[0]
    assert closed_at == DAY_3.isoformat()


def test_answer_without_cr_jobs_closes_at_once(conn, raw, tmp_path, waits):
    run_all([EBANX], fake_client(raw), conn, tmp_path, TODAY)
    others = {**raw, "jobs": [j for j in raw["jobs"] if j["location"]["name"] != "Costa Rica"]}

    run_all([EBANX], fake_client(others), conn, tmp_path, TOMORROW)

    assert len(others["jobs"]) == 3
    assert open_job_count(conn) == 0
