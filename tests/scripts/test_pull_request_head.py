"""The manual CI run for an existing pull request, on throwaway Git repositories."""

import subprocess
from pathlib import Path

import pytest

from scripts.ci.pull_request_head import MAIN_REF, main, validate_request

PULL_REQUEST = "29"
UNKNOWN_PULL_REQUEST = "404"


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
    """A remote with main, and a pull request whose head is a branch off main."""
    repository = tmp_path / "origin"
    repository.mkdir()
    git(repository, "init", "--quiet", "--initial-branch=main")
    commit(repository, "app.py", "first\n")
    git(repository, "switch", "--quiet", "-c", "feature")
    head = commit(repository, "feature.py", "feature\n")
    git(repository, "update-ref", f"refs/pull/{PULL_REQUEST}/head", head)
    git(repository, "switch", "--quiet", "main")
    commit(repository, "ci.py", "main's checks\n")
    return repository


@pytest.fixture
def checkout(origin: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The CI job's checkout of main, as the working directory."""
    clone = tmp_path / "checkout"
    git(tmp_path, "clone", "--quiet", str(origin), str(clone))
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
    assert f"| Approved head (= `refs/pull/{PULL_REQUEST}/head`) | `{head}` |" in summary
    assert f"| main: workflows, test configuration | `{main_commit}` |" in summary
    assert f"| Tested: the head merged into main (not pushed) | `{merge}` |" in summary


def test_every_job_of_a_run_tests_the_same_merge_commit(origin: Path, tmp_path: Path) -> None:
    merges = []
    for job in ("format", "pytest"):
        clone = tmp_path / job
        git(tmp_path, "clone", "--quiet", str(origin), str(clone))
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
