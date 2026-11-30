"""mutmut's copy of the project holds the CI files that the tests read.

mutmut runs the tests from its copy of the project in `mutants/`, and a test that
finds a repository file through its own path reads that file from the copy:
`test_pull_request_head.py` reads `.github/workflows/ci.yml`. These tests build the
copy with mutmut's own copy functions (`mutmut.utils.file_utils` in mutmut 3.9) and
the real `[tool.mutmut]` settings, only in a temporary folder instead of `mutants/`,
then run that test module from the copy.
"""

import filecmp
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
CI_DIRECTORY = Path(".github")
CI_WORKFLOW = CI_DIRECTORY / "workflows" / "ci.yml"
TEST_READING_THE_WORKFLOW = Path("tests") / "scripts" / "test_pull_request_head.py"
# The variable mutmut sets in its own process to pick the active mutant. The test run
# in the copy is a separate process, outside any mutant.
MUTANT_VARIABLE = "MUTANT_UNDER_TEST"
COPY_TIMEOUT_SECONDS = 120
TEST_RUN_TIMEOUT_SECONDS = 300
# Runs in a separate process from the repository root, so mutmut reads pyproject.toml
# there. mutmut keeps its settings in a module-level object, and a mutation run runs
# these tests inside its own process, so they must not change that object in theirs.
BUILD_COPY = """
import sys
from pathlib import Path

from mutmut.configuration import config
from mutmut.utils.file_utils import copy_also_copy_files, copy_src_dir

config().mutants_dir = Path(sys.argv[1])
copy_src_dir()
copy_also_copy_files()
"""


def _files_under(directory: Path) -> list[Path]:
    return sorted(path.relative_to(directory) for path in directory.rglob("*") if path.is_file())


@pytest.fixture(scope="module")
def mutation_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The copy of this tree that `mutmut run` makes, built in a temporary folder."""
    copy = tmp_path_factory.mktemp("mutation-copy") / "mutants"
    subprocess.run(
        [sys.executable, "-c", BUILD_COPY, str(copy)],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=True,
        timeout=COPY_TIMEOUT_SECONDS,
    )
    return copy


def test_mutmut_copies_the_ci_files_of_the_tree_under_test(mutation_copy: Path) -> None:
    source = REPOSITORY / CI_DIRECTORY
    copied = mutation_copy / CI_DIRECTORY

    assert (mutation_copy / CI_WORKFLOW).is_file()
    assert _files_under(copied) == _files_under(source)
    _, mismatched, errors = filecmp.cmpfiles(
        source, copied, [str(path) for path in _files_under(source)], shallow=False
    )
    assert (mismatched, errors) == ([], [])


def test_the_workflow_tests_pass_when_run_from_mutmut_copy(mutation_copy: Path) -> None:
    environment = {name: value for name, value in os.environ.items() if name != MUTANT_VARIABLE}

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "-q",
            str(TEST_READING_THE_WORKFLOW),
        ],
        cwd=mutation_copy,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=TEST_RUN_TIMEOUT_SECONDS,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
