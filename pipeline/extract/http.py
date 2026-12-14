import logging
from typing import Any

import httpx
from starlette import status
from tenacity import (
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from tenacity.wait import wait_base

from pipeline.extract.base import ExtractError

logger = logging.getLogger(__name__)

USER_AGENT = "job-market-etl/0.1 (personal project)"
HTTP_TIMEOUT = 10
MAX_ATTEMPTS = 3
DEFAULT_WAIT = wait_exponential(multiplier=1, min=1, max=10)


class RetryableStatusError(Exception):
    """Status code that may succeed later: 429 or 5xx."""


def build_client() -> httpx.Client:
    return httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT})


def get_json(
    client: httpx.Client,
    url: str,
    params: dict[str, Any] | None = None,
    wait: wait_base = DEFAULT_WAIT,
) -> dict[str, Any]:
    """GET a JSON object, retrying only errors that may succeed later."""

    def send() -> httpx.Response:
        response = client.get(url, params=params)
        if (
            response.status_code == status.HTTP_429_TOO_MANY_REQUESTS
            or response.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR
        ):
            logger.warning(f"{url} returned {response.status_code}, may retry")
            msg = f"returned status code {response.status_code}"
            raise RetryableStatusError(msg)
        response.raise_for_status()
        return response

    retries = Retrying(
        stop=stop_after_attempt(MAX_ATTEMPTS),
        wait=wait,
        retry=retry_if_exception_type((httpx.TransportError, RetryableStatusError)),
        reraise=True,
    )
    try:
        data: dict[str, Any] = retries(send).json()
    except (httpx.HTTPError, RetryableStatusError, ValueError) as exc:
        msg = f"GET {url} failed: {exc}"
        raise ExtractError(msg) from exc
    return data
