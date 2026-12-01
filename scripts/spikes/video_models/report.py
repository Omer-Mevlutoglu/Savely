"""Sums up the attempts per model and writes the markdown report.

**How the rates are counted.** A request that failed or gave an invalid answer
counts as wrong for the named thing, the category and the area: a model that
fails is not a model that is right. Each rate is over the attempts it applies
to: the named thing over cases whose label names one, the area over cases whose
label gives one, and the category over every attempt. Hallucinated names are
over the answered attempts on cases whose label says none whose check is
settled (`INVENTED` or `CLEAN`); a failure names nothing, so it does not count
there. A **pending** check (a free-text answer nobody has judged yet) is
reported next to the rate as unscored, and never counts as clean.

Latency is over every request that got a reply (answered or invalid), not over
failures such as timeouts. The **cost per save** is the mean of the charges
OpenRouter reported, over every request that reported one: answered or
invalid, since a rejected reply is still paid for. Requests without a reported
charge (no usage on the reply, or no reply at all) are counted next to it; the
spending ledger keeps their estimates. A case is **stable** when every run of
it ended the same way, with the same score.
"""

import json
import math
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from scripts.spikes.video_models.cases import NONE_LABEL, VideoCase
from scripts.spikes.video_models.runner import Attempt, AttemptOutcome, ChargeSource
from scripts.spikes.video_models.scoring import AnswerScore, NameCheck
from scripts.spikes.video_models.settings import (
    BASELINE_MODEL_ID,
    LATENCY_PERCENTILE,
    CandidateModel,
)

NOT_APPLICABLE = "n/a"


@dataclass(frozen=True)
class Rate:
    """A count out of the attempts it applies to.

    Attributes:
        count: How many attempts had the property.
        total: How many attempts it applies to.
    """

    count: int
    total: int

    def __str__(self) -> str:
        """Return the rate as `count/total (percent)`, or n/a when nothing applies."""
        if self.total == 0:
            return NOT_APPLICABLE
        return f"{self.count}/{self.total} ({self.count / self.total:.0%})"


@dataclass(frozen=True)
class ModelSummary:
    """One model's results over every case and run.

    Attributes:
        model_id: The candidate.
        attempts: How many requests were sent.
        name_correct: An accepted name, over attempts whose label names a thing.
        hallucinated_name: A name where the label says none, over settled checks.
        pending_name_checks: Answers on "none" cases nobody has judged yet.
        category_correct: An accepted category, over every attempt.
        area_correct: An accepted area, over attempts whose label gives one.
        invalid_output: Empty, non-JSON or schema-breaking replies.
        errors: Failed calls.
        median_latency_seconds: Over requests that got a reply; `None` if none did.
        slow_latency_seconds: The `LATENCY_PERCENTILE` latency, same base.
        mean_cost_usd: Mean reported charge per request, answered or invalid;
            `None` if none reported one.
        counted_at_estimate: Requests without a reported charge, which the
            ledger counts at their estimates.
        stable_cases: Cases whose every run ended the same way, over cases with
            more than one run.
        providers: The upstream providers that served its replies, sorted.
    """

    model_id: str
    attempts: int
    name_correct: Rate
    hallucinated_name: Rate
    pending_name_checks: int
    category_correct: Rate
    area_correct: Rate
    invalid_output: Rate
    errors: Rate
    median_latency_seconds: float | None
    slow_latency_seconds: float | None
    mean_cost_usd: float | None
    counted_at_estimate: int
    stable_cases: Rate
    providers: tuple[str, ...]


@dataclass(frozen=True)
class RunInfo:
    """What the report header says about the run.

    Attributes:
        prompts_version: The production wording that was sent.
        runs_per_case: How often each case went to each model.
        spend_lines: Spending facts, already worded.
        finished: Whether the run reached its end.
    """

    prompts_version: str
    runs_per_case: int
    spend_lines: tuple[str, ...]
    finished: bool


def summarize(
    model_id: str, cases: Sequence[VideoCase], attempts: Sequence[Attempt]
) -> ModelSummary:
    """Sum up one model's attempts.

    Args:
        model_id: The candidate.
        cases: Every case, for the labels.
        attempts: Every attempt of every model; only this model's are read.

    Returns:
        The model's summary.
    """
    labels = {case.id: case.expected for case in cases}
    mine = [attempt for attempt in attempts if attempt.model_id == model_id]
    answered = [attempt for attempt in mine if attempt.score is not None]
    replied = sorted(
        attempt.latency_seconds for attempt in mine if attempt.outcome is not AttemptOutcome.ERROR
    )
    costs = [
        attempt.cost_usd
        for attempt in mine
        if attempt.charge is ChargeSource.REPORTED and attempt.cost_usd is not None
    ]
    checks = [attempt.score.hallucinated_name for attempt in answered if attempt.score]
    return ModelSummary(
        model_id=model_id,
        attempts=len(mine),
        name_correct=_rate(
            [attempt for attempt in mine if labels[attempt.case_id].name != NONE_LABEL],
            lambda score: score.name_correct is True,
        ),
        hallucinated_name=Rate(
            count=checks.count(NameCheck.INVENTED),
            total=checks.count(NameCheck.INVENTED) + checks.count(NameCheck.CLEAN),
        ),
        pending_name_checks=checks.count(NameCheck.PENDING),
        category_correct=_rate(mine, lambda score: score.category_correct),
        area_correct=_rate(
            [attempt for attempt in mine if labels[attempt.case_id].area != NONE_LABEL],
            lambda score: score.area_correct is True,
        ),
        invalid_output=_outcome_rate(mine, AttemptOutcome.INVALID_OUTPUT),
        errors=_outcome_rate(mine, AttemptOutcome.ERROR),
        median_latency_seconds=statistics.median(replied) if replied else None,
        slow_latency_seconds=_nearest_rank(replied, LATENCY_PERCENTILE) if replied else None,
        mean_cost_usd=statistics.fmean(costs) if costs else None,
        counted_at_estimate=len(mine) - len(costs),
        stable_cases=_stability(mine),
        providers=tuple(
            sorted({attempt.provider for attempt in mine if attempt.provider is not None})
        ),
    )


def _rate(attempts: Sequence[Attempt], holds: Callable[[AnswerScore], bool]) -> Rate:
    count = sum(attempt.score is not None and holds(attempt.score) for attempt in attempts)
    return Rate(count=count, total=len(attempts))


def _outcome_rate(attempts: Sequence[Attempt], outcome: AttemptOutcome) -> Rate:
    return Rate(count=sum(attempt.outcome is outcome for attempt in attempts), total=len(attempts))


def _stability(attempts: Sequence[Attempt]) -> Rate:
    by_case: dict[str, list[tuple[AttemptOutcome, AnswerScore | None]]] = {}
    for attempt in attempts:
        by_case.setdefault(attempt.case_id, []).append((attempt.outcome, attempt.score))
    repeated = [results for results in by_case.values() if len(results) > 1]
    stable = sum(len(set(results)) == 1 for results in repeated)
    return Rate(count=stable, total=len(repeated))


def _nearest_rank(sorted_values: Sequence[float], percentile: float) -> float:
    rank = max(math.ceil(percentile * len(sorted_values)), 1)
    return sorted_values[rank - 1]


def render_report(
    models: Sequence[CandidateModel],
    cases: Sequence[VideoCase],
    attempts: Sequence[Attempt],
    info: RunInfo,
) -> str:
    """Write the results as markdown, ready to paste into a ticket or a decision record.

    The per-case and failure tables name cases by their ids and quote the
    labels, so the report stays outside the repository with the cases.

    Args:
        models: The candidates, in report order.
        cases: The cases.
        attempts: Every attempt.
        info: The run's header facts.

    Returns:
        The report.
    """
    summaries = [summarize(model.model_id, cases, attempts) for model in models]
    status = "finished" if info.finished else "**stopped early; partial results**"
    sections = [
        "## Video model comparison (SAV-61)\n\n"
        f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC · {len(cases)} cases · "
        f"{info.runs_per_case} runs per case · {len(models)} models · prompt version "
        f"`{info.prompts_version}` · {status}",
        _section("Results per model", _summary_table(summaries)),
        _section("How to read it", _READING_NOTE),
        _section("Per case", _case_table(models, cases, attempts)),
        _section("Pending name checks", _pending_table(attempts)),
        _section("Failed requests", _failures_table(attempts)),
        _section("Spending", "\n".join(f"- {line}" for line in info.spend_lines)),
    ]
    return "\n\n".join(sections) + "\n"


_READING_NOTE = (
    "A failed or invalid request counts as wrong for the name, category and area. "
    "Hallucinated names are answered requests that named a thing on cases labelled 'none', "
    "over checks that are settled; 'pending' counts free-text answers nobody has judged yet "
    "(listed below), which are unscored and never count as clean. "
    "The type is not scored: it is an input here, as the decision model's answer is in "
    "production, and picks the schema. Latency "
    "is over requests that got a reply. Cost per save is the mean charge OpenRouter "
    "reported per request, answered or invalid; 'at estimate' counts requests without a "
    "reported charge, which the spending ledger keeps at their estimates. "
    "A stable case ended the same way in every run. "
    f"The baseline is `{BASELINE_MODEL_ID}`, the stopgap since 1 Dec 2026."
)


def _summary_table(summaries: Sequence[ModelSummary]) -> str:
    rows = [
        "| Model | Name correct | Hallucinated names | Category correct | Area correct "
        "| Invalid or empty | Errors | Median latency | p90 latency | Cost per save "
        "| Stable cases | Served by |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for summary in summaries:
        label = f"`{summary.model_id}`"
        if summary.model_id == BASELINE_MODEL_ID:
            label += " (baseline)"
        rows.append(
            f"| {label} | {summary.name_correct} | {_name_checks(summary)} "
            f"| {summary.category_correct} | {summary.area_correct} "
            f"| {summary.invalid_output} | {summary.errors} "
            f"| {_seconds(summary.median_latency_seconds)} "
            f"| {_seconds(summary.slow_latency_seconds)} "
            f"| {_cost(summary.mean_cost_usd, summary.counted_at_estimate)} "
            f"| {summary.stable_cases} | {_cell(', '.join(summary.providers)) or NOT_APPLICABLE} |"
        )
    return "\n".join(rows)


def _case_table(
    models: Sequence[CandidateModel], cases: Sequence[VideoCase], attempts: Sequence[Attempt]
) -> str:
    header = "| Case | Type | Expected name | " + " | ".join(
        f"`{model.model_id}`" for model in models
    )
    rows = [header + " |", "|---|---|---|" + "---|" * len(models)]
    for case in cases:
        cells = [
            _case_cell(
                case,
                [
                    attempt
                    for attempt in attempts
                    if attempt.case_id == case.id and attempt.model_id == model.model_id
                ],
            )
            for model in models
        ]
        expected_name = NONE_LABEL if case.expected.name == NONE_LABEL else case.expected.name[0]
        rows.append(
            f"| {_cell(case.id)} | {case.expected.type} | {_cell(expected_name)} | "
            + " | ".join(cells)
            + " |"
        )
    legend = (
        "Each cell counts runs: N name correct, H hallucinated name, P name check pending, "
        "C category correct, A area correct, F failed or invalid."
    )
    return "\n".join(rows) + "\n\n" + legend


def _case_cell(case: VideoCase, attempts: Sequence[Attempt]) -> str:
    if not attempts:
        return NOT_APPLICABLE
    scores = [attempt.score for attempt in attempts if attempt.score is not None]
    runs = len(attempts)
    parts = []
    if case.expected.name != NONE_LABEL:
        parts.append(f"N {sum(score.name_correct is True for score in scores)}/{runs}")
    else:
        checks = [score.hallucinated_name for score in scores]
        parts.append(f"H {checks.count(NameCheck.INVENTED)}/{runs}")
        if NameCheck.PENDING in checks:
            parts.append(f"P {checks.count(NameCheck.PENDING)}")
    parts.append(f"C {sum(score.category_correct for score in scores)}/{runs}")
    if case.expected.area != NONE_LABEL:
        parts.append(f"A {sum(score.area_correct is True for score in scores)}/{runs}")
    failed = runs - len(scores)
    if failed:
        parts.append(f"F {failed}")
    return ", ".join(parts)


def _failures_table(attempts: Sequence[Attempt]) -> str:
    failures = [attempt for attempt in attempts if attempt.outcome is not AttemptOutcome.ANSWERED]
    if not failures:
        return "None."
    rows = ["| Case | Model | Run | Outcome | Error | Charge |", "|---|---|---|---|---|---|"]
    for attempt in sorted(failures, key=lambda item: (item.model_id, item.case_id, item.run)):
        rows.append(
            f"| {_cell(attempt.case_id)} | `{attempt.model_id}` | {attempt.run} "
            f"| {attempt.outcome.value} | {_cell(attempt.error or '')} | {_charge(attempt)} |"
        )
    return "\n".join(rows)


def _pending_table(attempts: Sequence[Attempt]) -> str:
    pending = [
        attempt
        for attempt in attempts
        if attempt.score is not None and attempt.score.hallucinated_name is NameCheck.PENDING
    ]
    if not pending:
        return "None."
    rows = [
        "Judge each answer by hand and re-score with `--rescore` and `--judgments` "
        "(see the spike's README).",
        "",
        "| Case | Model | Run | Answer |",
        "|---|---|---|---|",
    ]
    for attempt in sorted(pending, key=lambda item: (item.case_id, item.model_id, item.run)):
        rows.append(
            f"| {_cell(attempt.case_id)} | `{attempt.model_id}` | {attempt.run} "
            f"| {_cell(json.dumps(attempt.answer, ensure_ascii=False))} |"
        )
    return "\n".join(rows)


def _name_checks(summary: ModelSummary) -> str:
    pending = summary.pending_name_checks
    return (
        f"{summary.hallucinated_name}, {pending} pending"
        if pending
        else str(summary.hallucinated_name)
    )


def _charge(attempt: Attempt) -> str:
    if attempt.charge is ChargeSource.REPORTED and attempt.cost_usd is not None:
        return f"${attempt.cost_usd:.5f} reported"
    if attempt.charge is ChargeSource.NOT_REPORTED:
        return "no usage on the reply; at estimate"
    return "unavailable; at estimate"


def _section(title: str, body: str) -> str:
    return f"### {title}\n\n{body}"


def _seconds(value: float | None) -> str:
    return NOT_APPLICABLE if value is None else f"{value:.1f} s"


def _cost(value: float | None, at_estimate: int) -> str:
    text = NOT_APPLICABLE if value is None else f"${value:.5f}"
    return f"{text} ({at_estimate} at estimate)" if at_estimate else text


def _cell(value: str) -> str:
    """Make a value safe inside a markdown table cell."""
    return " ".join(value.split()).replace("|", "\\|")
