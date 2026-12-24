"""Costa Rica filter: decide whether a job belongs in the database and why."""

import re
import unicodedata
from collections.abc import Iterable

from openjobs_cr.models import Job, LocationMatch

# Place names that only exist in Costa Rica among the countries we see.
CR_ONLY_PLACES = {"heredia", "alajuela", "escazu"}
# Costa Rican place names that also exist elsewhere (San Jose, California...).
AMBIGUOUS_PLACES = {"san", "jose", "cartago", "belen"}
# Work modes say nothing about the place ("On-site" is split into "on" and "site").
WORK_MODES = {"remote", "hybrid", "onsite", "on", "site"}


def classify_location(job: Job) -> LocationMatch | None:
    """Apply the rules of SPEC section 6 in order; None means discard."""
    words = _words(job.location_raw)
    text = " ".join(words)

    # Rule 1: the API told us the country. Another country can still be
    # open to the whole region ("Any Location, Latin America" with country US).
    if job.country:
        if job.country.upper() == "CR":
            return "cr"
        return "latam" if _open_to_latam(job, words, text) else None

    # Rule 2: Costa Rica is named, even next to other places.
    if "cr" in words or "costa rica" in text:
        return "cr"
    # Rule 3: open to Latin America.
    if _open_to_latam(job, words, text):
        return "latam"
    # Rules 5 and 6: only Costa Rican place names (or a work mode, or nothing at all).
    if set(words) <= CR_ONLY_PLACES | AMBIGUOUS_PLACES | WORK_MODES:
        return "cr" if set(words) & CR_ONLY_PLACES else "ambiguous"
    # Rules 4 and 7: anything else is somewhere outside Costa Rica.
    return None


def apply_filter(jobs: Iterable[Job]) -> list[Job]:
    """Keep the jobs that pass the filter, labeled with why they passed."""
    kept = []
    for job in jobs:
        match = classify_location(job)
        if match is None:
            continue
        country = "CR" if match == "cr" else job.country
        kept.append(job.model_copy(update={"location_match": match, "country": country}))
    return kept


def _open_to_latam(job: Job, words: list[str], text: str) -> bool:
    """Mentions Latin America and is not on-site or hybrid."""
    # Many boards never say "Remote", so only an on-site or hybrid job is left out.
    not_in_office = job.remote_type in ("remote", "unknown")
    return not_in_office and ("latam" in words or "latin america" in text)


def _words(location: str | None) -> list[str]:
    """Lowercase words without accents: "San José, CR" -> ["san", "jose", "cr"]."""
    text = unicodedata.normalize("NFKD", location or "")
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.findall(r"[a-z]+", text.lower())
