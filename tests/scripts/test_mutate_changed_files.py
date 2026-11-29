"""The changed-files mutation step, with a stand-in for mutmut that acts like mutmut 3.9.

The stand-in writes mutmut's inventory (`mutants/<file>.meta`) and exit codes the way
the real tool does in each case; the real runs are in decision record 0019's evidence.
"""

import json
import os
import sys
from pathlib import Path

import pytest

from scripts.ci.mutate_changed_files import MutmutRun, Verdict, decide, main, unprocessed_files

STUDY = "app/types/study.py"
REGISTRY = "app/types/registry.py"
STUDY_PATTERNS = ["app.types.study.x_*", "app.types.study.xǁ*"]
REGISTRY_PATTERNS = ["app.types.registry.x_*", "app.types.registry.xǁ*"]
REGISTRY_RESULTS = [
    "    app.types.registry.xǁContentTypeRegistryǁget__mutmut_1: killed",
    "    app.types.registry.xǁContentTypeRegistryǁget__mutmut_2: survived",
]
NOTHING_MATCHES = "AssertionError: Filtered for specific mutants, but nothing matches"
FAKE_MUTMUT = """
import json, os, sys, time
from pathlib import Path

case = json.loads(os.environ["FAKE_MUTMUT_CASE"])
command = sys.argv[1]
with open("mutmut-calls.txt", "a", encoding="utf-8") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\\n")
if command == "run":
    for path in case["inventory"]:
        meta = Path("mutants") / (path + ".meta")
        meta.parent.mkdir(parents=True, exist_ok=True)
        meta.write_text("{}", encoding="utf-8")
    try:
        time.sleep(case.get("seconds", 0))
    except KeyboardInterrupt:
        sys.exit(0)
    sys.stderr.write(case.get("stderr", ""))
    sys.exit(case["run_exit"])
if command == "results":
    print("\\n".join(case["results"]))
    sys.exit(case.get("results_exit", 0))
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A checkout with the changed files listed, and the stand-in first on PATH."""
    bin_directory = tmp_path / "bin"
    bin_directory.mkdir()
    fake = bin_directory / "mutmut"
    fake.write_text(f"#!{sys.executable}\n{FAKE_MUTMUT}", encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_directory}{os.pathsep}{os.environ['PATH']}")
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    monkeypatch.chdir(checkout)
    return checkout


def step(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    changed: list[str],
    patterns: list[str],
    time_limit_minutes: str = "5",
    **case: object,
) -> int:
    (project / "changed.txt").write_text("\n".join(changed) + "\n", encoding="utf-8")
    (project / "patterns.txt").write_text("\n".join(patterns) + "\n", encoding="utf-8")
    monkeypatch.setenv("FAKE_MUTMUT_CASE", json.dumps(case))
    return main(
        [
            "--patterns",
            "patterns.txt",
            "--changed",
            "changed.txt",
            "--time-limit-minutes",
            time_limit_minutes,
            "--grace-seconds",
            "5",
        ]
    )


def calls(project: Path) -> list[list[str]]:
    lines = (project / "mutmut-calls.txt").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_a_changed_file_with_no_mutants_is_reported_as_nothing_to_test(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # mutmut 3.9 processes study.py, finds nothing to change and stops: "nothing matches".
    exit_code = step(
        project,
        monkeypatch,
        [STUDY],
        STUDY_PATTERNS,
        inventory=[STUDY, REGISTRY],
        run_exit=1,
        stderr=NOTHING_MATCHES,
        results=REGISTRY_RESULTS,
    )

    assert exit_code == 0
    assert "::notice title=Mutation testing::The changed files have no mutants" in (
        capsys.readouterr().out
    )


def test_a_mixed_selection_runs_every_pattern_and_survivors_do_not_fail(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = step(
        project,
        monkeypatch,
        [STUDY, REGISTRY],
        STUDY_PATTERNS + REGISTRY_PATTERNS,
        inventory=[STUDY, REGISTRY],
        run_exit=0,
        results=REGISTRY_RESULTS,
    )

    assert exit_code == 0
    assert calls(project)[0] == ["run", *STUDY_PATTERNS, *REGISTRY_PATTERNS]
    assert "::notice title=Mutation testing::mutmut finished." in capsys.readouterr().out


def test_a_failure_with_mutants_to_test_fails_the_step(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # For example the unchanged code fails a test, so mutmut can't collect its stats.
    exit_code = step(
        project,
        monkeypatch,
        [REGISTRY],
        REGISTRY_PATTERNS,
        inventory=[REGISTRY],
        run_exit=1,
        stderr="failed to collect stats. runner returned 1",
        results=REGISTRY_RESULTS,
    )

    assert exit_code == 1
    assert "::error title=Mutation testing::mutmut failed with exit code 1 before it selected" in (
        capsys.readouterr().out
    )


def test_a_test_failing_before_selection_fails_the_step_even_without_mutants(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Seen with real mutmut: a flaky test failed its first full run, before selection.
    exit_code = step(
        project,
        monkeypatch,
        [STUDY],
        STUDY_PATTERNS,
        inventory=[STUDY, REGISTRY],
        run_exit=1,
        stderr="failed to collect stats. runner returned 1",
        results=REGISTRY_RESULTS,
    )

    assert exit_code == 1
    assert "before it selected the mutants to test" in capsys.readouterr().out


def test_a_failure_before_the_changed_files_were_processed_fails_the_step(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Generation stopped (say, at a syntax mutmut can't parse) before it reached study.py.
    exit_code = step(
        project,
        monkeypatch,
        [STUDY],
        STUDY_PATTERNS,
        inventory=[],
        run_exit=1,
        stderr=NOTHING_MATCHES,
        results=[],
    )

    assert exit_code == 1
    assert f"before it processed {STUDY}" in capsys.readouterr().out


def test_a_failure_whose_mutants_cannot_be_listed_fails_the_step(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exit_code = step(
        project,
        monkeypatch,
        [STUDY],
        STUDY_PATTERNS,
        inventory=[STUDY],
        run_exit=3,
        results=[],
        results_exit=1,
    )

    assert exit_code == 3


def test_a_run_stopped_at_the_time_limit_succeeds_with_a_partial_report(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = step(
        project,
        monkeypatch,
        [REGISTRY],
        REGISTRY_PATTERNS,
        time_limit_minutes="0.02",
        inventory=[REGISTRY],
        run_exit=0,
        seconds=60,
        results=REGISTRY_RESULTS,
    )

    assert exit_code == 0
    assert "::warning title=Mutation testing::mutmut stopped at the time limit" in (
        capsys.readouterr().out
    )


def test_only_changed_files_that_are_mutated_need_an_inventory(tmp_path: Path) -> None:
    (tmp_path / "app" / "types").mkdir(parents=True)
    (tmp_path / "app" / "types" / "registry.py.meta").write_text("{}", encoding="utf-8")

    missing = unprocessed_files(
        [REGISTRY, STUDY, "README.md", "app/db/migrations/env.py"], tmp_path
    )

    assert missing == [STUDY]


@pytest.mark.parametrize(
    ("status", "empty", "selected", "unprocessed", "verdict", "exit_code"),
    [
        (0, False, 0, [], Verdict.COMPLETED, 0),
        (None, False, 5, [], Verdict.TIME_LIMIT, 0),
        (1, True, 0, [], Verdict.NO_MUTANTS, 0),
        (1, False, 0, [], Verdict.FAILED, 1),
        (1, True, 4, [], Verdict.FAILED, 1),
        (1, True, 0, [STUDY], Verdict.FAILED, 1),
        (1, True, None, [], Verdict.FAILED, 1),
        (2, True, 0, [], Verdict.FAILED, 2),
        (-9, True, 0, [], Verdict.FAILED, -9),
    ],
)
def test_the_verdict_needs_the_message_the_exit_code_and_the_inventory(
    status: int | None,
    empty: bool,
    selected: int | None,
    unprocessed: list[str],
    verdict: Verdict,
    exit_code: int,
) -> None:
    outcome = decide(MutmutRun(status, empty), selected, unprocessed)

    assert (outcome.verdict, outcome.exit_code) == (verdict, exit_code)
