"""Opt-in check: one real extraction on the undated text model id passes the provider pin (SAV-50).

On 24 Nov 2026 every extraction on `TEXT_MODEL=deepseek/deepseek-v4.1-flash`
was refused, because OpenRouter's routing metadata named the served model by
its dated id (`...-20260910`). This check runs the real extract step once, with
the text model, provider slug and provider name of `.env.example`, whatever
the shell's `TEXT_MODEL` says, so a local `.env` with the dated id cannot hide
a failure. The key, URLs, timeouts and retries come from the environment.

It sends one invented caption, needs no database and costs a fraction of a
cent. The place in the caption is invented, so the extraction names an entity
and no escalation runs: exactly one text-model call. It logs one
`dated_model_pin_evidence` line with the routing metadata's model and provider
ids only, never the reply's content.

It is skipped unless `LIVE_MODEL_TESTS=1` and `OPENROUTER_API_KEY` are set,
and always skipped when `CI` is set; the skip is decided at import, before any
client is built (`tests/live/test_dated_model_pin_live_gate.py` proves it).
The owner runs it locally, outside agent worktrees, before the push
(SAV-22, 24 Nov 2026 update). From the main checkout at the reviewed SHA:

    set -a; source .env; set +a
    LIVE_MODEL_TESTS=1 pytest tests/live/test_dated_model_pin_live.py -v --log-cli-level=INFO
"""

import json
import logging
import os
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import httpx
import pytest

from app.config.models import ModelSettings
from app.models.base import GenerationRequest, GenerationResult, Generator
from app.models.factory import ModelClients, build_model_clients, open_http_client
from app.pipeline.media.storage import LocalMediaStore
from app.pipeline.prompts import PIPELINE_PROMPTS
from app.pipeline.steps.extract import Escalation, Extractor, PostText
from app.pipeline.steps.fetch import StoredMedia, UnavailableReason
from app.types.registry import CONTENT_TYPES

OPT_IN_VARIABLE: Final = "LIVE_MODEL_TESTS"
API_KEY_VARIABLE: Final = "OPENROUTER_API_KEY"
# Set by GitHub Actions and most CI services. Any value but these counts as CI.
CI_VARIABLE: Final = "CI"
NOT_CI_VALUES: Final = frozenset({"", "0", "false"})


def live_run_blocker(environ: Mapping[str, str]) -> str | None:
    """Return why the live check may not run in this environment, or `None` if it may."""
    if environ.get(CI_VARIABLE, "").strip().casefold() not in NOT_CI_VALUES:
        return f"the live dated model pin check never runs in CI ({CI_VARIABLE} is set)"
    if environ.get(OPT_IN_VARIABLE) != "1" or not environ.get(API_KEY_VARIABLE):
        return f"live model tests need {OPT_IN_VARIABLE}=1 and {API_KEY_VARIABLE}"
    return None


_BLOCKER = live_run_blocker(os.environ)

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(_BLOCKER is not None, reason=_BLOCKER or ""),
]

logger = logging.getLogger(__name__)

ENV_EXAMPLE: Final = Path(__file__).resolve().parents[2] / ".env.example"
# The pin as a fresh setup configures it, and the extract step's own limits.
SETTINGS_FROM_ENV_EXAMPLE: Final = (
    "TEXT_MODEL",
    "TEXT_MODEL_PROVIDER",
    "TEXT_MODEL_PROVIDER_NAME",
    "EXTRACTION_TEMPERATURE",
    "EXTRACTION_MAX_OUTPUT_TOKENS",
)
PLACE_TYPE: Final = "place"
INVENTED_POST: Final = PostText(
    caption="Dinner at Example Noodle Bar on 5th Street: the best ramen downtown.",
    collection="Food",
    transcript=None,
)
NO_MEDIA: Final = StoredMedia.unavailable(UnavailableReason.NO_MEDIA_LINK)
METADATA_FIELD: Final = "openrouter_metadata"


def env_example_values() -> dict[str, str]:
    """Return the settings of `SETTINGS_FROM_ENV_EXAMPLE` as `.env.example` writes them.

    Raises:
        KeyError: If `.env.example` lacks one of them.
    """
    values: dict[str, str] = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.partition("=")
        if separator and name.strip() in SETTINGS_FROM_ENV_EXAMPLE:
            values[name.strip()] = value.strip()
    return {name: values[name] for name in SETTINGS_FROM_ENV_EXAMPLE}


def env_example_model_settings() -> ModelSettings:
    """Return the environment's model settings with `.env.example`'s text model and pin."""
    values = env_example_values()
    return ModelSettings(
        _env_file=None,
        text_model=values["TEXT_MODEL"],
        text_model_provider=values["TEXT_MODEL_PROVIDER"],
        text_model_provider_name=values["TEXT_MODEL_PROVIDER_NAME"],
    )


def routing_evidence(body: object) -> dict[str, object]:
    """Keep only the routing metadata's ids and statuses: no content, no usage."""
    metadata = body.get(METADATA_FIELD) if isinstance(body, dict) else None
    if not isinstance(metadata, dict):
        return {"routing_metadata": None}
    endpoints = metadata.get("endpoints")
    available = endpoints.get("available") if isinstance(endpoints, dict) else None
    attempts = metadata.get("attempts")
    return {
        "requested": metadata.get("requested"),
        "attempt": metadata.get("attempt"),
        "endpoints": [
            {key: entry.get(key) for key in ("provider", "model", "selected")}
            for entry in (available if isinstance(available, list) else [])
            if isinstance(entry, dict)
        ],
        "attempts": [
            {key: entry.get(key) for key in ("provider", "model", "status")}
            for entry in (attempts if isinstance(attempts, list) else [])
            if isinstance(entry, dict)
        ],
    }


@dataclass
class RoutingRecorder:
    """An HTTP response hook that keeps the routing evidence of every chat completion."""

    evidence: list[dict[str, object]] = field(default_factory=list)

    async def __call__(self, response: httpx.Response) -> None:
        await response.aread()
        try:
            body = response.json()
        except ValueError:
            body = None
        self.evidence.append({"status": response.status_code, **routing_evidence(body)})


@dataclass
class CountingGenerator(Generator):
    """Passes each call to the real model and keeps its replies."""

    model: Generator
    replies: list[GenerationResult] = field(default_factory=list)

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        reply = await self.model.generate(request)
        self.replies.append(reply)
        return reply


@pytest.fixture
def recorder() -> RoutingRecorder:
    return RoutingRecorder()


@pytest.fixture
async def clients(recorder: RoutingRecorder) -> AsyncIterator[ModelClients]:
    settings = env_example_model_settings()
    async with open_http_client(settings) as http_client:
        http_client.event_hooks = {"response": [recorder]}
        yield build_model_clients(settings, http_client)


async def test_one_extraction_on_the_undated_text_model_passes_the_provider_pin(
    clients: ModelClients, recorder: RoutingRecorder, tmp_path: Path
) -> None:
    values = env_example_values()
    text_model = CountingGenerator(clients.text_generator)
    extractor = Extractor(
        text_model,
        clients.escalation_generator,
        CONTENT_TYPES,
        PIPELINE_PROMPTS,
        LocalMediaStore(tmp_path),
        temperature=float(values["EXTRACTION_TEMPERATURE"]),
        max_output_tokens=int(values["EXTRACTION_MAX_OUTPUT_TOKENS"]),
    )

    try:
        result = await extractor.extract(PLACE_TYPE, INVENTED_POST, NO_MEDIA)
    finally:
        logger.info(
            "dated_model_pin_evidence %s",
            json.dumps(
                {
                    "configured_model": values["TEXT_MODEL"],
                    "configured_provider": values["TEXT_MODEL_PROVIDER"],
                    "configured_provider_name": values["TEXT_MODEL_PROVIDER_NAME"],
                    "responses": recorder.evidence,
                    "reply_models": [reply.model for reply in text_model.replies],
                    "reply_providers": [reply.provider for reply in text_model.replies],
                },
                ensure_ascii=False,
            ),
        )

    assert len(text_model.replies) == 1, "expected exactly one text-model call"
    reply = text_model.replies[0]
    assert reply.provider is not None
    assert reply.provider.casefold() == values["TEXT_MODEL_PROVIDER_NAME"].casefold()
    assert result.escalation in {Escalation.NOT_NEEDED, Escalation.NO_MEDIA}
