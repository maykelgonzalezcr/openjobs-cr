import httpx

from openjobs_cr.models import Company
from openjobs_cr.verify import verify_company

EBANX = Company(name="EBANX", ats="greenhouse", token="ebanx")


def fake_client(board_status: int = 200, board_name: str = "EBANX", jobs: int = 1) -> httpx.Client:
    """A client that never uses the network: it answers for a board and its job list."""

    def handler(request: httpx.Request) -> httpx.Response:
        if board_status != 200:
            return httpx.Response(board_status)
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json={"jobs": [{"id": n} for n in range(jobs)]})
        return httpx.Response(200, json={"name": board_name, "content": ""})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_unknown_board_is_not_found():
    assert verify_company(EBANX, fake_client(board_status=404)) == "not found"


def test_empty_board_is_flagged():
    assert verify_company(EBANX, fake_client(jobs=0)) == "empty"


def test_board_of_another_name_is_flagged():
    singlestore = Company(name="SingleStore", ats="greenhouse", token="singlestore-indeed")

    status = verify_company(singlestore, fake_client(board_name="Indeed Partner Board"))

    assert status.startswith("name mismatch")


def test_matching_board_is_ok():
    assert verify_company(EBANX, fake_client(board_name="EBANX Ltd")) == "ok"
