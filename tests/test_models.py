import pytest
from pydantic import ValidationError

from openjobs_cr.models import Company


def test_company_optional_fields_default_to_none():
    company = Company(name="EBANX", ats="greenhouse", token="ebanx")

    assert company.name == "EBANX"
    assert company.target_group is None
    assert company.priority is None


def test_company_rejects_unknown_ats():
    with pytest.raises(ValidationError):
        Company(name="EBANX", ats="linkedin", token="ebanx")
