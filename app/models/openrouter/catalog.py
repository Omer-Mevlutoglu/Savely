"""Which dated model id OpenRouter links to a configured model id (SAV-50).

OpenRouter can report the model that served a reply by its dated id
(`deepseek/deepseek-v4.1-flash-20260910`) while the request asked for the
routable id (`deepseek/deepseek-v4.1-flash`). The chat completion has no field
that links the two. The model record does: `GET /api/v1/model/{author}/{slug}`
answers

    {"data": {"id": "deepseek/deepseek-v4.1-flash",
              "canonical_slug": "deepseek/deepseek-v4.1-flash-20260910", ...}}

and OpenRouter's "List available models" page defines `id` as "the routable
slug used in API requests" and `canonical_slug` as "the permanent canonical
reference for the underlying model checkpoint" (read 28 Nov 2026). Recorded
answers are in `tests/fixtures/openrouter/dated_model/`.

`ModelCatalog.dated_id` returns that link, or `None` when there is none: the
id has no record (HTTP 404, as for a dated id itself), the record is for
another id, or its canonical slug is the id itself. A record that cannot be
read (a network failure or timeout, another status, a malformed body) is a
`ModelRecordError`, never a `None`, so the caller can fail closed.

`is_dated_model_id` tells a configured id that is itself a snapshot
(`...-20260910`) from a routable one. It only ever narrows: a dated configured
id is matched exactly and its record is never read, whatever the record would
say. It never makes a served id acceptable.

Each id is read once and then kept for the life of the process.
`refresh=True` reads it again, for when OpenRouter may have moved the model to
a newer snapshot. There are no retries here: a failed read is reported at once.
"""

import asyncio
import logging
import re
from http import HTTPStatus
from urllib.parse import quote

import httpx

from app.models.openrouter.transport import endpoint_url
from app.models.openrouter.wire import object_or_none, string_or_none

logger = logging.getLogger(__name__)

MODEL_RECORD_PATH = "/model/"
# A model id is `author/slug`; its slash is part of the path.
_MODEL_ID_SAFE_CHARACTERS = "/"
# OpenRouter's canonical slugs end in `-YYYYMMDD` ("List available models",
# read 28 Nov 2026). ASCII digits only; no calendar check, so the test errs
# toward treating an id as dated, which only makes the pin stricter.
_DATE_SUFFIX_SEPARATOR = "-"
_DATE_SUFFIX = re.compile(r"[0-9]{8}")


def is_dated_model_id(model: str) -> bool:
    """Return whether a model id ends in a snapshot date, as `...-20260910` does.

    Use it only to keep a configured snapshot exact: never to accept a served id.

    Args:
        model: A model id.

    Returns:
        Whether the id's last `-`-separated part is eight ASCII digits.
    """
    _, separator, suffix = model.rpartition(_DATE_SUFFIX_SEPARATOR)
    return bool(separator) and _DATE_SUFFIX.fullmatch(suffix) is not None


class ModelRecordError(Exception):
    """OpenRouter's model record could not be read, so no link can be proven.

    Attributes:
        problem: What went wrong, in fixed words with no response content.
    """

    def __init__(self, problem: str) -> None:
        """Create the error.

        Args:
            problem: What went wrong.
        """
        super().__init__(problem)
        self.problem = problem


class ModelCatalog:
    """Reads and keeps the dated id OpenRouter links to each model id."""

    def __init__(
        self, http_client: httpx.AsyncClient, *, base_url: str, timeout_seconds: float
    ) -> None:
        """Create the catalog.

        Args:
            http_client: The shared OpenRouter client from `build_http_client`.
            base_url: OpenRouter's API base URL, for example
                `https://openrouter.ai/api/v1`.
            timeout_seconds: How long one read may take.
        """
        self._http_client = http_client
        self._base_url = base_url
        self._timeout_seconds = timeout_seconds
        self._dated_ids: dict[str, str | None] = {}
        self._lock = asyncio.Lock()

    async def dated_id(self, model: str, *, refresh: bool = False) -> str | None:
        """Return the dated id OpenRouter's model record links to a model id.

        Args:
            model: A routable model id, for example `deepseek/deepseek-v4.1-flash`.
            refresh: Read the record again instead of using the kept answer.

        Returns:
            The record's `canonical_slug`; `None` if the id has no record, the
            record is for another id, or the canonical slug is the id itself.

        Raises:
            ModelRecordError: If the record could not be fetched or is malformed.
        """
        async with self._lock:
            if refresh or model not in self._dated_ids:
                self._dated_ids[model] = await self._read(model)
            return self._dated_ids[model]

    async def _read(self, model: str) -> str | None:
        path = MODEL_RECORD_PATH + quote(model, safe=_MODEL_ID_SAFE_CHARACTERS)
        url = endpoint_url(self._base_url, path)
        try:
            response = await self._http_client.get(url, timeout=self._timeout_seconds)
        except httpx.TransportError as error:
            raise ModelRecordError(
                f"the model record could not be fetched ({type(error).__name__})"
            ) from error
        if response.status_code == HTTPStatus.NOT_FOUND:
            logger.info("model_record_not_found", extra={"model": model})
            return None
        if response.status_code != HTTPStatus.OK:
            raise ModelRecordError(f"the model record answered HTTP {response.status_code}")
        record_id, canonical_slug = _record_ids(response)
        dated_id = canonical_slug if record_id == model and canonical_slug != model else None
        logger.info(
            "model_record_read",
            extra={"model": model, "record_id": record_id, "dated_id": dated_id},
        )
        return dated_id


def _record_ids(response: httpx.Response) -> tuple[str, str]:
    try:
        body = object_or_none(response.json())
    except ValueError:
        body = None
    record = object_or_none(body.get("data")) if body is not None else None
    record_id = string_or_none(record.get("id")) if record is not None else None
    canonical_slug = string_or_none(record.get("canonical_slug")) if record is not None else None
    if not record_id or not canonical_slug:
        raise ModelRecordError("the model record has no id or canonical_slug")
    return record_id, canonical_slug
