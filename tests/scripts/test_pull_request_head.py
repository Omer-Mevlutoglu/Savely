"""The manual CI run for an existing pull request, on throwaway Git repositories.

The CI job's checkout is cloned over `file://` with the depth that `ci.yml`
really sets for a manual run, so a shallow checkout fails these tests the way it
would fail on GitHub: the merge can't find the common ancestor.
"""

import re
import subprocess
from pathlib import Path

import pytest

from scripts.ci.describe_revision import main as describe_main
from scripts.ci.pull_request_head import (
    MAIN_REF,
    PullRequestHeadError,
    main,
    prepare,
    validate_request,
)

PULL_REQUEST = "29"
UNKNOWN_PULL_REQUEST = "404"
CI_WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"
MANUAL_RUN_EVENT = "workflow_dispatch"
CI_JOBS = 4
# Main moves on past the pull request's branch point by more than a shallow depth reaches.
MAIN_COMMITS_AFTER_THE_ANCESTOR = 3
# The depth the submitted conditional gave every manual run (fix round 2).
SUBMITTED_SETTING = "${{ github.event_name == 'workflow_dispatch' && 0 || 2 }}"
# actions/checkout fetches one commit unless told otherwise; 0 means all history.
CHECKOUT_DEFAULT_DEPTH = 1
FULL_HISTORY = 0
CHECKOUT_STEP = re.compile(r"- uses: actions/checkout@.*?(?=\n\s+- |\Z)", re.DOTALL)
FETCH_DEPTH = re.compile(r"fetch-depth:\s*(?P<value>.+)")
# The one expression form the workflow may use: `event == 'x' && a || b`.
EVENT_CONDITIONAL = re.compile(
    r"^\$\{\{\s*github\.event_name == '(?P<event>\w+)'\s*&&\s*(?P<then>\S+)"
    r"\s*\|\|\s*(?P<otherwise>\S+)\s*\}\}$"
)


def git(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@localhost", *arguments],
        cwd=repository,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def commit(repository: Path, file: str, content: str) -> str:
    (repository / file).write_text(content, encoding="utf-8")
    git(repository, "add", file)
    git(repository, "commit", "--quiet", "-m", f"change {file}")
    return git(repository, "rev-parse", "HEAD")


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's Git configuration (signing, hooks) out of the test repositories."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    """A remote whose main moved on three commits past an older, approved pull request head."""
    repository = tmp_path / "origin"
    repository.mkdir()
    git(repository, "init", "--quiet", "--initial-branch=main")
    commit(repository, "app.py", "the shared ancestor\n")
    git(repository, "switch", "--quiet", "-c", "feature")
    head = commit(repository, "feature.py", "feature\n")
    git(repository, "update-ref", f"refs/pull/{PULL_REQUEST}/head", head)
    git(repository, "switch", "--quiet", "main")
    for number in range(1, MAIN_COMMITS_AFTER_THE_ANCESTOR + 1):
        commit(repository, "app.py", f"main moved on: commit {number} after the ancestor\n")
    commit(repository, "ci.py", "main's checks\n")
    return repository


def _expression_value(token: str) -> int | str:
    return token.strip("'") if token.startswith("'") else int(token)


def _truthy(value: int | str) -> bool:
    # GitHub expressions treat 0 and '' as false, but the string '0' as true.
    return value not in (0, "")


def checkout_depth(setting: str | None, event: str) -> int:
    """The fetch depth actions/checkout uses for this `fetch-depth` setting and event."""
    if setting is None:
        return CHECKOUT_DEFAULT_DEPTH
    conditional = EVENT_CONDITIONAL.match(setting)
    if not conditional:
        return int(_expression_value(setting))
    then = _expression_value(conditional["then"])
    otherwise = _expression_value(conditional["otherwise"])
    chosen = then if event == conditional["event"] and _truthy(then) else otherwise
    return int(chosen)


def workflow_checkout_depths(workflow: str, event: str) -> list[int]:
    """The fetch depth of every actions/checkout step of a workflow, for an event."""
    depths = []
    for step in CHECKOUT_STEP.findall(workflow):
        setting = FETCH_DEPTH.search(step)
        depths.append(checkout_depth(setting["value"].strip() if setting else None, event))
    return depths


def manual_run_depth() -> int:
    depths = set(
        workflow_checkout_depths(CI_WORKFLOW.read_text(encoding="utf-8"), MANUAL_RUN_EVENT)
    )
    assert len(depths) == 1, f"the CI jobs check out different depths: {depths}"
    return depths.pop()


def clone_like_ci(origin: Path, clone: Path, depth: int) -> None:
    """Clone main over file://, as actions/checkout fetches it at this depth."""
    shallow = [] if depth == FULL_HISTORY else ["--depth", str(depth)]
    git(
        clone.parent,
        "clone",
        "--quiet",
        *shallow,
        "--branch",
        "main",
        f"file://{origin}",
        str(clone),
    )


@pytest.fixture
def checkout(origin: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The CI job's checkout of main, at ci.yml's depth for a manual run."""
    clone = tmp_path / "checkout"
    clone_like_ci(origin, clone, manual_run_depth())
    monkeypatch.chdir(clone)
    return clone


def head_of(origin: Path) -> str:
    return git(origin, "rev-parse", f"refs/pull/{PULL_REQUEST}/head")


def run(head: str, pull_request: str = PULL_REQUEST, ref: str = MAIN_REF) -> int:
    return main(["--pr", pull_request, "--head", head, "--ref", ref])


def test_the_approved_head_is_merged_into_main_and_reported(
    origin: Path, checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    head = head_of(origin)
    main_commit = git(checkout, "rev-parse", "HEAD")

    assert run(head) == 0

    merge = git(checkout, "rev-parse", "HEAD")
    assert git(checkout, "log", "-1", "--format=%P").split() == [main_commit, head]
    assert (checkout / "feature.py").exists()
    assert (checkout / "ci.py").exists()
    summary = capsys.readouterr().out
    assert f"approved head `{head}` verified at `refs/pull/{PULL_REQUEST}/head`" in summary
    assert f"merged into main `{main_commit}` as `{merge}`" in summary
    assert describe_main(["--event", MANUAL_RUN_EVENT]) == 0
    table = capsys.readouterr().out
    assert f"| First parent: base (main) | `{main_commit}` |" in table
    assert f"| Second parent: the merged head (the pull request's head) | `{head}` |" in table
    assert (
        f"| CI configuration from | main (`{main_commit}`); the merged head changes none" in table
    )


def test_every_job_of_a_run_tests_the_same_merge_commit(origin: Path, tmp_path: Path) -> None:
    merges = []
    for job in ("format", "pytest"):
        clone = tmp_path / job
        clone_like_ci(origin, clone, manual_run_depth())
        with pytest.MonkeyPatch.context() as patch:
            patch.chdir(clone)
            assert run(head_of(origin)) == 0
        merges.append(git(clone, "rev-parse", "HEAD"))

    assert merges[0] == merges[1]


def test_a_head_that_moved_since_approval_is_refused(
    origin: Path, checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    approved = head_of(origin)
    git(origin, "switch", "--quiet", "feature")
    moved = commit(origin, "feature.py", "changed after approval\n")
    git(origin, "update-ref", f"refs/pull/{PULL_REQUEST}/head", moved)
    main_commit = git(checkout, "rev-parse", "HEAD")

    assert run(approved) == 1

    assert f"is at {moved}, not at the approved {approved}" in capsys.readouterr().err
    assert git(checkout, "rev-parse", "HEAD") == main_commit


def test_a_head_already_in_main_is_refused_so_main_is_never_reported_as_the_pull_request(
    origin: Path, checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    head = head_of(origin)
    git(origin, "merge", "--quiet", "--no-edit", "feature")
    git(checkout, "pull", "--quiet", "--no-rebase")

    assert run(head) == 1

    assert "is already part of main" in capsys.readouterr().err


def test_a_head_that_conflicts_with_main_is_refused_and_the_checkout_left_clean(
    origin: Path, checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(origin, "switch", "--quiet", "feature")
    conflicting = commit(origin, "ci.py", "the pull request's version\n")
    git(origin, "update-ref", f"refs/pull/{PULL_REQUEST}/head", conflicting)
    git(checkout, "fetch", "--quiet")
    main_commit = git(checkout, "rev-parse", "HEAD")

    assert run(conflicting) == 1

    assert "does not merge cleanly into main" in capsys.readouterr().err
    assert git(checkout, "rev-parse", "HEAD") == main_commit
    assert git(checkout, "status", "--porcelain") == ""


def test_an_unknown_pull_request_is_refused(
    origin: Path, checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(head_of(origin), pull_request=UNKNOWN_PULL_REQUEST) == 1

    assert f"pull request #{UNKNOWN_PULL_REQUEST} was not found" in capsys.readouterr().err


def test_a_run_started_on_another_branch_is_refused_before_fetching(
    origin: Path, checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(head_of(origin), ref="refs/heads/feature") == 1

    assert "run the workflow on main" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("pull_request", "head", "problem"),
    [
        ("0", "a" * 40, "pr_number"),
        ("29a", "a" * 40, "pr_number"),
        ("-3", "a" * 40, "pr_number"),
        ("29", "a" * 39, "head_sha"),
        ("29", "A" * 40, "head_sha"),
        ("29", "main", "head_sha"),
    ],
)
def test_malformed_inputs_are_named(pull_request: str, head: str, problem: str) -> None:
    problems = validate_request(pull_request, head, MAIN_REF)

    assert len(problems) == 1
    assert problems[0].startswith(problem)


def test_well_formed_inputs_on_main_have_no_problems() -> None:
    assert validate_request("31", "b52c7d743f3937dfc33c85ec35abf3805fb9adc2", MAIN_REF) == []


def test_every_ci_job_checks_out_all_history_for_a_manual_run() -> None:
    workflow = CI_WORKFLOW.read_text(encoding="utf-8")

    assert workflow_checkout_depths(workflow, MANUAL_RUN_EVENT) == [FULL_HISTORY] * CI_JOBS


@pytest.mark.parametrize(
    ("setting", "event", "depth"),
    [
        # Numeric 0 is false in GitHub expressions, so this always gave depth 1.
        ("${{ github.event_name == 'workflow_dispatch' && 0 || 1 }}", MANUAL_RUN_EVENT, 1),
        (SUBMITTED_SETTING, MANUAL_RUN_EVENT, 2),
        ("${{ github.event_name == 'workflow_dispatch' && '0' || 1 }}", MANUAL_RUN_EVENT, 0),
        ("${{ github.event_name == 'workflow_dispatch' && '0' || 1 }}", "pull_request", 1),
        ("0", MANUAL_RUN_EVENT, 0),
        (None, MANUAL_RUN_EVENT, CHECKOUT_DEFAULT_DEPTH),
    ],
)
def test_checkout_depths_follow_github_expression_rules(
    setting: str | None, event: str, depth: int
) -> None:
    assert checkout_depth(setting, event) == depth


@pytest.mark.parametrize(
    "setting",
    [SUBMITTED_SETTING, "${{ github.event_name == 'workflow_dispatch' && 0 || 1 }}"],
)
def test_the_submitted_shallow_checkout_cannot_merge_an_older_head_through_prepare(
    setting: str, origin: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    depth = checkout_depth(setting, MANUAL_RUN_EVENT)
    assert depth != FULL_HISTORY
    shallow = tmp_path / "shallow"
    clone_like_ci(origin, shallow, depth)
    monkeypatch.chdir(shallow)
    main_commit = git(shallow, "rev-parse", "HEAD")

    with pytest.raises(PullRequestHeadError, match="have no common commit in this checkout"):
        prepare(PULL_REQUEST, head_of(origin), MAIN_REF, "origin")

    assert git(shallow, "rev-parse", "HEAD") == main_commit


def test_with_the_history_ci_yml_checks_out_prepare_merges_an_older_head(
    origin: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workflow = CI_WORKFLOW.read_text(encoding="utf-8")
    assert workflow_checkout_depths(workflow, MANUAL_RUN_EVENT) == [FULL_HISTORY] * CI_JOBS
    clone = tmp_path / "job"
    clone_like_ci(origin, clone, manual_run_depth())
    monkeypatch.chdir(clone)
    main_commit = git(clone, "rev-parse", "HEAD")
    head = head_of(origin)

    revision = prepare(PULL_REQUEST, head, MAIN_REF, "origin")

    assert (revision.main, revision.head) == (main_commit, head)
    assert git(clone, "rev-parse", "HEAD") == revision.merge
    assert git(clone, "log", "-1", "--format=%P").split() == [main_commit, head]
