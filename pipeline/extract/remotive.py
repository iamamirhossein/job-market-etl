import logging
from datetime import UTC, datetime
from typing import Any, ClassVar

import httpx
from pydantic import ValidationError
from tenacity.wait import wait_base

from pipeline.extract.base import BaseExtractor, ParseResult, RejectedRow
from pipeline.extract.http import DEFAULT_WAIT, build_client, get_json
from pipeline.models import JobPost

logger = logging.getLogger(__name__)

REMOTIVE_URL = "https://remotive.com/api/remote-jobs"


class RemotiveExtractor(BaseExtractor):
    source: ClassVar[str] = "remotive"

    def __init__(
        self,
        http_client: httpx.Client | None = None,
        wait: wait_base | None = None,
    ) -> None:
        self._client = http_client or build_client()
        self._wait = wait or DEFAULT_WAIT

    def fetch(self) -> dict[str, Any]:
        return get_json(self._client, REMOTIVE_URL, wait=self._wait)

    def parse(self, data: dict[str, Any], fetched_at: datetime) -> ParseResult:
        posts: list[JobPost] = []
        rejected: list[RejectedRow] = []
        raw_jobs = data.get("jobs", [])
        for raw_job in raw_jobs:
            try:
                posts.append(self._convert_to_job_post(raw_job, fetched_at))
            except (ValidationError, KeyError, ValueError) as exc:
                rejected.append(RejectedRow(raw_row=raw_job, reason=str(exc)))
        return ParseResult(postings=posts, rejected=rejected)

    def _convert_to_job_post(self, row: dict[str, Any], fetched_at: datetime) -> JobPost:
        posted_at = datetime.fromisoformat(row["publication_date"])
        if posted_at.tzinfo is None:
            posted_at = posted_at.replace(tzinfo=UTC)
        return JobPost(
            source=self.source,
            source_job_id=str(row["id"]),
            source_url=row["url"],
            title=row["title"],
            company=row.get("company_name"),
            description=row.get("description") or "",
            location=row.get("candidate_required_location"),
            salary_text=row.get("salary") or None,
            tags=row.get("tags") or (),
            category=row.get("category"),
            posted_at=posted_at,
            fetched_at=fetched_at,
        )
