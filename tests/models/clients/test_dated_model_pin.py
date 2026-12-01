"""The pin accepts the dated id OpenRouter's model record links to the configured id (SAV-50).

OpenRouter names the model that served a reply by its dated id
(`deepseek/deepseek-v4.1-flash-20260910`) while the request asks for the
routable one. Only the model record's `canonical_slug` links the two, so that
is the only dated id accepted. Every other model, every other provider, every
unproven route and every model record that cannot be read is still refused.
"""

from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest

from app.config.models import ModelSettings
from app.models.base import GenerationRequest, Message
from app.models.clients.chat_completions import ProviderPin
from app.models.clients.deepseek import DeepSeekGenerator
from app.models.errors import ProviderPinViolationError
from app.models.factory import build_model_clients, open_http_client
from app.models.openrouter.catalog import ModelCatalog
from app.models.openrouter.transport import OpenRouterTransport
from tests.model_environment import MODEL_ENVIRONMENT
from tests.models.conftest import Connect
from tests.models.model_records import (
    MODEL_RECORD_URL,
    ModelRecordAnswer,
    ModelRecords,
    found,
    model_catalog,
    not_found,
    recorded_record,
)
from tests.models.support import (
    CHAT_COMPLETIONS_URL,
    TIMEOUT_SECONDS,
    json_response,
    load_fixture,
)

DATED_REPLY = "dated_model/chat_completion_dated_model.json"
UNDATED_MODEL = "deepseek/deepseek-v4.1-flash"
DATED_MODEL = "deepseek/deepseek-v4.1-flash-20260910"
FABRICATED_DATE_MODEL = "deepseek/deepseek-v4.1-flash-20000101"
NEWER_SNAPSHOT = "deepseek/deepseek-v4.1-flash-20261120"
PIN = ProviderPin(slug="coreweave/fp8", name="CoreWeave")
QUESTION = GenerationRequest(messages=[Message(role="user", content="a question")])
# Text the fixture's reply carries; no error may quote it.
REPLY_CONTENT = "Example Roasters"

ANOTHER_MODEL = [
    FABRICATED_DATE_MODEL,
    "deepseek/deepseek-v4.1-flash-20261001",
    f"{UNDATED_MODEL}-pro",
    f"{DATED_MODEL}-pro",
    f"{UNDATED_MODEL}-1017",
    DATED_MODEL.upper(),
    "deepseek/deepseek-v4.1-pro-20260910",
    "deepseek/deepseek-v4-flash-20260910",
]


def selected_endpoint(body: dict[str, Any]) -> dict[str, Any]:
    endpoint: dict[str, Any] = body["openrouter_metadata"]["endpoints"]["available"][0]
    return endpoint


def attempts(body: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the attempt history, first writing the one attempt the reply stands for.

    The recorded reply made one attempt and, as OpenRouter's guide allows, has
    no `attempts` list. A test that edits the history starts from that attempt:
    the selected endpoint, successful.
    """
    metadata = body["openrouter_metadata"]
    if "attempts" not in metadata:
        selected = selected_endpoint(body)
        metadata["attempts"] = [
            {"provider": selected["provider"], "model": selected["model"], "status": 200}
        ]
    history: list[dict[str, Any]] = metadata["attempts"]
    return history


def served_as(model: str) -> Callable[[dict[str, Any]], None]:
    """Make the selected endpoint, and the attempt history if the reply has one, name `model`."""

    def change(body: dict[str, Any]) -> None:
        selected_endpoint(body)["model"] = model
        for attempt in body["openrouter_metadata"].get("attempts", []):
            attempt["model"] = model

    return change


def earlier_attempt(provider: str, model: str) -> Callable[[dict[str, Any]], None]:
    """Make the reply the second attempt, after a failed one at `provider` with `model`."""

    def change(body: dict[str, Any]) -> None:
        body["openrouter_metadata"]["attempt"] = 2
        attempts(body).insert(0, {"provider": provider, "model": model, "status": 502})

    return change


def dated_reply(change: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    body = load_fixture(DATED_REPLY)
    if change is not None:
        change(body)
    return body


def record_with(**fields: object) -> dict[str, Any]:
    record = recorded_record()
    record["data"].update(fields)
    return record


@asynccontextmanager
async def pinned(
    connect: Connect,
    reply: dict[str, Any],
    answers: Sequence[ModelRecordAnswer] = (found(),),
    model: str = UNDATED_MODEL,
) -> AsyncIterator[tuple[DeepSeekGenerator, ModelRecords]]:
    """A pinned text model whose call gets `reply` and whose record reads get `answers`."""
    records = ModelRecords(answers)
    _, transport = connect([json_response(reply)])
    async with model_catalog(records) as catalog:
        yield generator(transport, catalog, model), records


def generator(
    transport: OpenRouterTransport, catalog: ModelCatalog, model: str = UNDATED_MODEL
) -> DeepSeekGenerator:
    return DeepSeekGenerator(
        transport,
        url=CHAT_COMPLETIONS_URL,
        model=model,
        timeout_seconds=TIMEOUT_SECONDS,
        provider_pin=PIN,
        model_catalog=catalog,
    )


async def test_reply_under_the_dated_id_the_model_record_links_is_accepted(
    connect: Connect,
) -> None:
    reply = dated_reply()
    # The recorded reply as it came: one attempt, no attempt list, the dated id
    # only on the selected endpoint.
    assert "attempts" not in reply["openrouter_metadata"]
    assert selected_endpoint(reply)["model"] == DATED_MODEL
    async with pinned(connect, reply) as (text_model, records):
        result = await text_model.generate(QUESTION)

    assert result.provider == "CoreWeave"
    assert result.text
    assert records.urls == [MODEL_RECORD_URL]


async def test_the_model_record_is_read_once_and_kept(connect: Connect) -> None:
    records = ModelRecords([found()])
    _, transport = connect([json_response(dated_reply()), json_response(dated_reply())])
    async with model_catalog(records) as catalog:
        text_model = generator(transport, catalog)
        await text_model.generate(QUESTION)
        await text_model.generate(QUESTION)

    assert records.urls == [MODEL_RECORD_URL]


async def test_reply_under_the_configured_id_needs_no_model_record(connect: Connect) -> None:
    async with pinned(connect, dated_reply(served_as(UNDATED_MODEL))) as (text_model, records):
        result = await text_model.generate(QUESTION)

    assert result.provider == "CoreWeave"
    assert records.requests == []


async def test_a_newer_snapshot_is_accepted_after_one_fresh_read(connect: Connect) -> None:
    answers = [found(), found(record_with(canonical_slug=NEWER_SNAPSHOT))]
    reply = dated_reply(served_as(NEWER_SNAPSHOT))
    async with pinned(connect, reply, answers) as (text_model, records):
        result = await text_model.generate(QUESTION)

    assert result.provider == "CoreWeave"
    assert records.urls == [MODEL_RECORD_URL, MODEL_RECORD_URL]


@pytest.mark.parametrize("served_model", ANOTHER_MODEL)
async def test_a_model_the_record_does_not_link_is_refused_and_named(
    connect: Connect, served_model: str
) -> None:
    async with pinned(connect, dated_reply(served_as(served_model))) as (text_model, records):
        with pytest.raises(ProviderPinViolationError, match="another model") as raised:
            await text_model.generate(QUESTION)

    assert raised.value.actual_model == served_model
    assert f"model '{served_model}'" in str(raised.value)
    assert REPLY_CONTENT not in str(raised.value)
    # The kept link did not match, so the record was read once more before refusing.
    assert records.urls == [MODEL_RECORD_URL, MODEL_RECORD_URL]


async def test_a_record_that_links_another_dated_model_is_refused(connect: Connect) -> None:
    answers = [found(record_with(canonical_slug=NEWER_SNAPSHOT))]
    async with pinned(connect, dated_reply(), answers) as (text_model, _):
        with pytest.raises(ProviderPinViolationError, match="another model") as raised:
            await text_model.generate(QUESTION)

    assert raised.value.actual_model == DATED_MODEL


@pytest.mark.parametrize(
    "answers",
    [
        [not_found()],
        [found(record_with(id="deepseek/deepseek-v4.1-pro"))],
        [found(record_with(canonical_slug=UNDATED_MODEL))],
    ],
    ids=["no-record", "record-for-another-id", "canonical-is-the-id-itself"],
)
async def test_without_a_link_in_the_model_record_only_the_configured_id_passes(
    connect: Connect, answers: list[ModelRecordAnswer]
) -> None:
    async with pinned(connect, dated_reply(), answers) as (text_model, _):
        with pytest.raises(ProviderPinViolationError, match="another model") as raised:
            await text_model.generate(QUESTION)

    assert raised.value.actual_model == DATED_MODEL


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (httpx.ConnectTimeout("synthetic"), "could not be fetched"),
        (httpx.ConnectError("synthetic"), "could not be fetched"),
        ((503, {"error": {"code": 503, "message": "synthetic"}}), "HTTP 503"),
        ((500, {}), "HTTP 500"),
        ((401, {"error": {"code": 401, "message": "synthetic"}}), "HTTP 401"),
        ((200, b"not json"), "no id or canonical_slug"),
        ((200, []), "no id or canonical_slug"),
        ((200, {"error": {"code": 404, "message": "synthetic"}}), "no id or canonical_slug"),
        ((200, {"data": "deepseek/deepseek-v4.1-flash"}), "no id or canonical_slug"),
        ((200, record_with(canonical_slug=None)), "no id or canonical_slug"),
        ((200, record_with(canonical_slug=20260910)), "no id or canonical_slug"),
        ((200, record_with(canonical_slug="")), "no id or canonical_slug"),
        ((200, record_with(id=None)), "no id or canonical_slug"),
    ],
)
async def test_an_unreadable_model_record_refuses_the_dated_reply(
    connect: Connect, answer: ModelRecordAnswer, problem: str
) -> None:
    async with pinned(connect, dated_reply(), [answer]) as (text_model, _):
        with pytest.raises(ProviderPinViolationError, match=problem) as raised:
            await text_model.generate(QUESTION)

    assert "model record" in raised.value.problem
    assert raised.value.actual_model == DATED_MODEL
    assert "synthetic" not in str(raised.value)


async def test_a_failed_fresh_read_refuses_even_after_a_good_one(connect: Connect) -> None:
    answers = [found(), (503, {})]
    async with pinned(connect, dated_reply(served_as(NEWER_SNAPSHOT)), answers) as (
        text_model,
        _,
    ):
        with pytest.raises(ProviderPinViolationError, match="HTTP 503"):
            await text_model.generate(QUESTION)


@pytest.mark.parametrize("provider", ["DeepInfra", "DeepSeek"])
async def test_the_dated_id_from_another_provider_is_refused_without_a_record_read(
    connect: Connect, provider: str
) -> None:
    body = dated_reply()
    selected_endpoint(body)["provider"] = provider
    async with pinned(connect, body) as (text_model, records):
        with pytest.raises(ProviderPinViolationError, match="another provider") as raised:
            await text_model.generate(QUESTION)

    assert raised.value.actual_provider == provider
    assert f"provider '{provider}'" in str(raised.value)
    assert records.requests == []


async def test_a_retry_on_the_pinned_provider_under_the_linked_ids_is_accepted(
    connect: Connect,
) -> None:
    reply = dated_reply(earlier_attempt("CoreWeave", UNDATED_MODEL))
    async with pinned(connect, reply) as (text_model, _):
        result = await text_model.generate(QUESTION)

    assert result.provider == "CoreWeave"


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (earlier_attempt("DeepInfra", DATED_MODEL), "tried another provider"),
        (earlier_attempt("CoreWeave", FABRICATED_DATE_MODEL), "tried another model"),
        (earlier_attempt("CoreWeave", NEWER_SNAPSHOT), "tried another model"),
        (
            earlier_attempt("CoreWeave", "deepseek/deepseek-v4.1-pro-20260910"),
            "tried another model",
        ),
        (
            lambda body: attempts(body).__setitem__(
                0, {"provider": "CoreWeave", "model": FABRICATED_DATE_MODEL, "status": 200}
            ),
            "tried another model",
        ),
    ],
)
async def test_every_recorded_attempt_must_be_the_pinned_provider_and_a_linked_id(
    connect: Connect, change: Callable[[dict[str, Any]], None], problem: str
) -> None:
    async with pinned(connect, dated_reply(change)) as (text_model, _):
        with pytest.raises(ProviderPinViolationError, match=problem):
            await text_model.generate(QUESTION)


@pytest.mark.parametrize(
    "change",
    [
        lambda body: body.pop("openrouter_metadata"),
        lambda body: body["openrouter_metadata"].pop("attempt"),
        lambda body: body["openrouter_metadata"].__setitem__("attempt", 2),
        lambda body: selected_endpoint(body).__setitem__("selected", False),
        lambda body: body.update(provider="DeepSeek"),
    ],
    ids=["cache-replay", "no-attempt-number", "incomplete-history", "none-selected", "contra"],
)
async def test_an_unproven_route_under_the_dated_id_is_still_refused(
    connect: Connect, change: Callable[[dict[str, Any]], None]
) -> None:
    async with pinned(connect, dated_reply(change)) as (text_model, _):
        with pytest.raises(ProviderPinViolationError):
            await text_model.generate(QUESTION)


async def test_an_explicitly_dated_configured_id_matches_itself_without_a_record_read(
    connect: Connect,
) -> None:
    async with pinned(connect, dated_reply(), model=DATED_MODEL) as (text_model, records):
        result = await text_model.generate(QUESTION)

    assert result.provider == "CoreWeave"
    assert records.requests == []


DATED_CONFIG_RECORDS = {
    "record-links-newer": [found(record_with(id=DATED_MODEL, canonical_slug=NEWER_SNAPSHOT))],
    "no-record": [not_found()],
    "record-unavailable": [(503, {})],
    "record-timeout": [httpx.ConnectTimeout("synthetic")],
}


@pytest.mark.parametrize("answers", DATED_CONFIG_RECORDS.values(), ids=DATED_CONFIG_RECORDS.keys())
@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (served_as(NEWER_SNAPSHOT), "the selected endpoint serves another model"),
        (served_as(UNDATED_MODEL), "the selected endpoint serves another model"),
        (earlier_attempt("CoreWeave", NEWER_SNAPSHOT), "the router tried another model"),
        (earlier_attempt("CoreWeave", UNDATED_MODEL), "the router tried another model"),
    ],
    ids=["newer-selected", "undated-selected", "newer-attempt", "undated-attempt"],
)
async def test_an_explicitly_dated_configured_id_stays_exact_whatever_the_record_says(
    connect: Connect,
    answers: list[ModelRecordAnswer],
    change: Callable[[dict[str, Any]], None],
    problem: str,
) -> None:
    reply = dated_reply(change)
    async with pinned(connect, reply, answers, model=DATED_MODEL) as (text_model, records):
        with pytest.raises(ProviderPinViolationError, match=problem) as raised:
            await text_model.generate(QUESTION)

    assert raised.value.actual_model in {NEWER_SNAPSHOT, UNDATED_MODEL}
    assert records.requests == []


async def test_the_refusal_names_the_served_model_not_the_provider(connect: Connect) -> None:
    served_model = f"{UNDATED_MODEL}-pro"
    async with pinned(connect, dated_reply(served_as(served_model))) as (text_model, _):
        with pytest.raises(ProviderPinViolationError) as raised:
            await text_model.generate(QUESTION)

    assert str(raised.value) == (
        f"generate with {UNDATED_MODEL} is not proven to be served by the pinned provider "
        f"'CoreWeave': the selected endpoint serves another model (model '{served_model}')"
    )
    assert raised.value.actual_provider is None


def test_a_pin_without_a_catalog_cannot_be_built(connect: Connect) -> None:
    _, transport = connect([])
    with pytest.raises(ValueError, match="given together"):
        DeepSeekGenerator(
            transport,
            url=CHAT_COMPLETIONS_URL,
            model=UNDATED_MODEL,
            timeout_seconds=TIMEOUT_SECONDS,
            provider_pin=PIN,
            model_catalog=None,  # type: ignore[arg-type]
        )


async def test_the_factory_reads_the_record_over_the_shared_client_and_base_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in MODEL_ENVIRONMENT.items():
        monkeypatch.setenv(name, value)
    settings = ModelSettings(_env_file=None)
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "GET":
            return json_response(recorded_record())
        return json_response(dated_reply())

    async with open_http_client(settings, httpx.MockTransport(handle)) as http_client:
        result = await build_model_clients(settings, http_client).text_generator.generate(QUESTION)

    assert result.provider == "CoreWeave"
    record_read = seen[1]
    assert (record_read.method, str(record_read.url)) == ("GET", MODEL_RECORD_URL)
    assert (
        record_read.headers["Authorization"] == f"Bearer {MODEL_ENVIRONMENT['OPENROUTER_API_KEY']}"
    )
    assert record_read.extensions["timeout"]["read"] == float(
        MODEL_ENVIRONMENT["TEXT_TIMEOUT_SECONDS"]
    )
