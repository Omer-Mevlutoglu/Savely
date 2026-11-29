from pathlib import Path

import pytest

from scripts.ci.mutation_report import (
    MutantResult,
    main,
    module_of_path,
    mutant_patterns,
    parse_results,
    render_summary,
    score_modules,
    select,
    survivor_names,
)

REGISTRY_GET = "app.types.registry.xǁContentTypeRegistryǁget__mutmut_1"
REGISTRY_ALL = "app.types.registry.xǁContentTypeRegistryǁall__mutmut_1"
TOOLS_RUN = "app.pipeline.media.tools.x_run_tool__mutmut_3"
PACKAGE_FUNCTION = "app.pipeline.x_helper__mutmut_1"
RESULTS_OUTPUT = f"""
    {REGISTRY_GET}: killed
    {REGISTRY_ALL}: survived
    {TOOLS_RUN}: no tests
    {PACKAGE_FUNCTION}: not checked
    app.pipeline.media.tools.x_run_tool__mutmut_4: timeout
Running mutation testing
"""


@pytest.mark.parametrize(
    ("path", "module"),
    [
        ("app/types/registry.py", "app.types.registry"),
        ("app/pipeline/__init__.py", "app.pipeline"),
        ("app/main.py", "app.main"),
        ("tests/types/test_registry.py", None),
        ("app/db/migrations/versions/rev_0001_init.py", None),
        ("app/db/migrations/env.py", None),
        ("docs/development.md", None),
        ("scripts/ci/mutation_report.py", None),
        ("application/x.py", None),
    ],
)
def test_only_python_files_under_app_outside_migrations_are_mutated(
    path: str, module: str | None
) -> None:
    assert module_of_path(path) == module


def test_changed_files_become_one_function_and_one_method_pattern_per_module() -> None:
    changed = ["app/types/registry.py", "README.md", "app/types/registry.py", "app/main.py\n"]

    assert mutant_patterns(changed) == [
        "app.main.x_*",
        "app.main.xǁ*",
        "app.types.registry.x_*",
        "app.types.registry.xǁ*",
    ]


def test_no_changed_app_files_give_no_patterns() -> None:
    assert mutant_patterns(["README.md", "tests/conftest.py"]) == []


def test_the_patterns_select_their_modules_mutants_only() -> None:
    results = parse_results(RESULTS_OUTPUT.splitlines())

    selected = select(results, mutant_patterns(["app/types/registry.py"]))

    assert [r.name for r in selected] == [REGISTRY_GET, REGISTRY_ALL]


def test_a_package_pattern_does_not_select_its_submodules() -> None:
    results = parse_results(RESULTS_OUTPUT.splitlines())

    selected = select(results, mutant_patterns(["app/pipeline/__init__.py"]))

    assert [r.name for r in selected] == [PACKAGE_FUNCTION]


def test_results_are_parsed_with_their_module_and_other_lines_are_ignored() -> None:
    results = parse_results(RESULTS_OUTPUT.splitlines())

    assert results[0] == MutantResult(REGISTRY_GET, "killed")
    assert results[2].status == "no tests"
    assert [r.module for r in results] == [
        "app.types.registry",
        "app.types.registry",
        "app.pipeline.media.tools",
        "app.pipeline",
        "app.pipeline.media.tools",
    ]


def test_modules_are_ranked_by_missed_mutants_and_scored_on_tested_ones() -> None:
    results = parse_results(RESULTS_OUTPUT.splitlines())

    scores = {s.module: s for s in score_modules(results)}

    assert scores["app.types.registry"].score == 0.5
    assert scores["app.pipeline.media.tools"].score == 0.5
    assert scores["app.pipeline"].tested == 0
    assert scores["app.pipeline"].score is None
    assert [s.module for s in score_modules(results)][-1] == "app.pipeline"


def test_the_summary_shows_totals_weak_modules_and_missed_mutants() -> None:
    results = parse_results(RESULTS_OUTPUT.splitlines())

    summary = render_summary("Mutation testing: changed files", results)

    assert summary.startswith("## Mutation testing: changed files\n")
    assert "Mutation score: **50.0%** of 4 tested mutants were caught. 2 were missed" in summary
    assert "| survived | 1 |" in summary
    assert "1 mutants were not checked: the run stopped before them" in summary
    assert "| `app.types.registry` | 1 | 2 | 50.0% |" in summary
    assert f"  - `{REGISTRY_ALL}` (survived)" in summary
    assert f"  - `{TOOLS_RUN}` (no tests)" in summary
    assert REGISTRY_GET not in summary


def test_the_summary_of_nothing_says_there_was_nothing_to_mutate() -> None:
    summary = render_summary("Mutation testing", [])

    assert "No mutants to report" in summary


def test_long_lists_of_missed_mutants_are_cut_in_the_summary() -> None:
    results = [MutantResult(f"app.big.x_f__mutmut_{n}", "survived") for n in range(25)]

    summary = render_summary("Mutation testing", results)

    assert "app.big.x_f__mutmut_19" in summary
    assert "app.big.x_f__mutmut_20`" not in summary
    assert "… and 5 more in the artifact" in summary


def test_survivors_are_listed_by_name() -> None:
    results = parse_results(RESULTS_OUTPUT.splitlines())

    assert survivor_names(results) == [REGISTRY_ALL]


def test_the_command_line_reads_files_and_prints_its_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    changed = tmp_path / "changed.txt"
    changed.write_text("app/types/registry.py\n", encoding="utf-8")
    patterns = tmp_path / "patterns.txt"
    results = tmp_path / "results.txt"
    results.write_text(RESULTS_OUTPUT, encoding="utf-8")

    assert main(["targets", str(changed)]) == 0
    patterns.write_text(capsys.readouterr().out, encoding="utf-8")
    assert main(["survivors", str(results), "--patterns", str(patterns)]) == 0
    assert capsys.readouterr().out == f"{REGISTRY_ALL}\n"
    assert main(["summary", str(results), "--patterns", str(patterns), "--title", "PR"]) == 0
    assert capsys.readouterr().out.startswith("## PR\n")
