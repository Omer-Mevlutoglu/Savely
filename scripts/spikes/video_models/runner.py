"""Sends every case to every candidate through production's unchanged extract step.

Production calls the video model when a type with a resolver gets no named
entity from the text model (`docs/ARCHITECTURE.md` §3.3). The spike runs that
same `Extractor.extract`, unchanged, with two stand-ins around it:

- **the text model** is `NothingNamedTextModel`, which answers with an empty
  mention list, so every case escalates. No text model is called;
- **the escalation model** is the candidate, built by `app.models.factory`
  with production's settings (`production.py`) and wrapped in
  `RecordingGenerator`, which keeps the candidate's own reply and its latency.
  Production keeps the text model's answer when the video model names nothing,
  so the reply is read from the recorder, not from the step's result.

So every candidate gets production's wording (`PIPELINE_PROMPTS`), the type's
schema, the collection, caption and transcript, temperature, output limit, time
limit, and the media read from a media store as a stored item's is. One attempt
per request, no retry, so every failure shows.

The order is run by run, case by case, model by model, so a slow hour or a
provider's bad minute is spread over every model. `CONCURRENT_REQUESTS`
requests are in flight at the same time.

Each request's worst-case cost is set aside in the spending ledger before it is
sent, and replaced by the charge OpenRouter reports. A request that fails, is
cancelled or reports no charge stays counted at its estimate.

**Charges of rejected replies.** A reply that is valid JSON but breaks the
type's schema still reaches the recorder, so its charge is kept and counted. A
reply that is not JSON at all is rejected inside the provider client
(`SchemaOutputError`), which carries no usage, so its charge is unavailable
here: it stays counted at its estimate, marked `UNAVAILABLE`, never dropped.
"""

import asyncio
import json
import logging
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

import httpx

from app.models.base import GenerationRequest, GenerationResult, Generator
from app.models.errors import ModelError, ModelResponseError
from app.models.factory import build_model_clients
from app.pipeline.media.storage import MediaStore
from app.pipeline.prompts import PIPELINE_PROMPTS
from app.pipeline.steps.extract import Extractor, PostText
from app.pipeline.steps.fetch import StoredMedia
from app.types.registry import CONTENT_TYPES
from scripts.spikes.model_choices.budget import SpendLedger
from scripts.spikes.video_models.cases import MediaKind, VideoCase
from scripts.spikes.video_models.media import PreparedMedia
from scripts.spikes.video_models.production import candidate_model_settings
from scripts.spikes.video_models.scoring import AnswerScore, score_answer
from scripts.spikes.video_models.settings import (
    CONCURRENT_REQUESTS,
    ESTIMATE_SAFETY_FACTOR,
    FRAMES_PER_VIDEO,
    IMAGE_TOKENS,
    TEXT_CHARACTERS_PER_TOKEN,
    TOKENS_PER_MILLION,
    VIDEO_TOKENS_PER_SECOND,
    CandidateModel,
    MediaInput,
)

logger = logging.getLogger(__name__)

_LATENCY_DECIMALS = 3
NOTHING_NAMED_MODEL = "spike/nothing-named"
# The stand-in's answer. Extractor checks it against the type's schema like any reply.
_NOTHING_NAMED_ANSWER: dict[str, object] = {
    "summary": "The text names nothing.",
    "category": "unknown",
    "tags": [],
    "entities": [],
}


class ChargeSource(StrEnum):
    """Where an attempt's cost comes from.

    Attributes:
        REPORTED: OpenRouter's `usage.cost` on the reply.
        NOT_REPORTED: A reply came back without a usable `usage.cost`; the
            ledger keeps the request's estimate.
        UNAVAILABLE: No reply reached the spike: the call failed, or the
            provider client rejected the reply and its usage with it. The
            ledger keeps the request's estimate.
    """

    REPORTED = "reported"
    NOT_REPORTED = "not_reported"
    UNAVAILABLE = "unavailable"


class AttemptOutcome(StrEnum):
    """How one request ended.

    Attributes:
        ANSWERED: A JSON object that follows the type's schema.
        INVALID_OUTPUT: A reply came back, but it was empty, not JSON, or broke the schema.
        ERROR: The call failed: an HTTP error, a timeout, or no response.
    """

    ANSWERED = "answered"
    INVALID_OUTPUT = "invalid_output"
    ERROR = "error"


@dataclass(frozen=True)
class Attempt:
    """One request of one case to one model.

    Attributes:
        case_id: The case.
        model_id: The candidate model that was asked.
        run: Which of the runs, from 1.
        outcome: How it ended.
        latency_seconds: The candidate's call, from sending to the reply or the failure.
        cost_usd: What OpenRouter charged; `None` unless `charge` is `REPORTED`.
        charge: Where the cost comes from.
        served_model: The model id OpenRouter reported, such as a dated id.
        provider: The upstream provider OpenRouter's routing metadata names.
        error: The error's class and message for a failure. These messages
            hold fixed words, the model id and a status, never content.
        answer: The schema-valid answer, for `ANSWERED`.
        score: The answer's score, for `ANSWERED`.
    """

    case_id: str
    model_id: str
    run: int
    outcome: AttemptOutcome
    latency_seconds: float
    cost_usd: float | None
    charge: ChargeSource
    served_model: str | None
    provider: str | None
    error: str | None
    answer: dict[str, object] | None
    score: AnswerScore | None


class NothingNamedTextModel(Generator):
    """Stands in for the text model with an answer that names nothing, so the step escalates."""

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        """Answer with the shared fields and an empty mention list.

        Args:
            request: The text model's request; it is not read.

        Returns:
            A free reply that names nothing.
        """
        return GenerationResult(
            text=json.dumps(_NOTHING_NAMED_ANSWER),
            structured=dict(_NOTHING_NAMED_ANSWER),
            tool_calls=(),
            finish_reason="stop",
            model=NOTHING_NAMED_MODEL,
            cost_usd=0.0,
        )


class RecordingGenerator(Generator):
    """Passes one request to a candidate and keeps its reply and how long it took.

    Attributes:
        reply: The candidate's reply, once it answered.
        latency_seconds: How long the call took, answered or failed.
    """

    def __init__(self, candidate: Generator) -> None:
        """Wrap a candidate.

        Args:
            candidate: The candidate's client.
        """
        self._candidate = candidate
        self.reply: GenerationResult | None = None
        self.latency_seconds = 0.0

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        """Send the request to the candidate, timing it.

        Args:
            request: The escalation request.

        Returns:
            The candidate's reply.

        Raises:
            ModelError: If the candidate's call failed.
        """
        started = time.perf_counter()
        try:
            self.reply = await self._candidate.generate(request)
        finally:
            self.latency_seconds = round(time.perf_counter() - started, _LATENCY_DECIMALS)
        return self.reply


@dataclass(frozen=True)
class ComparisonSetup:
    """What every request of a live run shares.

    Attributes:
        generators: Each candidate's client, by model id.
        store: Holds the cases' media, as a stored item's is held.
        temperature: Production's extraction temperature.
        max_output_tokens: Production's extraction output limit.
    """

    generators: Mapping[str, Generator]
    store: MediaStore
    temperature: float
    max_output_tokens: int


@dataclass(frozen=True)
class _Request:
    case: VideoCase
    media: PreparedMedia
    stored: Mapping[MediaInput, StoredMedia]
    model: CandidateModel
    run: int


def estimate_request_usd(
    model: CandidateModel, case: VideoCase, media: PreparedMedia, max_output_tokens: int
) -> float:
    """Return the most one request is expected to cost, on the generous side.

    Input tokens are the media's (by length for a video, per frame for the
    grid, one picture for an image) plus the wording, the post's text and the
    schema. Output is the full output limit, at the model's most expensive
    endpoint, then the safety factor.

    Args:
        model: The candidate.
        case: The case, for its text and type.
        media: The case's media.
        max_output_tokens: Production's output limit.

    Returns:
        The estimate in US dollars.
    """
    schema = CONTENT_TYPES.extraction_schema(case.expected.type_name).model_json_schema()
    text = (
        PIPELINE_PROMPTS.extraction_system,
        PIPELINE_PROMPTS.escalation_system,
        PIPELINE_PROMPTS.extraction_input,
        case.collection or "",
        case.caption or "",
        case.transcript or "",
        json.dumps(schema),
    )
    text_tokens = sum(len(part) for part in text) / TEXT_CHARACTERS_PER_TOKEN
    input_tokens = text_tokens + _media_tokens(model, media)
    usd = (
        input_tokens * model.input_usd_per_million
        + max_output_tokens * model.output_usd_per_million
    ) / TOKENS_PER_MILLION
    return usd * ESTIMATE_SAFETY_FACTOR


def _media_tokens(model: CandidateModel, media: PreparedMedia) -> float:
    if media.kind is MediaKind.IMAGE:
        return IMAGE_TOKENS
    if model.media_input is MediaInput.CONTACT_SHEET:
        return FRAMES_PER_VIDEO * IMAGE_TOKENS
    return (media.duration_seconds or 0.0) * VIDEO_TOKENS_PER_SECOND


def build_generators(
    http_client: httpx.AsyncClient, models: Sequence[CandidateModel], api_key: str
) -> dict[str, Generator]:
    """Create each candidate's client as production creates `ESCALATION_MODEL`'s.

    Args:
        http_client: A client from `app.models.factory.open_http_client`.
        models: The candidates.
        api_key: The OpenRouter key.

    Returns:
        The escalation client of each candidate, by model id.
    """
    return {
        model.model_id: build_model_clients(
            candidate_model_settings(api_key, model.model_id), http_client
        ).escalation_generator
        for model in models
    }


async def store_media(
    store: MediaStore, media: Sequence[PreparedMedia]
) -> list[dict[MediaInput, StoredMedia]]:
    """Put each case's files into the media store, as the fetch step stores an item's.

    Args:
        store: The store the extract step reads from.
        media: Each case's prepared media.

    Returns:
        For each case, what each kind of model is given: the video or image
        itself, and the frame grid of a video for an image-only model.
    """
    stored = []
    for prepared in media:
        user_id, item_id = uuid.uuid4(), uuid.uuid4()
        by_input = {}
        for media_input in MediaInput:
            file = prepared.file_for(media_input)
            key = await store.put(user_id, item_id, media_input.value, file.data)
            by_input[media_input] = StoredMedia(kind=file.kind, media_key=key, still_key=key)
        stored.append(by_input)
    return stored


async def run_comparison(
    setup: ComparisonSetup,
    models: Sequence[CandidateModel],
    cases: Sequence[VideoCase],
    media: Sequence[PreparedMedia],
    stored: Sequence[Mapping[MediaInput, StoredMedia]],
    runs: int,
    ledger: SpendLedger,
    attempts: list[Attempt],
) -> None:
    """Send every case to every model `runs` times, adding each attempt as it finishes.

    Args:
        setup: The candidates' clients, the media store and production's settings.
        models: The candidates, in report order.
        cases: The cases.
        media: Each case's prepared media, in the same order as `cases`.
        stored: Each case's stored media from `store_media`, in the same order.
        runs: How often each case goes to each model.
        ledger: Sets each request's estimate aside before it is sent.
        attempts: Where finished attempts are added, so a run that stops early
            keeps what it measured.

    Raises:
        ExceptionGroup: Holding `SpendCapExceededError` if a request would pass
            the cap. The requests still in flight are then cancelled.
    """
    slots = asyncio.Semaphore(CONCURRENT_REQUESTS)

    async def send(request: _Request) -> None:
        async with slots:
            attempts.append(await _send(setup, request, ledger))

    async with asyncio.TaskGroup() as group:
        for run in range(1, runs + 1):
            for case, prepared, files in zip(cases, media, stored, strict=True):
                for model in models:
                    group.create_task(send(_Request(case, prepared, files, model, run)))


async def _send(setup: ComparisonSetup, request: _Request, ledger: SpendLedger) -> Attempt:
    case, model = request.case, request.model
    reservation = ledger.reserve(
        estimate_request_usd(model, case, request.media, setup.max_output_tokens)
    )
    recorder = RecordingGenerator(setup.generators[model.model_id])
    extractor = Extractor(
        NothingNamedTextModel(),
        recorder,
        CONTENT_TYPES,
        PIPELINE_PROMPTS,
        setup.store,
        temperature=setup.temperature,
        max_output_tokens=setup.max_output_tokens,
    )
    post = PostText(caption=case.caption, collection=case.collection, transcript=case.transcript)
    try:
        result = await extractor.extract(
            case.expected.type_name, post, request.stored[model.media_input]
        )
    except ModelResponseError as error:
        attempt = _failed(request, AttemptOutcome.INVALID_OUTPUT, recorder, error)
    except ModelError as error:
        attempt = _failed(request, AttemptOutcome.ERROR, recorder, error)
    else:
        if not result.escalation.was_called or recorder.reply is None:
            raise RuntimeError("the extract step did not call the video model")
        attempt = _answered(request, recorder, recorder.reply)
    ledger.settle(reservation, attempt.cost_usd)
    logger.info(
        "attempt_finished",
        extra={
            "case": case.id,
            "model": model.model_id,
            "run": request.run,
            "outcome": attempt.outcome,
            "latency_seconds": attempt.latency_seconds,
            "cost_usd": attempt.cost_usd,
        },
    )
    return attempt


def _answered(request: _Request, recorder: RecordingGenerator, reply: GenerationResult) -> Attempt:
    schema = CONTENT_TYPES.extraction_schema(request.case.expected.type_name)
    # The step already checked this reply against the schema; this only reads it.
    answer = schema.model_validate(reply.structured).model_dump(mode="json")
    return Attempt(
        case_id=request.case.id,
        model_id=request.model.model_id,
        run=request.run,
        outcome=AttemptOutcome.ANSWERED,
        latency_seconds=recorder.latency_seconds,
        cost_usd=reply.cost_usd,
        charge=_charge_source(reply),
        served_model=reply.model,
        provider=reply.provider,
        error=None,
        answer=answer,
        score=score_answer(request.case.expected, answer),
    )


def _failed(
    request: _Request, outcome: AttemptOutcome, recorder: RecordingGenerator, error: ModelError
) -> Attempt:
    # A reply that broke the schema was still charged; a failed call has no reply.
    reply = recorder.reply
    return Attempt(
        case_id=request.case.id,
        model_id=request.model.model_id,
        run=request.run,
        outcome=outcome,
        latency_seconds=recorder.latency_seconds,
        cost_usd=reply.cost_usd if reply is not None else None,
        charge=_charge_source(reply),
        served_model=reply.model if reply is not None else None,
        provider=reply.provider if reply is not None else None,
        error=f"{type(error).__name__}: {error}",
        answer=None,
        score=None,
    )


def _charge_source(reply: GenerationResult | None) -> ChargeSource:
    if reply is None:
        return ChargeSource.UNAVAILABLE
    return ChargeSource.NOT_REPORTED if reply.cost_usd is None else ChargeSource.REPORTED
