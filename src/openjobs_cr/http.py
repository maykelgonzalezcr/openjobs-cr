"""HTTP helper shared by all connectors: GET a JSON document with retries."""

import time

import httpx

TIMEOUT_SECONDS = 20
RETRY_WAITS = (1, 2, 4)  # seconds before each retry


def get_json(client: httpx.Client, url: str, params: dict | None = None) -> dict | list:
    """GET a URL and return its JSON, retrying temporary failures."""
    for wait in RETRY_WAITS:
        try:
            response = client.get(url, params=params, timeout=TIMEOUT_SECONDS)
        except httpx.TransportError:
            pass  # No answer at all (timeout, connection dropped): try again.
        else:
            if not _is_temporary(response.status_code):
                return _json_or_raise(response)
        time.sleep(wait)
    # Last attempt: whatever goes wrong now reaches the caller.
    return _json_or_raise(client.get(url, params=params, timeout=TIMEOUT_SECONDS))


def _is_temporary(status: int) -> bool:
    """Too many requests (429) and server errors (5xx) may work later."""
    return status == 429 or status >= 500


def _json_or_raise(response: httpx.Response) -> dict | list:
    """Return the JSON body, or raise if the status is an error."""
    response.raise_for_status()
    return response.json()
