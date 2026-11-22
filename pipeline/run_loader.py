import argparse
import logging
from datetime import UTC, date, datetime

from app.core.config import get_settings
from app.core.logging_config import setup_logging
from pipeline.lake.client import LakeClient
from pipeline.lake.keys import generate_silver_key
from pipeline.load.warehouse import LoadResult, connect, load_jobs
from pipeline.run_extractor import EXTRACTORS
from pipeline.transform.silver import read_parquet_bytes

logger = logging.getLogger("__name__")


def load_silver(
    lake_client: LakeClient,
    warehouse_path: str,
    source: str,
    run_date: date,
) -> LoadResult:
    started_at = datetime.now(UTC)
    silver_key = generate_silver_key(source, run_date)
    silver_bytes = lake_client.get_bytes(silver_key)
    data_frame = read_parquet_bytes(silver_bytes)
    attempt_id = f"load-{source}-{run_date:%Y%m%d}"

    with connect(warehouse_path) as con:
        result = load_jobs(
            con, data_frame, attempt_id, source, run_date, started_at, datetime.now(UTC)
        )
    logger.info(
        f"Loaded {silver_key}"
        f" into {warehouse_path}: "
        f"{result.rows_in} rows, "
        f"{result.inserted} inserted, "
        f"{result.updated} updated"
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Load silver data into Warehouse.")
    parser.add_argument("source", choices=sorted(EXTRACTORS))
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=datetime.now(UTC).date(),
        help="Day to load, YYYY-MM-DD (default: today, UTC).",
    )
    args = parser.parse_args()

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)

    lake_client = LakeClient.setup_settings(settings)
    load_silver(lake_client, settings.warehouse_path, args.source, args.date)


if __name__ == "__main__":
    main()
