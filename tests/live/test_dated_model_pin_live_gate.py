"""The live dated model pin check is gated and keeps only anonymized evidence (SAV-50).

It never runs in CI or without the opt-in and a key, and its evidence holds
routing ids and statuses only.

Offline: the live module is run in this pytest process with `pytester`, with
building model clients and sending HTTP replaced by stubs that record any use.
Nothing here calls a model or any other external service, and the key is
synthetic.
"""

import json
import sys
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

import app.models.factory
from tests.live.test_dated_model_pin_live import (
    ENV_EXAMPLE,
    anonymized_exchange,
    env_example_model_settings,
    env_example_values,
    evidence_document,
    live_run_blocker,
)
from tests.models.support import load_fixture

pytest_plugins = ["pytester"]

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_MODULE = REPO_ROOT / "tests" / "live" / "test_dated_model_pin_live.py"
LIVE_MODULE_NAME = "tests.live.test_dated_model_pin_live"
LIVE_CASES = 1
SYNTHETIC_KEY = "synthetic-openrouter-key-0000"
DATED_TEXT_MODEL = "deepseek/deepseek-v4.1-flash-20260910"


class LiveClientUsedError(AssertionError):
    """A live model client or an HTTP request was used while the gate should hold."""


@pytest.fixture
def live_use(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Make building model clients and sending HTTP record the attempt and fail."""
    used: list[str] = []

    def refuse(name: str) -> object:
        def refused(*_args: object, **_kwargs: object) -> object:
            used.append(name)
            raise LiveClientUsedError(f"{name} was called")

        return refused

    monkeypatch.setattr(app.models.factory, "build_model_clients", refuse("build_model_clients"))
    monkeypatch.setattr(app.models.factory, "open_http_client", refuse("open_http_client"))
    monkeypatch.setattr(httpx.AsyncClient, "send", refuse("httpx.AsyncClient.send"))
    # Import the live module afresh, so its gate reads this test's environment.
    monkeypatch.delitem(sys.modules, LIVE_MODULE_NAME, raising=False)
    yield used


def run_live_module(pytester: pytest.Pytester) -> pytest.RunResult:
    return pytester.runpytest_inprocess(
        str(LIVE_MODULE),
        "-c",
        str(REPO_ROOT / "pyproject.toml"),
        "--rootdir",
        str(REPO_ROOT),
        "-p",
        "no:cacheprovider",
    )


def opt_in_with_synthetic_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIVE_MODEL_TESTS", "1")
    monkeypatch.setenv("OPENROUTER_API_KEY", SYNTHETIC_KEY)


def test_ci_skips_the_check_before_any_client_or_request(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, live_use: list[str]
) -> None:
    opt_in_with_synthetic_key(monkeypatch)
    monkeypatch.setenv("CI", "true")

    result = run_live_module(pytester)

    result.assert_outcomes(skipped=LIVE_CASES)
    result.stdout.fnmatch_lines(["*never runs in CI*"])
    assert live_use == []


def test_without_a_key_the_check_is_skipped_before_any_client_or_request(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, live_use: list[str]
) -> None:
    monkeypatch.setenv("LIVE_MODEL_TESTS", "1")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("CI", raising=False)

    result = run_live_module(pytester)

    result.assert_outcomes(skipped=LIVE_CASES)
    assert live_use == []


@pytest.mark.parametrize("ci", ["true", "1", "TRUE", "yes"])
def test_any_ci_value_blocks_the_live_check(ci: str) -> None:
    environ = {"CI": ci, "LIVE_MODEL_TESTS": "1", "OPENROUTER_API_KEY": SYNTHETIC_KEY}

    assert live_run_blocker(environ) is not None


@pytest.mark.parametrize(
    "environ",
    [
        {"OPENROUTER_API_KEY": SYNTHETIC_KEY},
        {"LIVE_MODEL_TESTS": "0", "OPENROUTER_API_KEY": SYNTHETIC_KEY},
        {"LIVE_MODEL_TESTS": "1"},
        {"LIVE_MODEL_TESTS": "1", "OPENROUTER_API_KEY": ""},
    ],
)
def test_without_the_opt_in_and_a_key_the_live_check_is_blocked(environ: dict[str, str]) -> None:
    assert live_run_blocker(environ) is not None


@pytest.mark.parametrize("ci", [None, "", "0", "false", "False"])
def test_a_local_opt_in_with_a_key_may_run(ci: str | None) -> None:
    environ = {"LIVE_MODEL_TESTS": "1", "OPENROUTER_API_KEY": SYNTHETIC_KEY}
    if ci is not None:
        environ["CI"] = ci

    assert live_run_blocker(environ) is None


def test_the_check_uses_the_text_model_and_pin_of_env_example_over_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A local `.env` with the dated id must not decide which id the check sends."""
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.partition("=")
        if separator and not name.lstrip().startswith("#"):
            monkeypatch.setenv(name.strip(), value.strip())
    monkeypatch.setenv("OPENROUTER_API_KEY", SYNTHETIC_KEY)
    monkeypatch.setenv("TEXT_MODEL", DATED_TEXT_MODEL)
    monkeypatch.setenv("TEXT_MODEL_PROVIDER", "synthetic/other")
    monkeypatch.setenv("TEXT_MODEL_PROVIDER_NAME", "SyntheticOther")

    settings = env_example_model_settings()

    values = env_example_values()
    assert settings.text_model == values["TEXT_MODEL"] != DATED_TEXT_MODEL
    assert settings.text_model_provider == values["TEXT_MODEL_PROVIDER"]
    assert settings.text_model_provider_name == values["TEXT_MODEL_PROVIDER_NAME"]
    assert settings.openrouter_api_key.get_secret_value() == SYNTHETIC_KEY


CHAT_PATH = "/api/v1/chat/completions"
RECORD_PATH = "/api/v1/model/deepseek/deepseek-v4.1-flash"


def test_evidence_of_a_chat_completion_keeps_only_routing_fields() -> None:
    body = load_fixture("dated_model/chat_completion_dated_model.json")

    exchange = anonymized_exchange("POST", CHAT_PATH, 200, body)

    assert set(exchange) == {"method", "path", "status", "model", "object", "openrouter_metadata"}
    metadata = exchange["openrouter_metadata"]
    assert isinstance(metadata, dict)
    assert set(metadata) == {"requested", "strategy", "summary", "attempt", "endpoints", "attempts"}
    assert metadata["endpoints"] == {
        "available": body["openrouter_metadata"]["endpoints"]["available"]
    }
    assert metadata["attempts"] == body["openrouter_metadata"]["attempts"]
    text = json.dumps(exchange)
    for dropped in ("Example Roasters", "gen-synthetic", "usage", "choices", "region", "is_byok"):
        assert dropped not in text


def test_evidence_of_a_model_record_keeps_only_its_id_and_canonical_slug() -> None:
    body = load_fixture("dated_model/model_record.json")

    exchange = anonymized_exchange("GET", RECORD_PATH, 200, body)

    assert exchange == {
        "method": "GET",
        "path": RECORD_PATH,
        "status": 200,
        "data": {
            "id": "deepseek/deepseek-v4.1-flash",
            "canonical_slug": "deepseek/deepseek-v4.1-flash-20260910",
        },
    }


def test_evidence_of_an_unreadable_answer_keeps_only_its_status() -> None:
    assert anonymized_exchange("POST", CHAT_PATH, 502, None) == {
        "method": "POST",
        "path": CHAT_PATH,
        "status": 502,
    }


def test_the_evidence_document_names_its_provenance_and_holds_no_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", SYNTHETIC_KEY)
    values = env_example_values()

    document = evidence_document(values, [], "passed", "0" * 40)

    provenance = document["provenance"]
    assert isinstance(provenance, dict)
    assert provenance["tested_commit"] == "0" * 40
    assert provenance["configured_model"] == values["TEXT_MODEL"]
    assert provenance["language"] == "en"
    assert SYNTHETIC_KEY not in json.dumps(document)
