import json
import tempfile
from pathlib import Path
from typing import Any

import httpx
import pytest

from scripts.spikes.video_models.cli import main
from scripts.spikes.video_models.production import (
    candidate_model_settings,
    env_example_values,
    production_pipeline_settings,
)
from scripts.spikes.video_models.settings import (
    API_KEY_ENVIRONMENT_VARIABLE,
    CANDIDATE_MODELS,
    CI_ENVIRONMENT_VARIABLE,
    REPOSITORY_ROOT,
    RUNS_PER_CASE,
)
from tests.spikes.video_support import (
    PRIVATE_CAPTION,
    FakeMediaReader,
    FakeOpenRouter,
    case_line,
    write_cases,
    write_media,
)

FAKE_KEY = "sk-test-not-a-real-key"
CASES = 2
ALL_REQUESTS = CASES * len(CANDIDATE_MODELS) * RUNS_PER_CASE


@pytest.fixture
def cases_file(tmp_path: Path) -> Path:
    lines = [
        case_line(write_media(tmp_path / "media", f"case-{index}.mp4"), case_id=f"case-{index}")
        for index in range(CASES)
    ]
    return write_cases(tmp_path, lines)


@pytest.fixture
def with_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(API_KEY_ENVIRONMENT_VARIABLE, FAKE_KEY)
    monkeypatch.delenv(CI_ENVIRONMENT_VARIABLE, raising=False)


def run(
    arguments: list[str],
    fake: FakeOpenRouter,
    reader: FakeMediaReader | None = None,
) -> int:
    return main(arguments, transport=fake.transport(), media_reader=reader or FakeMediaReader())


def live_arguments(cases_file: Path, output: Path, cap: str = "5") -> list[str]:
    return [
        "--cases",
        str(cases_file),
        "--live",
        "--output-dir",
        str(output),
        "--spent-so-far",
        "0",
        "--spend-cap",
        cap,
    ]


def log_lines(capsys: pytest.CaptureFixture[str], message: str) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if f'"message": "{message}"' in line
    ]


def test_dry_run_sends_nothing_needs_no_key_and_logs_the_plan(
    cases_file: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(API_KEY_ENVIRONMENT_VARIABLE, raising=False)
    fake = FakeOpenRouter()

    assert run(["--cases", str(cases_file)], fake) == 0

    assert fake.requests == []
    (plan,) = log_lines(capsys, "plan")
    assert plan["requests"] == ALL_REQUESTS
    assert set(plan["worst_case_usd_by_model"]) == {model.model_id for model in CANDIDATE_MODELS}
    assert plan["worst_case_usd"] == pytest.approx(sum(plan["worst_case_usd_by_model"].values()))


def test_live_run_without_a_key_sends_nothing(
    cases_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(API_KEY_ENVIRONMENT_VARIABLE, raising=False)
    fake = FakeOpenRouter()

    assert run(live_arguments(cases_file, tmp_path / "out"), fake) == 1

    assert fake.requests == []
    assert not (tmp_path / "out").exists()


@pytest.mark.usefixtures("with_key")
def test_live_run_in_ci_sends_nothing(
    cases_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(CI_ENVIRONMENT_VARIABLE, "true")
    fake = FakeOpenRouter()

    assert run(live_arguments(cases_file, tmp_path / "out"), fake) == 1

    assert fake.requests == []
    assert not (tmp_path / "out").exists()


@pytest.mark.usefixtures("with_key")
@pytest.mark.parametrize("missing", ["--output-dir", "--spent-so-far", "--spend-cap"])
def test_live_run_needs_an_output_folder_the_earlier_spend_and_a_cap(
    cases_file: Path, tmp_path: Path, missing: str
) -> None:
    arguments = live_arguments(cases_file, tmp_path / "out")
    position = arguments.index(missing)
    del arguments[position : position + 2]
    fake = FakeOpenRouter()

    assert run(arguments, fake) == 1

    assert fake.requests == []


@pytest.mark.usefixtures("with_key")
@pytest.mark.parametrize(("option", "value"), [("--spend-cap", "nan"), ("--spent-so-far", "-1")])
def test_amounts_that_are_not_real_dollars_are_refused(
    cases_file: Path, tmp_path: Path, option: str, value: str
) -> None:
    arguments = live_arguments(cases_file, tmp_path / "out")
    arguments[arguments.index(option) + 1] = value
    fake = FakeOpenRouter()

    assert run(arguments, fake) == 1

    assert fake.requests == []


@pytest.mark.usefixtures("with_key")
def test_a_plan_that_does_not_fit_under_the_cap_sends_nothing(
    cases_file: Path, tmp_path: Path
) -> None:
    fake = FakeOpenRouter()

    assert run(live_arguments(cases_file, tmp_path / "out", cap="0.0001"), fake) == 1

    assert fake.requests == []
    assert not (tmp_path / "out").exists()


@pytest.mark.usefixtures("with_key")
def test_cases_and_results_inside_the_repository_are_refused(
    cases_file: Path, tmp_path: Path
) -> None:
    fake = FakeOpenRouter()

    inside_output = live_arguments(cases_file, REPOSITORY_ROOT / "sav61-results")
    assert run(inside_output, fake) == 1
    assert run(["--cases", str(REPOSITORY_ROOT / "cases.jsonl")], fake) == 1

    assert fake.requests == []
    assert not (REPOSITORY_ROOT / "sav61-results").exists()


def test_media_that_cannot_be_prepared_stops_the_run_before_any_request(
    cases_file: Path,
) -> None:
    fake = FakeOpenRouter()

    assert run(["--cases", str(cases_file)], fake, FakeMediaReader(duration_seconds=None)) == 1


@pytest.mark.usefixtures("with_key")
def test_live_run_writes_both_reports_without_the_key_or_private_captions(
    cases_file: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "out"
    fake = FakeOpenRouter()

    assert run(live_arguments(cases_file, output), fake) == 0

    assert len(fake.requests) == ALL_REQUESTS
    markdown = (output / "report.md").read_text("utf-8")
    document = json.loads((output / "report.json").read_text("utf-8"))
    assert len(document["attempts"]) == ALL_REQUESTS
    assert [model["model_id"] for model in document["models"]] == [
        model.model_id for model in CANDIDATE_MODELS
    ]
    assert document["spend"]["run_finished"] is True
    for model in CANDIDATE_MODELS:
        assert f"`{model.model_id}`" in markdown
    written = markdown + json.dumps(document) + capsys.readouterr().out
    assert FAKE_KEY not in written
    assert PRIVATE_CAPTION not in written


@pytest.mark.usefixtures("with_key")
def test_the_media_copies_are_deleted_after_the_run(
    cases_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))

    assert run(live_arguments(cases_file, tmp_path / "out"), FakeOpenRouter()) == 0

    assert list(temporary.iterdir()) == []


@pytest.mark.usefixtures("with_key")
def test_an_earlier_report_is_never_overwritten(cases_file: Path, tmp_path: Path) -> None:
    output = tmp_path / "out"
    output.mkdir()
    (output / "report.md").write_text("earlier results", encoding="utf-8")
    fake = FakeOpenRouter()

    assert run(live_arguments(cases_file, output), fake) == 1

    assert fake.requests == []
    assert (output / "report.md").read_text("utf-8") == "earlier results"


@pytest.mark.usefixtures("with_key")
def test_a_run_that_breaks_midway_still_writes_what_it_spent(
    cases_file: Path, tmp_path: Path
) -> None:
    output = tmp_path / "out"
    sent: list[int] = []

    def break_on_the_fifth(request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        sent.append(1)
        if len(sent) >= 5:
            raise RuntimeError("the run broke")
        return FakeOpenRouter()(request)

    with pytest.raises(ExceptionGroup):
        run(live_arguments(cases_file, output), FakeOpenRouter(break_on_the_fifth))

    document = json.loads((output / "report.json").read_text("utf-8"))
    assert document["spend"]["run_finished"] is False
    assert document["spend"]["unconfirmed_this_run_usd"] > 0
    assert len(document["attempts"]) < ALL_REQUESTS
    assert "stopped early" in (output / "report.md").read_text("utf-8")


def test_candidates_get_productions_settings_except_the_key_model_and_retries() -> None:
    values = env_example_values()

    settings = candidate_model_settings(FAKE_KEY, "some/candidate")
    pipeline = production_pipeline_settings()

    assert settings.openrouter_api_key.get_secret_value() == FAKE_KEY
    assert settings.escalation_model == "some/candidate"
    assert settings.openrouter_max_attempts == 1
    assert str(settings.openrouter_base_url).rstrip("/") == values["openrouter_base_url"]
    assert settings.escalation_timeout_seconds == float(values["escalation_timeout_seconds"])
    assert pipeline.extraction_temperature == float(values["extraction_temperature"])
    assert pipeline.extraction_max_output_tokens == int(values["extraction_max_output_tokens"])


def test_the_environment_never_changes_a_candidates_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ESCALATION_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("EXTRACTION_TEMPERATURE", "0.9")

    assert candidate_model_settings(FAKE_KEY, "a/b").escalation_timeout_seconds == float(
        env_example_values()["escalation_timeout_seconds"]
    )
    assert production_pipeline_settings().extraction_temperature == float(
        env_example_values()["extraction_temperature"]
    )
