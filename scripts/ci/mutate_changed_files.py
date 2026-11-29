"""Runs mutmut on a pull request's changed files and decides whether the step failed.

Used by the `mutation (changed files)` job (decision record 0019), as one command:

    python -m scripts.ci.mutate_changed_files --patterns mutant-patterns.txt
        --changed changed-files.txt --time-limit-minutes 25

Survivors never fail the step. It succeeds when mutmut finishes, when it stops at
the time limit (the report is then partial), and when the changed files have no
mutants at all: a file of declarations only, such as a content type's schema,
gives mutmut nothing to change. mutmut then stops with "nothing matches" after
generating the mutants. That case is told apart from real failures by mutmut's own
inventory: every changed file must have been processed (its `.meta` file exists in
`mutants/`) and none of the patterns may select a generated mutant. Any other
failure of mutmut fails the step with mutmut's exit code.
"""

import argparse
import signal
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from scripts.ci.mutation_report import module_of_path, parse_results, select

MUTMUT = "mutmut"
MUTANTS_DIRECTORY = Path("mutants")
INVENTORY_SUFFIX = ".meta"
SECONDS_PER_MINUTE = 60
# After the time limit mutmut gets SIGINT, then this long to stop its workers and save.
STOP_GRACE_SECONDS = 120
RESULTS_TIMEOUT_SECONDS = 300
# mutmut stops on an empty selection with an uncaught AssertionError, so Python exits 1.
ASSERTION_EXIT = 1


class Verdict(Enum):
    """How the mutation step ended."""

    COMPLETED = "completed"
    TIME_LIMIT = "time_limit"
    NO_MUTANTS = "no_mutants"
    FAILED = "failed"


@dataclass(frozen=True)
class Outcome:
    """The step's verdict, its exit code and the message for the job log."""

    verdict: Verdict
    exit_code: int
    message: str


def run_mutmut(
    patterns: Sequence[str], time_limit_seconds: float, grace_seconds: float
) -> int | None:
    """Run `mutmut run` on the patterns.

    Args:
        patterns: mutmut name patterns, all passed to one run.
        time_limit_seconds: When mutmut gets SIGINT, which makes it stop and save.
        grace_seconds: How long it then has before it is killed.

    Returns:
        mutmut's exit code, or None when it was stopped at the time limit.
    """
    process = subprocess.Popen([MUTMUT, "run", *patterns])
    try:
        return process.wait(timeout=time_limit_seconds)
    except subprocess.TimeoutExpired:
        process.send_signal(signal.SIGINT)
        try:
            process.wait(timeout=grace_seconds)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        return None


def generated_mutant_count(patterns: Sequence[str]) -> int | None:
    """Count the generated mutants that the patterns select.

    Args:
        patterns: mutmut name patterns.

    Returns:
        The count from `mutmut results --all true`, or None if mutmut can't list them.
    """
    results = subprocess.run(
        [MUTMUT, "results", "--all", "true"],
        capture_output=True,
        text=True,
        check=False,
        timeout=RESULTS_TIMEOUT_SECONDS,
    )
    if results.returncode != 0:
        return None
    return len(select(parse_results(results.stdout.splitlines()), patterns))


def unprocessed_files(changed_paths: Sequence[str], mutants_directory: Path) -> list[str]:
    """Return the changed files that mutmut has not processed, so they have no inventory.

    Args:
        changed_paths: Repository-relative paths of the changed files.
        mutants_directory: mutmut's working directory.

    Returns:
        Every changed file that mutation testing covers and that has no `.meta` file.
    """
    covered = sorted({path.strip() for path in changed_paths if module_of_path(path)})
    return [
        path for path in covered if not (mutants_directory / f"{path}{INVENTORY_SUFFIX}").is_file()
    ]


def decide(status: int | None, selected_mutants: int | None, unprocessed: Sequence[str]) -> Outcome:
    """Decide the step's outcome from mutmut's exit code and its inventory.

    Args:
        status: mutmut's exit code, or None when it stopped at the time limit.
        selected_mutants: Generated mutants that the patterns select, or None when
            mutmut could not list them.
        unprocessed: Changed files without an inventory.

    Returns:
        The outcome. Only `FAILED` has a non-zero exit code.
    """
    if status == 0:
        return Outcome(Verdict.COMPLETED, 0, "mutmut finished.")
    if status is None:
        return Outcome(
            Verdict.TIME_LIMIT, 0, "mutmut stopped at the time limit; the report is partial."
        )
    if status == ASSERTION_EXIT and selected_mutants == 0 and not unprocessed:
        return Outcome(
            Verdict.NO_MUTANTS,
            0,
            "The changed files have no mutants: they hold no code mutmut can change "
            "(declarations only). Nothing to test.",
        )
    if selected_mutants is None:
        reason = "and could not list its mutants"
    elif unprocessed:
        reason = f"before it processed {', '.join(unprocessed)}"
    else:
        reason = f"with {selected_mutants} mutants of the changed files to test"
    return Outcome(Verdict.FAILED, status, f"mutmut failed with exit code {status} {reason}.")


def _read_lines(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _annotation(outcome: Outcome) -> str:
    level = {
        Verdict.COMPLETED: "notice",
        Verdict.NO_MUTANTS: "notice",
        Verdict.TIME_LIMIT: "warning",
        Verdict.FAILED: "error",
    }[outcome.verdict]
    return f"::{level} title=Mutation testing::{outcome.message}\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Run mutmut on the changed files and print the outcome.

    Args:
        argv: The command-line arguments, without the program name.

    Returns:
        0 unless mutmut itself failed.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--patterns", type=Path, required=True, help="mutmut name patterns")
    parser.add_argument("--changed", type=Path, required=True, help="the changed files")
    parser.add_argument("--time-limit-minutes", type=float, required=True)
    parser.add_argument("--grace-seconds", type=float, default=STOP_GRACE_SECONDS)
    arguments = parser.parse_args(argv)
    patterns = _read_lines(arguments.patterns)
    status = run_mutmut(
        patterns, arguments.time_limit_minutes * SECONDS_PER_MINUTE, arguments.grace_seconds
    )
    outcome = decide(
        status,
        generated_mutant_count(patterns) if status not in (0, None) else 0,
        unprocessed_files(_read_lines(arguments.changed), MUTANTS_DIRECTORY),
    )
    sys.stdout.write(_annotation(outcome))
    return outcome.exit_code


if __name__ == "__main__":
    sys.exit(main())
