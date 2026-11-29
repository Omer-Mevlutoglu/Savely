"""OpenRouter model records for the pinned text model's tests (SAV-50).

`ModelRecords` answers the model-record reads of a `ModelCatalog` from a
script, and records every request. The recorded answers are in
`tests/fixtures/openrouter/dated_model/`.
"""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.models.openrouter.catalog import ModelCatalog
from tests.models.support import BASE_URL, TIMEOUT_SECONDS, json_response, load_fixture

MODEL_RECORD = "dated_model/model_record.json"
MODEL_RECORD_NOT_FOUND = "dated_model/model_record_not_found.json"
MODEL_RECORD_URL = f"{BASE_URL}/model/deepseek/deepseek-v4.1-flash"

ModelRecordAnswer = tuple[int, Any] | Exception


def recorded_record() -> dict[str, Any]:
    """Return the recorded model record of `deepseek/deepseek-v4.1-flash`."""
    return load_fixture(MODEL_RECORD)


def found(record: dict[str, Any] | None = None) -> ModelRecordAnswer:
    """Answer with a model record: the recorded one unless another is given."""
    return (200, recorded_record() if record is None else record)


def not_found() -> ModelRecordAnswer:
    """Answer as OpenRouter does for an id without a record."""
    return (404, load_fixture(MODEL_RECORD_NOT_FOUND))


@dataclass
class ModelRecords:
    """Answers model-record reads in order; the last answer repeats once the script ends."""

    answers: Sequence[ModelRecordAnswer]
    requests: list[httpx.Request] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers[min(len(self.requests), len(self.answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        status, body = answer
        if isinstance(body, bytes):
            return httpx.Response(status, content=body)
        return json_response(body, status)

    @property
    def urls(self) -> list[str]:
        return [str(request.url) for request in self.requests]


@asynccontextmanager
async def model_catalog(records: ModelRecords) -> AsyncIterator[ModelCatalog]:
    """Open a catalog whose reads `records` answers."""
    async with httpx.AsyncClient(transport=httpx.MockTransport(records.handle)) as client:
        yield ModelCatalog(client, base_url=BASE_URL, timeout_seconds=TIMEOUT_SECONDS)
