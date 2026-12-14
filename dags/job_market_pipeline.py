"""Daily job-market pipeline: extract -> silver -> load per source, then dbt.

Every task calls a Makefile target, so Airflow runs exactly what `make` runs by
hand. Airflow lives in its own virtualenv; the tasks run in the project's
environment through `uv run`, so the two sets of dependencies never mix.
"""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag

PROJECT_DIR = os.environ.get("JOB_MARKET_DIR", str(Path(__file__).parents[1]))
SOURCES = ["remotive", "himalayas"]

# DuckDB allows one writer at a time, so every task that writes to the
# warehouse takes the single slot of this pool (created by `make airflow-setup`).
WAREHOUSE_POOL = "duckdb_writer"


# An API only returns today's jobs, so extraction is skipped when the run is for
# an earlier day (a backfill); silver and load then rebuild that day from bronze.
# Exit code 99 marks the task as skipped instead of failed.
def extract_command(source: str) -> str:
    # Plain strings on purpose: "{{ ds }}" is Jinja for Airflow, and an f-string
    # or .format() would eat one pair of the braces.
    return (
        'if [ "{{ ds }}" != "$(date -u +%F)" ]; then\n'
        '    echo "Backfill for {{ ds }}: reusing the bronze data in the lake."\n'
        "    exit 99\n"
        "fi\n"
        f"make extract SOURCE={source}\n"
    )


@dag(
    dag_id="job_market_pipeline",
    schedule="0 6 * * *",  # every day at 06:00 UTC
    start_date=datetime(2026, 12, 1, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
        "cwd": PROJECT_DIR,
    },
    tags=["job-market", "elt"],
    doc_md=__doc__,
)
def job_market_pipeline() -> None:
    dbt_build = BashOperator(
        task_id="dbt_build",
        bash_command="make dbt",
        pool=WAREHOUSE_POOL,
        # Build the marts if at least one source loaded and none failed.
        trigger_rule="none_failed_min_one_success",
    )

    for source in SOURCES:
        extract = BashOperator(
            task_id=f"extract_{source}",
            bash_command=extract_command(source),
        )
        silver = BashOperator(
            task_id=f"silver_{source}",
            bash_command=f"make silver SOURCE={source} DATE={{{{ ds }}}}",
            # Run after a successful extract, and also after a skipped one.
            trigger_rule="none_failed",
        )
        load = BashOperator(
            task_id=f"load_{source}",
            bash_command=f"make load SOURCE={source} DATE={{{{ ds }}}}",
            pool=WAREHOUSE_POOL,
        )
        extract >> silver >> load >> dbt_build


job_market_pipeline()
