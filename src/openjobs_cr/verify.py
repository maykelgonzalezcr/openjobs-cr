"""Check that each company's token points to the right, non-empty job board."""

import time

import httpx

from openjobs_cr.connectors.greenhouse import fetch_greenhouse, fetch_greenhouse_board
from openjobs_cr.models import Company
from openjobs_cr.run import CONFIG_PATH, PAUSE_SECONDS, load_companies, make_client


def verify_company(company: Company, client: httpx.Client) -> str:
    """Return "ok", "not found", "empty", "name mismatch: ..." or "no check yet"."""
    if company.ats != "greenhouse":
        return "no check yet"
    try:
        board = fetch_greenhouse_board(company.token, client)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 404:
            return "not found"
        raise
    if not fetch_greenhouse(company.token, client).get("jobs"):
        return "empty"
    if not _same_name(company.name, board.get("name") or ""):
        return f"name mismatch: board is {board.get('name')!r}"
    return "ok"


def _same_name(ours: str, theirs: str) -> bool:
    """Loose match: one name contains the other, ignoring case ("EBANX" and "EBANX Ltd")."""
    ours, theirs = ours.casefold(), theirs.casefold()
    return bool(theirs) and (ours in theirs or theirs in ours)


def main() -> None:
    """Print the status of every company in the config."""
    with make_client() as client:
        for company in load_companies(CONFIG_PATH):
            try:
                status = verify_company(company, client)
            except httpx.HTTPError as error:
                status = f"error: {error}"
            print(f"{company.name} ({company.ats}/{company.token}): {status}")
            time.sleep(PAUSE_SECONDS)


if __name__ == "__main__":
    main()
