"""Prepares a manual CI run for an existing pull request at its approved head.

A pull request opened before CI existed has a branch without the workflows and
without CI's test configuration. Started by hand on `main`
(`gh workflow run ci.yml --ref main -f pr_number=N -f head_sha=SHA`), each CI job
checks out `main`, then runs this script in the checkout:

    python3 -m scripts.ci.pull_request_head --pr N --head SHA --ref "$GITHUB_REF"

It checks that the run started on `main`, fetches `refs/pull/N/head` and stops
unless that is exactly the approved head. Then it merges the head into `main` with
no-fast-forward, as GitHub's own pull-request runs do, so the checks run the pull
request's code with `main`'s workflows and test configuration. The merge commit's
author, committer and dates are fixed, so every job of one run tests the same commit
SHA. It never pushes. A head that is already in `main` or that conflicts with it is
refused, so a run of `main` can never pass for a run of the pull request. It prints
the verified head and the merge for the job summary; scripts/ci/describe_revision.py
then states the revision under test, as in every job (decision record 0019).
"""

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass

MAIN_REF = "refs/heads/main"
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
PULL_NUMBER = re.compile(r"^[1-9][0-9]*$")
FETCHED_HEAD_REF = "refs/ci/pull-request-head"
MERGE_IDENTITY = ("CI", "ci@localhost")


class PullRequestHeadError(Exception):
    """The pull request can't be tested at the requested head."""


@dataclass(frozen=True)
class TestedRevision:
    """What a manual run tests: the head merged into main, and the commit that makes."""

    pull_request: int
    head: str
    main: str
    merge: str


def validate_request(pull_request: str, head: str, workflow_ref: str) -> list[str]:
    """Return what is wrong with the inputs of a manual run, or nothing.

    Args:
        pull_request: The pull request number, as typed.
        head: The approved head commit, as typed.
        workflow_ref: The ref the run started on (`GITHUB_REF`).

    Returns:
        One message per problem. Empty when the run may go ahead.
    """
    problems = []
    if not PULL_NUMBER.match(pull_request):
        problems.append(f"pr_number must be a pull request number, not {pull_request!r}")
    if not FULL_SHA.match(head):
        problems.append(f"head_sha must be a full 40-character lowercase SHA, not {head!r}")
    if workflow_ref != MAIN_REF:
        problems.append(
            f"run the workflow on main, so main's checks and test configuration are used "
            f"(it ran on {workflow_ref!r})"
        )
    return problems


def _git(*arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *arguments], capture_output=True, text=True, check=check, timeout=300
    )


def _commit_of(revision: str) -> str:
    return _git("rev-parse", "--verify", f"{revision}^{{commit}}").stdout.strip()


def fetch_head(remote: str, pull_request: int) -> str:
    """Fetch the pull request's current head and return its commit SHA."""
    refspec = f"+refs/pull/{pull_request}/head:{FETCHED_HEAD_REF}"
    fetched = _git("fetch", "--no-tags", remote, refspec, check=False)
    if fetched.returncode != 0:
        raise PullRequestHeadError(
            f"pull request #{pull_request} was not found on {remote}: {fetched.stderr.strip()}"
        )
    return _commit_of(FETCHED_HEAD_REF)


def merge_into_main(pull_request: int, head: str) -> TestedRevision:
    """Merge the head into the checked-out main, the way a pull-request run tests it.

    Args:
        pull_request: The pull request number, for the merge message.
        head: The verified head commit.

    Returns:
        The revision under test.

    Raises:
        PullRequestHeadError: The head is already part of main, has no common commit with
            it in this checkout, or conflicts with it.
    """
    main = _commit_of("HEAD")
    if _git("merge-base", "--is-ancestor", head, main, check=False).returncode == 0:
        raise PullRequestHeadError(
            f"{head} is already part of main ({main}); this run would only test main"
        )
    if _git("merge-base", main, head, check=False).returncode != 0:
        raise PullRequestHeadError(
            f"{head} and main ({main}) have no common commit in this checkout. A shallow "
            "checkout hides it: the CI job must check out all history (fetch-depth: 0)"
        )
    name, email = MERGE_IDENTITY
    # The main commit's date makes the merge commit, and so its SHA, the same in every job.
    date = _git("log", "-1", "--format=%cI", main).stdout.strip()
    message = f"Test pull request #{pull_request} at {head} on main at {main}"
    merged = subprocess.run(
        [
            "git",
            "-c",
            f"user.name={name}",
            "-c",
            f"user.email={email}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "--no-ff",
            "--no-edit",
            "-m",
            message,
            head,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
        env=_dated_environment(date),
    )
    if merged.returncode != 0:
        _git("merge", "--abort", check=False)
        raise PullRequestHeadError(
            f"{head} does not merge cleanly into main ({main}); rebase or merge main into "
            f"the pull request first:\n{merged.stdout.strip()}\n{merged.stderr.strip()}"
        )
    return TestedRevision(pull_request, head, main, _commit_of("HEAD"))


def _dated_environment(date: str) -> dict[str, str]:
    return {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}


def describe(revision: TestedRevision) -> str:
    """Return one Markdown line that records the verified head and the merge."""
    return (
        f"Pull request #{revision.pull_request}: approved head `{revision.head}` verified at "
        f"`refs/pull/{revision.pull_request}/head` and merged into main `{revision.main}` "
        f"as `{revision.merge}` (in this job only, not pushed).\n\n"
    )


def prepare(pull_request: str, head: str, workflow_ref: str, remote: str) -> TestedRevision:
    """Check the request, verify the head and merge it into main.

    Raises:
        PullRequestHeadError: The inputs are wrong, the head moved, or it can't be merged.
    """
    problems = validate_request(pull_request, head, workflow_ref)
    if problems:
        raise PullRequestHeadError("; ".join(problems))
    number = int(pull_request)
    current = fetch_head(remote, number)
    if current != head:
        raise PullRequestHeadError(
            f"pull request #{number} is at {current}, not at the approved {head}; "
            "get the new head approved first"
        )
    return merge_into_main(number, head)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the preparation and print the revision under test.

    Args:
        argv: The command-line arguments, without the program name.

    Returns:
        0 when the head is merged and ready to test, 1 otherwise.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pr", required=True, help="pull request number")
    parser.add_argument("--head", required=True, help="the approved head SHA")
    parser.add_argument("--ref", required=True, help="the ref the run started on")
    parser.add_argument("--remote", default="origin")
    arguments = parser.parse_args(argv)
    try:
        revision = prepare(arguments.pr, arguments.head, arguments.ref, arguments.remote)
    except PullRequestHeadError as error:
        first_line = str(error).splitlines()[0]
        sys.stderr.write(f"::error title=Pull request head::{first_line}\n{error}\n")
        return 1
    sys.stdout.write(describe(revision))
    return 0


if __name__ == "__main__":
    sys.exit(main())
