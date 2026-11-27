from collections.abc import Iterator
from typing import Annotated

import duckdb
from fastapi import Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings
from pipeline.lake.client import LakeClient


def get_lake(request: Request) -> LakeClient:
    lake_client: LakeClient = request.app.state.lake_client
    return lake_client


def get_warehouse(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Iterator[duckdb.DuckDBPyConnection]:
    """A short-lived read-only connection per request.

    Read-only, so the API never takes DuckDB's single write lock away from the
    pipeline; short-lived, so the file is free again as soon as the request ends.
    """
    try:
        con = duckdb.connect(settings.warehouse_path, read_only=True)
    except duckdb.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Warehouse not available. Run `make pipeline` first.",
        ) from exc
    try:
        yield con
    finally:
        con.close()
