# OpenJobs CR

A daily pipeline that collects tech job openings in Costa Rica from public recruiting-system APIs (Greenhouse today; Lever, SmartRecruiters and Recruitee next), normalizes them, stores them in SQLite without duplicates and, soon, publishes a simple web page.

OpenJobs CR is an index, not an applicant tracking system: it shows minimal data for each opening and links to the original posting, where people apply.

## How it works

1. `config/companies.yaml` lists each company, its recruiting system and its board token.
2. For each company the pipeline downloads the public job list (with retries and a pause between companies) and keeps the raw JSON.
3. Each job is normalized to one `Job` model (pydantic) and filtered to Costa Rica (`cr`), Latin America (`latam`) or `ambiguous`.
4. Jobs are upserted into SQLite: running twice never duplicates, and `first_seen` / `last_seen` keep their history.

The full specification is in [SPEC.md](SPEC.md) (in Spanish).

## Run it

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync                               # install Python 3.12 and dependencies
uv run pytest                         # tests (no network: they use saved responses)
uv run python -m openjobs_cr.run      # one real run: writes data/openjobs.db
uv run python -m openjobs_cr.verify   # check that each company's token works
```

## Status

Work in progress (MVP). Only public, documented job APIs are used; see SPEC.md section 7.

## License

© 2026 Maykel Gonzalez. All rights reserved.
