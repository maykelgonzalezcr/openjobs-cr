"""Check that each company's token points to an existing, non-empty job board."""

import time

import httpx

from openjobs_cr.connectors.greenhouse import fetch_greenhouse, fetch_greenhouse_board
from openjobs_cr.models import Company
from openjobs_cr.run import CONFIG_PATH, PAUSE_SECONDS, load_companies, make_client


def verify_company(company: Company, client: httpx.Client) -> str:
    """Return "not found", "empty", "ok, board: '<name>'" or "no check yet"."""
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
    # The board name is shown, not judged: acquisitions and legal names made the check noisy.
    return f"ok, board: {board.get('name')!r}"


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
