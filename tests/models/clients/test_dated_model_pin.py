"""The provider pin accepts the dated id of the configured model, and nothing else (SAV-50).

OpenRouter names the model that served a reply by its dated id
(`deepseek/deepseek-v4.1-flash-20260910`) while the request asks for the undated
one. The pin must still refuse every other model, every other provider and every
unproven route.
"""

from collections.abc import Callable
from typing import Any

import pytest

from app.models.base import GenerationRequest, Message
from app.models.clients.chat_completions import ProviderPin
from app.models.clients.deepseek import DeepSeekGenerator
from app.models.errors import ProviderPinViolationError
from app.models.openrouter.transport import OpenRouterTransport
from tests.models.conftest import Connect
from tests.models.support import (
    CHAT_COMPLETIONS_URL,
    TIMEOUT_SECONDS,
    json_response,
    load_fixture,
)

DATED_REPLY = "dated_model/chat_completion_dated_model.json"
UNDATED_MODEL = "deepseek/deepseek-v4.1-flash"
DATED_MODEL = "deepseek/deepseek-v4.1-flash-20260910"
PIN = ProviderPin(slug="coreweave/fp8", name="CoreWeave")
QUESTION = GenerationRequest(messages=[Message(role="user", content="a question")])
# Text the fixture's reply carries; no error may quote it.
REPLY_CONTENT = "Example Roasters"

LOOK_ALIKE_MODELS = [
    f"{UNDATED_MODEL}-pro",
    f"{UNDATED_MODEL}-pro-20260910",
    f"{DATED_MODEL}-pro",
    f"{UNDATED_MODEL}-1017",
    f"{UNDATED_MODEL}20260910",
    f"{UNDATED_MODEL}-2026091",
    f"{UNDATED_MODEL}-202609100",
    f"{UNDATED_MODEL}-2026-09-10",
    f"{UNDATED_MODEL}-20261310",
    f"{UNDATED_MODEL}-20260231",
    f"{UNDATED_MODEL}-٢٠٢٦٠٩١٠",
    f"{UNDATED_MODEL}-20260910 ",
    f"{UNDATED_MODEL}:20260910",
    f"{UNDATED_MODEL.upper()}-20260910",
    "deepseek/deepseek-v4.1-20260910",
    "deepseek/deepseek-v4-flash-20260910",
    "deepseek/deepseek-v4.1-pro-20260910",
]


def generator(transport: OpenRouterTransport, model: str = UNDATED_MODEL) -> DeepSeekGenerator:
    return DeepSeekGenerator(
        transport,
        url=CHAT_COMPLETIONS_URL,
        model=model,
        timeout_seconds=TIMEOUT_SECONDS,
        provider_pin=PIN,
    )


def selected_endpoint(body: dict[str, Any]) -> dict[str, Any]:
    endpoint: dict[str, Any] = body["openrouter_metadata"]["endpoints"]["available"][0]
    return endpoint


def attempts(body: dict[str, Any]) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = body["openrouter_metadata"]["attempts"]
    return history


def served_as(model: str) -> Callable[[dict[str, Any]], None]:
    """Make the selected endpoint and the attempt name `model`."""

    def change(body: dict[str, Any]) -> None:
        selected_endpoint(body)["model"] = model
        attempts(body)[0]["model"] = model

    return change


def fallback_from(provider: str, model: str) -> Callable[[dict[str, Any]], None]:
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


async def test_reply_served_under_the_dated_id_of_the_configured_model_is_accepted(
    connect: Connect,
) -> None:
    _, transport = connect([json_response(dated_reply())])

    result = await generator(transport).generate(QUESTION)

    assert result.provider == "CoreWeave"
    assert result.text


async def test_retry_on_the_pinned_provider_under_the_dated_id_is_accepted(
    connect: Connect,
) -> None:
    _, transport = connect([json_response(dated_reply(fallback_from("CoreWeave", DATED_MODEL)))])

    result = await generator(transport).generate(QUESTION)

    assert result.provider == "CoreWeave"


@pytest.mark.parametrize("served_model", LOOK_ALIKE_MODELS)
async def test_another_or_look_alike_model_is_refused_and_named(
    connect: Connect, served_model: str
) -> None:
    _, transport = connect([json_response(dated_reply(served_as(served_model)))])

    with pytest.raises(ProviderPinViolationError, match="another model") as raised:
        await generator(transport).generate(QUESTION)

    assert raised.value.actual_model == served_model
    assert f"model '{served_model}'" in str(raised.value)
    assert REPLY_CONTENT not in str(raised.value)


@pytest.mark.parametrize("provider", ["DeepInfra", "DeepSeek"])
async def test_dated_id_from_another_provider_is_refused(connect: Connect, provider: str) -> None:
    body = dated_reply()
    selected_endpoint(body)["provider"] = provider
    _, transport = connect([json_response(body)])

    with pytest.raises(ProviderPinViolationError, match="another provider") as raised:
        await generator(transport).generate(QUESTION)

    assert raised.value.actual_provider == provider
    assert f"provider '{provider}'" in str(raised.value)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (fallback_from("DeepInfra", DATED_MODEL), "tried another provider"),
        (fallback_from("CoreWeave", f"{UNDATED_MODEL}-pro"), "tried another model"),
        (fallback_from("CoreWeave", "deepseek/deepseek-v4.1-pro-20260910"), "tried another model"),
        (
            lambda body: attempts(body).__setitem__(
                0, {"provider": "CoreWeave", "model": f"{DATED_MODEL}-pro", "status": 200}
            ),
            "tried another model",
        ),
    ],
)
async def test_every_recorded_attempt_must_be_the_pinned_provider_and_model(
    connect: Connect, change: Callable[[dict[str, Any]], None], problem: str
) -> None:
    _, transport = connect([json_response(dated_reply(change))])

    with pytest.raises(ProviderPinViolationError, match=problem):
        await generator(transport).generate(QUESTION)


@pytest.mark.parametrize(
    "change",
    [
        lambda body: body.pop("openrouter_metadata"),
        lambda body: body["openrouter_metadata"].pop("attempt"),
        lambda body: body["openrouter_metadata"].__setitem__("attempt", 2),
        lambda body: selected_endpoint(body).__setitem__("selected", False),
        lambda body: body.update(provider="DeepSeek"),
    ],
)
async def test_unproven_route_under_the_dated_id_is_still_refused(
    connect: Connect, change: Callable[[dict[str, Any]], None]
) -> None:
    _, transport = connect([json_response(dated_reply(change))])

    with pytest.raises(ProviderPinViolationError):
        await generator(transport).generate(QUESTION)


async def test_explicitly_dated_configured_id_must_match_exactly(connect: Connect) -> None:
    _, transport = connect([json_response(dated_reply())])

    result = await generator(transport, model=DATED_MODEL).generate(QUESTION)

    assert result.provider == "CoreWeave"


@pytest.mark.parametrize(
    "served_model", [UNDATED_MODEL, f"{UNDATED_MODEL}-20261001", f"{DATED_MODEL}-20261001"]
)
async def test_explicitly_dated_configured_id_refuses_any_other_date(
    connect: Connect, served_model: str
) -> None:
    _, transport = connect([json_response(dated_reply(served_as(served_model)))])

    with pytest.raises(ProviderPinViolationError, match="another model") as raised:
        await generator(transport, model=DATED_MODEL).generate(QUESTION)

    assert raised.value.actual_model == served_model


async def test_model_refusal_names_the_served_model_not_the_provider(connect: Connect) -> None:
    served_model = f"{UNDATED_MODEL}-pro"
    _, transport = connect([json_response(dated_reply(served_as(served_model)))])

    with pytest.raises(ProviderPinViolationError) as raised:
        await generator(transport).generate(QUESTION)

    assert str(raised.value) == (
        f"generate with {UNDATED_MODEL} is not proven to be served by the pinned provider "
        f"'CoreWeave': the selected endpoint serves another model (model '{served_model}')"
    )
    assert raised.value.actual_provider is None
