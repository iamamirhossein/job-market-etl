from typing import Annotated, Any

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_warehouse
from app.schemas.analytics import CategorySalary, SkillStat

router = APIRouter(prefix="/analytics", tags=["analytics"])

Warehouse = Annotated[duckdb.DuckDBPyConnection, Depends(get_warehouse)]


def run_query(
    con: duckdb.DuckDBPyConnection, sql: str, params: list[Any]
) -> list[dict[str, Any]]:
    try:
        cursor = con.execute(sql, params)
    except duckdb.CatalogException as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Marts not built yet. Run `make dbt` first.",
        ) from exc
    columns = [c[0] for c in cursor.description or []]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


@router.get("/top-skills")
def top_skills(
    con: Warehouse,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[SkillStat]:
    raw_query = """
        select skill, job_count, pct_of_jobs, median_salary_usd, salary_sample_size
        from marts.mart_top_skills
        order by job_count desc, skill
        limit ?
        """
    rows = run_query(
        con,
        raw_query,
        [limit],
    )
    return [SkillStat(**row) for row in rows]


@router.get("/salaries")
def salaries_by_category(con: Warehouse) -> list[CategorySalary]:
    raw_query = """
        select category, jobs_with_salary, min_salary_usd,
               median_salary_usd, max_salary_usd
        from marts.mart_salary_by_category
        order by median_salary_usd desc
        """
    rows = run_query(
        con,
        raw_query,
        [],
    )
    return [CategorySalary(**row) for row in rows]
