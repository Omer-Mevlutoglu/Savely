"""States exactly what a CI job tests, for its log and job summary.

Every job runs this after its checkout (`.github/actions/setup-project`):

    python -m scripts.ci.describe_revision --event "$GITHUB_EVENT_NAME"

For a pull request, GitHub tests a merge commit: its first parent is main, its
second the pull request's head. A manual run for an existing pull request makes the
same merge (scripts/ci/pull_request_head.py). The table names the tested commit and
both parents, says whether the pull request changes CI's own files (so whether the
workflows, helpers, skip guard and coverage minimum are main's), and reads the
coverage minimum and the skip guard registration from the tested tree. A run whose
tested commit is main itself has one parent and says so. Decision record 0019.
"""

import argparse
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

# CI's own files: the workflows and their helpers, the skip guard and its registration,
# and pyproject.toml (coverage minimum, mutmut and pytest settings).
CI_CONFIGURATION_PATHS = (
    ".github",
    "scripts/ci",
    "tests/skip_guard.py",
    "tests/conftest.py",
    "pyproject.toml",
)
SKIP_GUARD_REGISTRATION = '"tests.skip_guard"'
CONFTEST = Path("tests/conftest.py")
PYPROJECT = Path("pyproject.toml")


@dataclass(frozen=True)
class Revision:
    """The tested commit, its parents and the CI configuration in its tree."""

    event: str
    commit: str
    parents: tuple[str, ...]
    changed_ci_files: tuple[str, ...] | None
    coverage_minimum: str
    skip_guard_registered: bool


def _git(*arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *arguments], capture_output=True, text=True, check=check, timeout=60
    )


def _is_present(commit: str) -> bool:
    return _git("cat-file", "-e", f"{commit}^{{commit}}", check=False).returncode == 0


def changed_ci_files(base: str, commit: str) -> tuple[str, ...] | None:
    """Return the CI files that differ between base and commit, or None if base isn't fetched."""
    if not _is_present(base):
        return None
    diff = _git("diff", "--name-only", base, commit, "--", *CI_CONFIGURATION_PATHS)
    return tuple(line for line in diff.stdout.splitlines() if line)


def coverage_minimum(pyproject: Path) -> str:
    """Return `fail_under` from `[tool.coverage.report]`, or `not set`."""
    if not pyproject.is_file():
        return "not set"
    settings = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    value = settings.get("tool", {}).get("coverage", {}).get("report", {}).get("fail_under")
    return "not set" if value is None else f"{value}%"


def skip_guard_registered(conftest: Path) -> bool:
    """Return whether the suite's conftest loads the skip guard."""
    return conftest.is_file() and SKIP_GUARD_REGISTRATION in conftest.read_text(encoding="utf-8")


def read_revision(event: str) -> Revision:
    """Read the checked-out commit, its parents and its CI configuration.

    Args:
        event: The event that started the run (`GITHUB_EVENT_NAME`).

    Returns:
        The revision under test.
    """
    commit = _git("rev-parse", "HEAD").stdout.strip()
    # The commit object names its parents even in a shallow checkout, where `git log`
    # would show none.
    header = _git("cat-file", "commit", commit).stdout.split("\n\n", 1)[0]
    parents = tuple(line.split()[1] for line in header.splitlines() if line.startswith("parent "))
    return Revision(
        event=event,
        commit=commit,
        parents=parents,
        changed_ci_files=changed_ci_files(parents[0], commit) if len(parents) == 2 else (),
        coverage_minimum=coverage_minimum(PYPROJECT),
        skip_guard_registered=skip_guard_registered(CONFTEST),
    )


def _configuration_source(revision: Revision) -> str:
    if len(revision.parents) != 2:
        return "the tested commit itself"
    base = f"main (`{revision.parents[0]}`)"
    if revision.changed_ci_files is None:
        return f"{base}; not checked, because main's commit was not fetched"
    if not revision.changed_ci_files:
        return f"{base}; the merged head changes none of it"
    changed = ", ".join(f"`{path}`" for path in revision.changed_ci_files)
    return f"{base}, with the merged head's changes to {changed}"


def describe(revision: Revision) -> str:
    """Return the Markdown table that states what the job tests."""
    rows = [
        ("Event", f"`{revision.event}`"),
        ("Tested commit", f"`{revision.commit}`"),
    ]
    if len(revision.parents) == 2:
        rows += [
            ("First parent: base (main)", f"`{revision.parents[0]}`"),
            (
                "Second parent: the merged head (the pull request's head)",
                f"`{revision.parents[1]}`",
            ),
        ]
    else:
        rows.append(("Parents", ", ".join(f"`{parent}`" for parent in revision.parents)))
    rows += [
        ("CI configuration from", _configuration_source(revision)),
        ("Coverage minimum in the tested tree", revision.coverage_minimum),
        (
            "Skip guard loaded by tests/conftest.py",
            "yes" if revision.skip_guard_registered else "**no**",
        ),
    ]
    lines = ["### Revision under test", "", "| | |", "|---|---|"]
    lines += [f"| {name} | {value} |" for name, value in rows]
    return "\n".join([*lines, ""])


def main(argv: Sequence[str] | None = None) -> int:
    """Print the revision under test.

    Args:
        argv: The command-line arguments, without the program name.

    Returns:
        0.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--event", required=True, help="the event that started the run")
    arguments = parser.parse_args(argv)
    sys.stdout.write(describe(read_revision(arguments.event)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
