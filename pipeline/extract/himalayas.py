import logging
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any, ClassVar
from urllib.parse import urlparse

import httpx
import pycountry
from pydantic import ValidationError
from tenacity.wait import wait_base

from pipeline.extract.base import BaseExtractor, ParseResult, RejectedRow
from pipeline.extract.http import DEFAULT_WAIT, build_client, get_json
from pipeline.models import JobPost

logger = logging.getLogger(__name__)

HIMALAYAS_URL = "https://himalayas.app/jobs/api"
PAGE_SIZE = 20  # the API maximum
MAX_PAGES = 25  # 500 jobs per run
PAGE_DELAY_SECONDS = 1.0

_YEARLY = {
    "hourly": 2080,
    "daily": 260,
    "weekly": 52,
    "fortnightly": 26,
    "monthly": 12,
    "annual": 1,
}

# Names pycountry doesn't know by their common form.
_COUNTRY_ALIASES = {"Russia": "RU", "Turkey": "TR"}


def country_code(name: str) -> str | None:
    """Country name to ISO alpha-2, or None when it isn't a known country."""
    if name in _COUNTRY_ALIASES:
        return _COUNTRY_ALIASES[name]
    try:
        code: str = pycountry.countries.lookup(name).alpha_2
    except LookupError:
        return None
    return code


class HimalayasExtractor(BaseExtractor):
    source: ClassVar[str] = "himalayas"

    def __init__(
        self,
        http_client: httpx.Client | None = None,
        wait: wait_base | None = None,
        max_pages: int = MAX_PAGES,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = http_client or build_client()
        self._wait = wait or DEFAULT_WAIT
        self._max_pages = max_pages
        self._sleep = sleep

    def fetch(self) -> dict[str, Any]:
        """Follow nextCursor page by page, up to max_pages; keep each page untouched."""
        pages: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {"limit": PAGE_SIZE}
            if cursor:
                params["cursor"] = cursor
            page = get_json(self._client, HIMALAYAS_URL, params, self._wait)
            pages.append(page)
            cursor = page.get("nextCursor")
            if not cursor or len(pages) == self._max_pages:
                break
            self._sleep(PAGE_DELAY_SECONDS)
        logger.info(f"{self.source}: fetched {len(pages)} pages")
        return {"pages": pages}

    def parse(self, data: dict[str, Any], fetched_at: datetime) -> ParseResult:
        posts: list[JobPost] = []
        rejected: list[RejectedRow] = []
        pages = data.get("pages", [])
        for page in pages:
            raw_jobs = page.get("jobs", [])
            for raw_job in raw_jobs:
                try:
                    posts.append(self._convert_to_job_post(raw_job, fetched_at))
                except (ValidationError, KeyError, ValueError) as exc:
                    rejected.append(RejectedRow(raw_row=raw_job, reason=str(exc)))
        return ParseResult(postings=posts, rejected=rejected)

    def _convert_to_job_post(self, row: dict[str, Any], fetched_at: datetime) -> JobPost:
        countries: list[str] = row.get("locationRestrictions") or []
        multiplier = _YEARLY.get(row.get("salaryPeriod") or "annual")
        min_salary, max_salary = row.get("minSalary"), row.get("maxSalary")

        if multiplier is None:
            min_salary = max_salary = None
        categories = row.get("parentCategories") or row.get("categories") or []

        return JobPost(
            source=self.source,
            source_job_id=urlparse(row["guid"]).path.removeprefix("/companies/"),
            source_url=row["applicationLink"],
            title=row["title"],
            company=row.get("companyName"),
            description=row.get("description") or "",
            location=", ".join(countries) or "Worldwide",
            country=country_code(countries[0]) if len(countries) == 1 else None,
            salary_min=min_salary * multiplier if min_salary is not None else None,
            salary_max=max_salary * multiplier if max_salary is not None else None,
            currency=row.get("currency"),
            category=categories[0].replace("-", " ") if categories else None,
            posted_at=row["pubDate"],
            fetched_at=fetched_at,
        )
