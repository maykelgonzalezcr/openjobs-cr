import pytest

from openjobs_cr.filters import apply_filter, classify_location
from openjobs_cr.models import Job


def make_job(location: str | None, remote_type: str = "unknown", country: str | None = None) -> Job:
    """A valid job with the given location data."""
    return Job(
        source="greenhouse",
        source_job_id="1",
        company="EBANX",
        title="Data Engineer",
        location_raw=location,
        remote_type=remote_type,
        country=country,
        url="https://example.com/jobs/1",
    )


@pytest.mark.parametrize(
    ("location", "remote_type", "expected"),
    [
        # Costa Rica
        ("San José, Costa Rica", "unknown", "cr"),
        ("Costa Rica", "unknown", "cr"),
        ("Heredia", "unknown", "cr"),
        ("Escazú, CR", "onsite", "cr"),
        ("Remote | Costa Rica, Mexico", "remote", "cr"),
        ("Alajuela | Hybrid", "hybrid", "cr"),
        ("Heredia | On-site", "onsite", "cr"),
        # Remote for Latin America
        ("Remote - LATAM", "remote", "latam"),
        ("Latin America", "unknown", "latam"),
        ("Argentina; Chile; Latin America; Mexico", "unknown", "latam"),
        ("Latin America", "hybrid", None),
        # Ambiguous
        ("San José", "unknown", "ambiguous"),
        ("Cartago", "unknown", "ambiguous"),
        ("San José | Hybrid", "hybrid", "ambiguous"),
        ("Remote", "remote", "ambiguous"),
        ("", "unknown", "ambiguous"),
        (None, "unknown", "ambiguous"),
        # Discarded
        ("San Jose, CA", "unknown", None),
        ("Cartago, Colombia", "unknown", None),
        ("Bogotá", "unknown", None),
        ("CRM", "unknown", None),
        ("LATAM", "onsite", None),
    ],
)
def test_classify_location(location, remote_type, expected):
    assert classify_location(make_job(location, remote_type)) == expected


def test_country_from_api_cr_wins_over_text():
    assert classify_location(make_job("Bogotá", country="CR")) == "cr"


@pytest.mark.parametrize(
    "location, remote_type, country, expected",
    [
        ("Any Location, Caribbean and Latin America", "remote", "US", "latam"),
        ("Remote - LATAM", "remote", "BR", "latam"),
        ("Latin America", "onsite", "US", None),
        ("San Jose", "unknown", "US", None),
        ("Bogotá", "unknown", "BR", None),
    ],
)
def test_country_from_api_other_only_passes_as_latam(location, remote_type, country, expected):
    assert classify_location(make_job(location, remote_type, country=country)) == expected


def test_apply_filter_keeps_matches_and_labels_them():
    jobs = [make_job("Heredia"), make_job("San Jose, CA"), make_job("Remote - LATAM", "remote")]

    kept = apply_filter(jobs)

    assert [job.location_match for job in kept] == ["cr", "latam"]
    assert [job.country for job in kept] == ["CR", None]
