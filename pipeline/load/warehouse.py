from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import duckdb
import pandas as pd

_DDL = """
CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.jobs (
    job_id           VARCHAR PRIMARY KEY,
    source           VARCHAR NOT NULL,
    source_job_id    VARCHAR NOT NULL,
    source_url       VARCHAR NOT NULL,
    title            VARCHAR NOT NULL,
    company          VARCHAR,
    location         VARCHAR,
    country          VARCHAR,
    category         VARCHAR,
    salary_min       DOUBLE,
    salary_max       DOUBLE,
    salary_text      VARCHAR,
    currency         VARCHAR,
    tags             VARCHAR[],
    description_text VARCHAR,
    posted_at        TIMESTAMPTZ NOT NULL,
    fetched_at       TIMESTAMPTZ NOT NULL,
    first_seen_at    TIMESTAMPTZ NOT NULL,
    last_seen_at     TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.pipeline_attempts (
    attempt_id      VARCHAR PRIMARY KEY,
    source      VARCHAR NOT NULL,
    run_date    DATE NOT NULL,
    rows_in     INTEGER NOT NULL,
    inserted    INTEGER NOT NULL,
    updated     INTEGER NOT NULL,
    started_at  TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ NOT NULL
);
"""

_MERGE = """
MERGE INTO raw.jobs AS t
USING (SELECT * FROM batch) AS s
ON t.job_id = s.job_id
WHEN MATCHED AND s.fetched_at >= t.fetched_at THEN UPDATE SET
    title = s.title,
    company = s.company,
    location = s.location,
    country = s.country,
    category = s.category,
    salary_min = s.salary_min,
    salary_max = s.salary_max,
    salary_text = s.salary_text,
    currency = s.currency,
    tags = s.tags,
    description_text = s.description_text,
    posted_at = s.posted_at,
    fetched_at = s.fetched_at,
    last_seen_at = s.fetched_at
WHEN MATCHED THEN UPDATE SET
    first_seen_at = least(t.first_seen_at, s.fetched_at)
WHEN NOT MATCHED THEN INSERT VALUES (
    s.job_id, s.source, s.source_job_id, s.source_url, s.title, s.company,
    s.location, s.country, s.category, s.salary_min, s.salary_max,
    s.salary_text, s.currency, s.tags, s.description_text,
    s.posted_at, s.fetched_at, s.fetched_at, s.fetched_at
)
"""


@dataclass(frozen=True)
class LoadResult:
    rows_in: int
    inserted: int
    updated: int


def connect(path: str) -> duckdb.DuckDBPyConnection:
    """Open/Create the warehouse connection."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(path)
    con.execute(_DDL)
    return con


def load_jobs(
    con: duckdb.DuckDBPyConnection,
    df: pd.DataFrame,
    attempt_id: str,
    source: str,
    run_date: date,
    started_at: datetime,
    finished_at: datetime,
) -> LoadResult:
    con.register("batch", df)
    try:
        con.execute("BEGIN TRANSACTION")
        row = con.execute(
            "SELECT count(*) FROM batch WHERE job_id IN (SELECT job_id FROM raw.jobs)"
        ).fetchone()
        does_exist = int(row[0]) if row else 0
        con.execute(_MERGE)
        result = LoadResult(
            rows_in=len(df), inserted=len(df) - does_exist, updated=does_exist
        )
        con.execute(
            "INSERT OR REPLACE INTO raw.pipeline_attempts "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                attempt_id,
                source,
                run_date,
                result.rows_in,
                result.inserted,
                result.updated,
                started_at,
                finished_at,
            ],
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.unregister("batch")
    return result
