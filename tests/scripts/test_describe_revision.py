"""The revision table every CI job writes, on throwaway Git repositories."""

import subprocess
from pathlib import Path

import pytest

from scripts.ci.describe_revision import main

PYPROJECT_WITH_MINIMUM = "[tool.coverage.report]\nfail_under = 93.8\n"
CONFTEST_WITH_GUARD = 'pytest_plugins = ["pytester", "tests.skip_guard"]\n'


def git(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@localhost", *arguments],
        cwd=repository,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def commit(repository: Path, files: dict[str, str]) -> str:
    for name, content in files.items():
        path = repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        git(repository, "add", name)
    git(repository, "commit", "--quiet", "-m", "change")
    return git(repository, "rev-parse", "HEAD")


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Main with CI's configuration, and an old branch from before it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "--quiet", "--initial-branch=main")
    commit(repo, {"app/main.py": "first\n"})
    git(repo, "switch", "--quiet", "-c", "old-pull-request")
    commit(repo, {"app/feature.py": "feature\n"})
    git(repo, "switch", "--quiet", "main")
    commit(
        repo,
        {
            "pyproject.toml": PYPROJECT_WITH_MINIMUM,
            "tests/conftest.py": CONFTEST_WITH_GUARD,
            ".github/workflows/ci.yml": "name: CI\n",
        },
    )
    monkeypatch.chdir(repo)
    return repo


def merge(repo: Path, branch: str) -> None:
    git(repo, "merge", "--quiet", "--no-ff", "--no-edit", branch)


def describe(event: str, capsys: pytest.CaptureFixture[str]) -> str:
    assert main(["--event", event]) == 0
    return capsys.readouterr().out


def test_a_pull_request_merge_names_both_parents_and_main_as_the_ci_source(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main_commit = git(repository, "rev-parse", "HEAD")
    head = git(repository, "rev-parse", "old-pull-request")
    merge(repository, "old-pull-request")
    tested = git(repository, "rev-parse", "HEAD")

    table = describe("pull_request", capsys)

    assert "| Event | `pull_request` |" in table
    assert f"| Tested commit | `{tested}` |" in table
    assert f"| First parent: base (main) | `{main_commit}` |" in table
    assert f"| Second parent: the merged head (the pull request's head) | `{head}` |" in table
    assert (
        f"| CI configuration from | main (`{main_commit}`); the merged head changes none" in table
    )
    assert "| Coverage minimum in the tested tree | 93.8% |" in table
    assert "| Skip guard loaded by tests/conftest.py | yes |" in table


def test_a_pull_request_that_changes_ci_files_names_them(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(repository, "switch", "--quiet", "old-pull-request")
    commit(repository, {"tests/skip_guard.py": "# changed by the pull request\n"})
    git(repository, "switch", "--quiet", "main")
    merge(repository, "old-pull-request")

    table = describe("pull_request", capsys)

    assert "with the merged head's changes to `tests/skip_guard.py` |" in table


def test_a_commit_with_one_parent_is_described_as_itself(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parent = git(repository, "rev-parse", "HEAD~1")

    table = describe("push", capsys)

    assert f"| Parents | `{parent}` |" in table
    assert "| CI configuration from | the tested commit itself |" in table
    assert "First parent" not in table


def test_a_tree_without_ci_configuration_says_so(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(repository, "switch", "--quiet", "old-pull-request")

    table = describe("pull_request", capsys)

    assert "| Coverage minimum in the tested tree | not set |" in table
    assert "| Skip guard loaded by tests/conftest.py | **no** |" in table


def test_a_shallow_checkout_without_main_says_the_ci_source_was_not_checked(
    repository: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    merge(repository, "old-pull-request")
    shallow = tmp_path / "shallow"
    git(tmp_path, "clone", "--quiet", "--depth", "1", f"file://{repository}", str(shallow))
    monkeypatch.chdir(shallow)

    table = describe("push", capsys)

    assert "not checked, because main's commit was not fetched" in table
