import base64
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.models.factory import open_http_client
from app.pipeline.media.storage import LocalMediaStore
from app.pipeline.prompts import PIPELINE_PROMPTS
from app.types.registry import CONTENT_TYPES
from scripts.spikes.model_choices.budget import SpendCapExceededError, SpendLedger
from scripts.spikes.video_models.cases import NONE_LABEL, VideoCase
from scripts.spikes.video_models.media import PreparedMedia, prepare_media
from scripts.spikes.video_models.production import (
    candidate_model_settings,
    production_pipeline_settings,
)
from scripts.spikes.video_models.report import summarize
from scripts.spikes.video_models.runner import (
    Attempt,
    AttemptOutcome,
    ChargeSource,
    ComparisonSetup,
    build_generators,
    estimate_request_usd,
    run_comparison,
    store_media,
)
from scripts.spikes.video_models.scoring import NameCheck
from scripts.spikes.video_models.settings import (
    CANDIDATE_MODELS,
    FRAMES_PER_VIDEO,
    IMAGE_TOKENS,
    TOKENS_PER_MILLION,
    VIDEO_TOKENS_PER_SECOND,
    CandidateModel,
    MediaInput,
)
from tests.spikes.video_support import (
    PRIVATE_CAPTION,
    REPLY_COST,
    SHEET_BYTES,
    VIDEO_SECONDS,
    FakeMediaReader,
    FakeOpenRouter,
    case_line,
    fixture_reply,
    write_media,
)

VIDEO_MODEL = CANDIDATE_MODELS[0]
SHEET_MODEL = next(
    model for model in CANDIDATE_MODELS if model.media_input is MediaInput.CONTACT_SHEET
)
GENEROUS_CAP = 100.0
FAKE_KEY = "sk-test-not-a-real-key"
PIPELINE = production_pipeline_settings()


NAMED = ("Example Roasters",)


async def prepared_cases(
    tmp_path: Path, count: int = 1, name: object = NAMED
) -> tuple[list[VideoCase], list[PreparedMedia]]:
    cases = [
        VideoCase.model_validate(
            case_line(
                write_media(tmp_path / "media", f"case-{index}.mp4"),
                case_id=f"case-{index}",
                name=name,
            )
        )
        for index in range(count)
    ]
    return cases, list(await prepare_media(cases, FakeMediaReader()))


async def compare(
    tmp_path: Path,
    fake: FakeOpenRouter,
    models: Sequence[CandidateModel],
    *,
    cases: int = 1,
    runs: int = 1,
    ledger: SpendLedger | None = None,
    name: object = NAMED,
) -> list[Attempt]:
    case_list, media = await prepared_cases(tmp_path, cases, name)
    store = LocalMediaStore(tmp_path / "store")
    attempts: list[Attempt] = []
    key_settings = candidate_model_settings(FAKE_KEY, models[0].model_id)
    async with open_http_client(key_settings, fake.transport()) as http_client:
        setup = ComparisonSetup(
            generators=build_generators(http_client, models, FAKE_KEY),
            store=store,
            temperature=PIPELINE.extraction_temperature,
            max_output_tokens=PIPELINE.extraction_max_output_tokens,
        )
        await run_comparison(
            setup,
            models,
            case_list,
            media,
            await store_media(store, media),
            runs,
            ledger or SpendLedger(cap_usd=GENEROUS_CAP, spent_before_usd=0.0),
            attempts,
        )
    return attempts


def media_parts(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [part for part in body["messages"][1]["content"] if part["type"] != "text"]


async def test_a_video_model_gets_productions_escalation_request_with_the_video(
    tmp_path: Path,
) -> None:
    fake = FakeOpenRouter()

    await compare(tmp_path, fake, [VIDEO_MODEL])

    (body,) = fake.bodies
    assert body["model"] == VIDEO_MODEL.model_id
    assert body["messages"][0] == {
        "role": "system",
        "content": PIPELINE_PROMPTS.extraction_system + "\n\n" + PIPELINE_PROMPTS.escalation_system,
    }
    assert body["messages"][1]["content"][0] == {
        "type": "text",
        "text": PIPELINE_PROMPTS.extraction_input.format(
            collection="Food", caption=PRIVATE_CAPTION, transcript=PIPELINE_PROMPTS.missing_value
        ),
    }
    (video,) = media_parts(body)
    assert video["video_url"]["url"] == (
        "data:video/mp4;base64," + base64.b64encode(b"synthetic video").decode()
    )
    schema = body["response_format"]["json_schema"]
    assert schema["strict"] is True
    assert schema["schema"] == CONTENT_TYPES.extraction_schema("place").model_json_schema()
    assert (body["temperature"], body["max_tokens"]) == (
        PIPELINE.extraction_temperature,
        PIPELINE.extraction_max_output_tokens,
    )


async def test_an_image_only_model_gets_the_frame_grid_as_one_image(tmp_path: Path) -> None:
    fake = FakeOpenRouter()

    await compare(tmp_path, fake, [SHEET_MODEL])

    (image,) = media_parts(fake.bodies[0])
    assert image["image_url"]["url"] == (
        "data:image/jpeg;base64," + base64.b64encode(SHEET_BYTES).decode()
    )


async def test_an_answer_is_scored_and_its_charge_model_and_provider_kept(tmp_path: Path) -> None:
    ledger = SpendLedger(cap_usd=GENEROUS_CAP, spent_before_usd=0.0)

    (attempt,) = await compare(tmp_path, FakeOpenRouter(), [VIDEO_MODEL], ledger=ledger)

    assert attempt.outcome is AttemptOutcome.ANSWERED
    assert attempt.cost_usd == REPLY_COST
    assert attempt.served_model == "google/gemini-3.5-flash-lite-20260721"
    assert attempt.provider == "Google AI Studio"
    assert attempt.score is not None
    assert (attempt.score.name_correct, attempt.score.area_correct) == (True, True)
    assert attempt.score.category_correct is True
    assert ledger.returned_usd == REPLY_COST
    assert ledger.unconfirmed_usd == 0.0


async def test_an_answer_that_names_nothing_is_the_candidates_own(tmp_path: Path) -> None:
    nothing = {"summary": "A café.", "category": "cafe", "tags": [], "entities": []}
    fake = FakeOpenRouter(lambda request, body: fixture_reply(nothing))

    (attempt,) = await compare(tmp_path, fake, [VIDEO_MODEL], name=NONE_LABEL)

    assert attempt.answer == nothing
    assert attempt.score is not None
    assert attempt.score.hallucinated_name is NameCheck.CLEAN
    assert attempt.score.category_correct is True


async def test_every_case_goes_to_every_model_in_every_run(tmp_path: Path) -> None:
    fake = FakeOpenRouter()

    attempts = await compare(tmp_path, fake, CANDIDATE_MODELS, cases=2, runs=3)

    keys = {(attempt.case_id, attempt.model_id, attempt.run) for attempt in attempts}
    assert len(attempts) == len(keys) == 2 * len(CANDIDATE_MODELS) * 3
    assert len(fake.requests) == len(attempts)


async def test_a_failed_call_is_an_error_and_is_not_retried(tmp_path: Path) -> None:
    fake = FakeOpenRouter(lambda request, body: httpx.Response(503, json={"error": {"code": 503}}))
    ledger = SpendLedger(cap_usd=GENEROUS_CAP, spent_before_usd=0.0)

    (attempt,) = await compare(tmp_path, fake, [VIDEO_MODEL], ledger=ledger)

    assert len(fake.requests) == 1
    assert fake.requests[0].headers["Authorization"] == f"Bearer {FAKE_KEY}"
    assert attempt.outcome is AttemptOutcome.ERROR
    assert attempt.error is not None
    assert "HTTP 503" in attempt.error
    assert attempt.cost_usd is None
    assert ledger.unconfirmed_usd > 0


@pytest.mark.parametrize(
    "content",
    ["this is not JSON", ""],
    ids=["not-json", "empty"],
)
async def test_a_reply_that_is_not_json_is_invalid_output(tmp_path: Path, content: str) -> None:
    fake = FakeOpenRouter(lambda request, body: fixture_reply(content))

    (attempt,) = await compare(tmp_path, fake, [VIDEO_MODEL])

    assert attempt.outcome is AttemptOutcome.INVALID_OUTPUT
    assert attempt.score is None


async def test_a_reply_that_breaks_the_schema_is_invalid_and_its_charge_kept(
    tmp_path: Path,
) -> None:
    fake = FakeOpenRouter(lambda request, body: fixture_reply({"summary": "s", "category": "c"}))
    ledger = SpendLedger(cap_usd=GENEROUS_CAP, spent_before_usd=0.0)

    (attempt,) = await compare(tmp_path, fake, [VIDEO_MODEL], ledger=ledger)

    assert attempt.outcome is AttemptOutcome.INVALID_OUTPUT
    assert attempt.cost_usd == REPLY_COST
    assert ledger.unconfirmed_usd == 0.0


async def test_a_request_that_could_pass_the_cap_is_never_sent(tmp_path: Path) -> None:
    fake = FakeOpenRouter()
    ledger = SpendLedger(cap_usd=1e-9, spent_before_usd=0.0)

    with pytest.raises(ExceptionGroup) as raised:
        await compare(tmp_path, fake, [VIDEO_MODEL], ledger=ledger)

    assert raised.group_contains(SpendCapExceededError)
    assert fake.requests == []


async def test_estimates_follow_the_media_the_model_sees(tmp_path: Path) -> None:
    (case,), (media,) = await prepared_cases(tmp_path)
    max_tokens = PIPELINE.extraction_max_output_tokens
    video = CandidateModel("a/video", MediaInput.VIDEO, True, 1.0, 0.0)
    sheet = CandidateModel("a/sheet", MediaInput.CONTACT_SHEET, False, 1.0, 0.0)
    output_only = CandidateModel("a/output", MediaInput.VIDEO, True, 0.0, 1.0)

    media_difference = estimate_request_usd(video, case, media, max_tokens) - (
        estimate_request_usd(sheet, case, media, max_tokens)
    )

    assert media_difference == pytest.approx(
        2
        * (VIDEO_SECONDS * VIDEO_TOKENS_PER_SECOND - FRAMES_PER_VIDEO * IMAGE_TOKENS)
        / TOKENS_PER_MILLION
    )
    assert estimate_request_usd(output_only, case, media, max_tokens) == pytest.approx(
        2 * max_tokens / TOKENS_PER_MILLION
    )


INVALID_CHARGE = 0.04


async def test_a_charged_reply_that_breaks_the_schema_counts_its_charge(tmp_path: Path) -> None:
    fake = FakeOpenRouter(
        lambda request, body: fixture_reply({"summary": "s", "category": "c"}, cost=INVALID_CHARGE)
    )
    ledger = SpendLedger(cap_usd=GENEROUS_CAP, spent_before_usd=0.0)

    (attempt,) = await compare(tmp_path, fake, [VIDEO_MODEL], ledger=ledger)

    assert attempt.outcome is AttemptOutcome.INVALID_OUTPUT
    assert attempt.charge is ChargeSource.REPORTED
    assert attempt.cost_usd == INVALID_CHARGE
    assert ledger.returned_usd == INVALID_CHARGE
    assert ledger.unconfirmed_usd == 0.0


async def test_a_charged_reply_that_is_not_json_stays_counted_at_its_estimate(
    tmp_path: Path,
) -> None:
    # The provider interface raises on a reply that is not JSON and drops its usage,
    # so the charge is unavailable here; it must still be counted, never dropped.
    fake = FakeOpenRouter(lambda request, body: fixture_reply("not JSON", cost=INVALID_CHARGE))
    ledger = SpendLedger(cap_usd=GENEROUS_CAP, spent_before_usd=0.0)
    (case,), (media,) = await prepared_cases(tmp_path / "estimate")
    estimate = estimate_request_usd(VIDEO_MODEL, case, media, PIPELINE.extraction_max_output_tokens)

    (attempt,) = await compare(tmp_path, fake, [VIDEO_MODEL], ledger=ledger)

    assert attempt.outcome is AttemptOutcome.INVALID_OUTPUT
    assert attempt.charge is ChargeSource.UNAVAILABLE
    assert attempt.cost_usd is None
    assert ledger.unconfirmed_usd == pytest.approx(estimate)


async def test_a_reply_without_a_charge_is_marked_as_not_reported(tmp_path: Path) -> None:
    fake = FakeOpenRouter(lambda request, body: fixture_reply(cost=None))

    (attempt,) = await compare(tmp_path, fake, [VIDEO_MODEL])

    assert attempt.outcome is AttemptOutcome.ANSWERED
    assert attempt.charge is ChargeSource.NOT_REPORTED
    assert attempt.cost_usd is None


@pytest.mark.parametrize(
    ("content", "charge", "summary_cost", "at_estimate"),
    [
        ({"summary": "s", "category": "c"}, ChargeSource.REPORTED, INVALID_CHARGE, 0),
        ("not JSON", ChargeSource.UNAVAILABLE, None, 3),
    ],
    ids=["schema-invalid-json", "not-json"],
)
async def test_an_all_invalid_run_reaches_the_ledger_and_the_cost_summary(
    tmp_path: Path,
    content: object,
    charge: ChargeSource,
    summary_cost: float | None,
    at_estimate: int,
) -> None:
    fake = FakeOpenRouter(lambda request, body: fixture_reply(content, cost=INVALID_CHARGE))
    ledger = SpendLedger(cap_usd=GENEROUS_CAP, spent_before_usd=0.0)
    (case,), (media,) = await prepared_cases(tmp_path / "labels")
    estimate = estimate_request_usd(VIDEO_MODEL, case, media, PIPELINE.extraction_max_output_tokens)

    attempts = await compare(tmp_path, fake, [VIDEO_MODEL], runs=3, ledger=ledger)
    summary = summarize(VIDEO_MODEL.model_id, [case], attempts)

    assert {attempt.outcome for attempt in attempts} == {AttemptOutcome.INVALID_OUTPUT}
    assert {attempt.charge for attempt in attempts} == {charge}
    assert summary.invalid_output.count == 3
    assert summary.counted_at_estimate == at_estimate
    if summary_cost is None:
        assert summary.mean_cost_usd is None
        assert ledger.returned_usd == 0.0
        assert ledger.unconfirmed_usd == pytest.approx(3 * estimate)
    else:
        assert summary.mean_cost_usd == pytest.approx(summary_cost)
        assert ledger.returned_usd == pytest.approx(3 * INVALID_CHARGE)
        assert ledger.unconfirmed_usd == 0.0
