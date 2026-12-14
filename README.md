# job-market-etl

![CI](https://github.com/iamamirhossein/job-market-etl/actions/workflows/ci.yml/badge.svg)

An end-to-end ELT pipeline for job postings: it extracts jobs from public APIs
into an S3-compatible data lake (bronze), cleans them into typed Parquet with
pandas (silver), loads them idempotently into a DuckDB warehouse, models skill
and salary analytics with tested dbt models, and serves them through FastAPI.

> **Status:** the full pipeline works end to end with one source (Remotive).
> Next: a second source with more volume, then Airflow scheduling.

## Architecture

```
 Remotive API  (Adzuna next)
        │  httpx, retries with tenacity
        ▼
 bronze   raw JSON, untouched          s3://…/bronze/source=…/dt=…/<run_id>.json
        │  pydantic contract, pandas cleaning, deduplication, salary parsing
        ▼
 silver   typed Parquet, one per day   s3://…/silver/source=…/dt=…/jobs.parquet
        │  idempotent MERGE
        ▼
 DuckDB   raw.jobs, raw.pipeline_runs
        │  dbt: staging views, mart tables, data tests
        ▼
 marts    fct_job_skills, mart_top_skills, mart_salary_by_category
        │
        ▼
 FastAPI  /analytics/top-skills, /analytics/salaries
```

The whole path runs with one command: `make pipeline`.

## Design decisions

- **Bronze keeps the raw response.** Parsing bugs never lose data: silver can
  be rebuilt from bronze at any time without calling the API again.
- **Contracts at every boundary.** Each posting must pass a pydantic model
  (timezone-aware dates, valid URLs, `salary_min <= salary_max`), and silver is
  written with a fixed Parquet schema. Bad rows are counted and logged instead
  of crashing the run.
- **Idempotent and order-independent loads.** Keys are deterministic, silver
  is one file per day, and the warehouse `MERGE` only overwrites a row with
  data that is at least as new. Any day can be re-run or backfilled safely.
- **ELT.** Python loads cleaned data; business logic is SQL in dbt, where it
  is versioned, tested and documented with lineage.
- **Tests stop bad data.** `dbt build` skips every model downstream of a
  failing test, so broken data never reaches the API. A deliberately corrupted
  salary was caught this way, and repairing it showed that an incremental load
  only fixes the days it touches: the fix needed a backfill.
- **Salaries normalized to yearly amounts.** Free text such as
  `$14/hour` or `€4,000 per month` becomes a yearly range; when the text is
  unclear the parser returns nothing rather than a wrong number. The original
  text is kept for auditing.
- **DuckDB for a single-machine warehouse.** It is free, columnar and fast,
  but allows one writer at a time, so the API uses short read-only
  connections. At larger scale the same dbt project would run on a server
  warehouse such as Postgres or Snowflake.
- **Orchestrated with Airflow.** A daily DAG runs both sources in parallel,
  retries failed tasks, and uses a one-slot pool because DuckDB allows a single
  writer. Backfills skip extraction (APIs only return today's jobs) and rebuild
  past days from the raw data in the lake.

## Tech stack

**Pipeline:** Python 3.13 · httpx · tenacity · pydantic · pandas · pyarrow (Parquet) ·
RustFS (S3-compatible) · DuckDB · dbt-core with dbt-duckdb

**Service:** FastAPI · pydantic-settings · uvicorn

**Engineering:** Docker Compose · GitHub Actions · uv · ruff · strict mypy ·
pytest · pre-commit

Planned: Airflow, Streamlit.

## Quick start

### With Docker

```bash
cp .env.example .env      # optional, defaults work without it
docker compose up --build
curl localhost:8585/health
```

API docs (Swagger UI): http://localhost:8585/docs

The analytics endpoints read the DuckDB file in `data/`, so run them with
`make run` after `make pipeline` (see below).

### Local development

Requires [uv](https://docs.astral.sh/uv/).

```bash
make install    # dependencies + git hooks
make run        # API with auto-reload on port 8585
make check      # lint, type check, tests (same as CI)
```

### Running an extraction

With the lake running (`docker compose up -d lake`):

```bash
make pipeline     # extract -> silver -> load -> dbt, stops at the first failure
make run          # then open http://localhost:8585/docs
```

Or step by step:

| Command        | Step                                                             |
| -------------- | ---------------------------------------------------------------- |
| `make extract` | Fetch the API and store the untouched response in bronze         |
| `make silver`  | Parse, clean and deduplicate the day's bronze files into Parquet |
| `make load`    | Upsert the day's silver file into DuckDB                         |
| `make dbt`     | Build the staging and mart models and run the data tests         |
| `make docs`    | dbt docs with the lineage graph on http://localhost:8080         |

Every step takes a source (`SOURCE=remotive`, the default). Silver and load
also accept a date to rebuild a past day (a backfill):

```bash
uv run python -m pipeline.run_silver_generator remotive --date 2026-11-22
uv run python -m pipeline.run_loader remotive --date 2026-11-22
```

Run `make help` for all commands.

## Configuration

Settings are read from environment variables or a `.env` file. The Makefile
exports `.env` to every command, so the Python steps and dbt always use the
same values.

| Variable            | Default                 | Description                                  |
| ------------------- | ----------------------- | -------------------------------------------- |
| `APP_NAME`          | `job-market-etl`        | Name shown in the API docs and logs          |
| `APP_VERSION`       | `0.1.0`                 | Version shown in the API docs and health     |
| `ENVIRONMENT`       | `local`                 | `local`, `test` or `prod`                    |
| `LOG_LEVEL`         | `INFO`                  | `DEBUG`, `INFO`, `WARNING` or `ERROR`        |
| `LOG_FORMAT`        | `text`                  | `text` for humans, `json` for log tooling    |
| `LAKE_ENDPOINT_URL` | `http://localhost:9000` | S3-compatible endpoint of the data lake      |
| `LAKE_ACCESS_KEY`   | `lakeadmin`             | Lake access key                              |
| `LAKE_SECRET_KEY`   | `lakeadmin-secret`      | Lake secret key (local development only)     |
| `LAKE_BUCKET`       | `job-market-lake`       | Bucket for bronze, silver and gold data      |
| `WAREHOUSE_PATH`    | `data/warehouse.duckdb` | DuckDB file used by the loader, dbt and the API |

## Health checks

| Endpoint            | Purpose                                                             |
| ------------------- | ------------------------------------------------------------------- |
| `GET /health`       | Liveness: the process is running                                    |
| `GET /health/ready` | Readiness: dependencies work (200), or the lake is unreachable (503) |


## Analytics API

The API only reads the dbt marts, so all business logic lives in tested SQL.

| Endpoint                          | Returns                                             |
| --------------------------------- | --------------------------------------------------- |
| `GET /analytics/top-skills?limit=20` | Most requested skills, share of jobs, median USD salary |
| `GET /analytics/salaries`         | USD salary range per job category                   |

Example (`/analytics/top-skills?limit=3`):

```json
[
  {"skill": "ai/ml", "job_count": 9, "pct_of_jobs": 50.0, "median_salary_usd": 51000.0},
  {"skill": "javascript", "job_count": 6, "pct_of_jobs": 33.3, "median_salary_usd": 118000.0},
  {"skill": "android", "job_count": 5, "pct_of_jobs": 27.8, "median_salary_usd": 29120.0}
]
```

If the warehouse or the marts don't exist yet, the endpoints return `503` with
the command to run, instead of a server error.

The data lake is [RustFS](https://github.com/rustfs/rustfs), an S3-compatible
object store, so the same code runs against AWS S3 in production. Its console
is at http://localhost:9001/rustfs/console/ when running with Docker.

## Data sources

| Source | Access | Notes |
| ------ | ------ | ----- |
| [Remotive](https://remotive.com) | Public API, no key | Small curated feed (about 15 remote jobs), delayed by 24 hours |
| [Himalayas](https://himalayas.app) | Public API, no key | Large remote-jobs feed; we fetch up to 500 jobs per run with cursor pagination |

Job data is provided by [Remotive](https://remotive.com), and every posting
keeps a link back to its original page on remotive.com. Postings are only used
for analytics in this project and are not republished.
Remotive is a small feed, so the analytics below are a demonstration of the
pipeline, not market research. Adzuna is the next source, for real volume.

Job data is also provided by [Himalayas](https://himalayas.app). Postings link
to their Himalayas application page and are not passed on to other job boards.

## Project layout

```
app/
  api/        FastAPI routers: health, analytics, dependencies
  core/       settings and logging
  schemas/    pydantic response models
pipeline/
  extract/    source extractors (Remotive) and their base class
  lake/       S3 client and key conventions for bronze and silver
  transform/  silver cleaning and salary parsing (pandas, pyarrow)
  load/       DuckDB warehouse schema and MERGE loader
  models.py   JobPost data contract
  run_extractor.py         API -> bronze
  run_silver_generator.py  bronze -> silver
  run_loader.py            silver -> DuckDB
dbt/
  models/staging/  stg_jobs (one row per job)
  models/marts/    fct_job_skills, mart_top_skills, mart_salary_by_category
  tests/           custom data tests
tests/        pytest suite
```

## Roadmap

- [x] Project foundation: settings, logging, health endpoint, tests
- [x] Tooling: ruff, strict mypy, pre-commit, Makefile
- [x] Docker image and Compose file, GitHub Actions CI
- [x] Object-storage lake, data contract, readiness checks, JSON logging
- [x] Remotive extractor: raw data to bronze, validated `JobPost` objects
- [x] Silver layer: cleaning, deduplication, salary parsing, typed Parquet
- [x] DuckDB warehouse with idempotent, order-independent `MERGE` loads
- [x] dbt staging and marts with data tests and docs
- [x] Analytics API and one-command pipeline (`make pipeline`)
- [x] Himalayas extractor (more volume, several countries)
- [ ] Skill dictionary, seniority, freshness checks
- [x] Airflow orchestration
- [ ] Streamlit dashboard
