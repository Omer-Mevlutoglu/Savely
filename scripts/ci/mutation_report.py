"""Picks the mutants to run in CI and turns mutmut's results into a Markdown report.

Used by `.github/workflows/mutation.yml` (decision record 0019):

    # Changed files of a pull request → mutmut name patterns, one per line.
    python -m scripts.ci.mutation_report targets changed-files.txt > patterns.txt
    mutmut run <every pattern in patterns.txt>

    # `mutmut results --all true` → a report, and the names of surviving mutants.
    mutmut results --all true > results.txt
    python -m scripts.ci.mutation_report summary results.txt --patterns patterns.txt
    python -m scripts.ci.mutation_report survivors results.txt --patterns patterns.txt

Without `--patterns` the report covers every mutant, as in the weekly full run.
"""

import argparse
import fnmatch
import re
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

SOURCE_ROOT = PurePosixPath("app")
# Alembic runs migrations in its own process, so mutating them tests nothing (pyproject.toml).
NOT_MUTATED_ROOT = SOURCE_ROOT / "db" / "migrations"
PACKAGE_MODULE = "__init__"
# mutmut names a mutant `<module>.x_<function>__mutmut_<n>` or
# `<module>.xǁ<Class>ǁ<method>__mutmut_<n>`. A package's `__init__` is left out of the module.
FUNCTION_PREFIXES = ("x_", "xǁ")
MUTANT_NAME = re.compile(r"^(?P<module>.+?)\.x[_ǁ].*__mutmut_\d+$")
RESULT_LINE = re.compile(r"^\s*(?P<name>\S+): (?P<status>.+?)\s*$")

KILLED = "killed"
SURVIVED = "survived"
NO_TESTS = "no tests"
TIMEOUT = "timeout"
CAUGHT_BY_TYPE_CHECK = "caught by type check"
NOT_CHECKED = "not checked"
SKIPPED = "skipped"
# Statuses that mean a test (or mypy) noticed the change.
DETECTED_STATUSES = frozenset({KILLED, TIMEOUT, CAUGHT_BY_TYPE_CHECK})
# Statuses that say nothing about the tests: the mutant never ran.
UNTESTED_STATUSES = frozenset({NOT_CHECKED, SKIPPED})
STATUS_ORDER = (
    KILLED,
    TIMEOUT,
    CAUGHT_BY_TYPE_CHECK,
    SURVIVED,
    NO_TESTS,
    "suspicious",
    "segfault",
    "check was interrupted by user",
    SKIPPED,
    NOT_CHECKED,
)
WEAKEST_MODULES_SHOWN = 15
SURVIVORS_LISTED_PER_MODULE = 20


@dataclass(frozen=True)
class MutantResult:
    """One line of `mutmut results`: a mutant and what happened to it."""

    name: str
    status: str

    @property
    def module(self) -> str:
        """The dotted module the mutant changes, e.g. `app.types.registry`."""
        match = MUTANT_NAME.match(self.name)
        return match.group("module") if match else self.name


@dataclass
class ModuleScore:
    """How many mutants of one module each status got."""

    module: str
    statuses: Counter[str] = field(default_factory=Counter)

    @property
    def missed(self) -> int:
        """Mutants that no test noticed: survivors and mutants no test runs."""
        return self.statuses[SURVIVED] + self.statuses[NO_TESTS]

    @property
    def tested(self) -> int:
        """Mutants that ran, so their outcome says something about the tests."""
        return sum(n for status, n in self.statuses.items() if status not in UNTESTED_STATUSES)

    @property
    def score(self) -> float | None:
        """Share of tested mutants that were detected, or None if none was tested."""
        if not self.tested:
            return None
        detected = sum(self.statuses[status] for status in DETECTED_STATUSES)
        return detected / self.tested


def module_of_path(path: str) -> str | None:
    """Return the dotted module of a Python file that mutation testing covers.

    Args:
        path: A repository-relative path, as `git diff --name-only` prints it.

    Returns:
        The module, e.g. `app.types.registry`, or None for files outside `app/`,
        files that are not Python, and migrations.
    """
    file = PurePosixPath(path.strip())
    if file.suffix != ".py" or not file.is_relative_to(SOURCE_ROOT):
        return None
    if file.is_relative_to(NOT_MUTATED_ROOT):
        return None
    parts = file.with_suffix("").parts
    if parts[-1] == PACKAGE_MODULE:
        parts = parts[:-1]
    return ".".join(parts)


def mutant_patterns(changed_paths: Iterable[str]) -> list[str]:
    """Return the mutmut name patterns that select the mutants of the changed files.

    Args:
        changed_paths: Repository-relative paths of the changed files.

    Returns:
        Two patterns per covered module (functions and methods), sorted, without duplicates.
    """
    modules = {module for path in changed_paths if (module := module_of_path(path))}
    return [f"{module}.{prefix}*" for module in sorted(modules) for prefix in FUNCTION_PREFIXES]


def parse_results(lines: Iterable[str]) -> list[MutantResult]:
    """Parse the output of `mutmut results --all true`.

    Args:
        lines: The output, one mutant per line (`<name>: <status>`).

    Returns:
        One result per mutant line. Blank and other lines are ignored.
    """
    results = []
    for line in lines:
        match = RESULT_LINE.match(line)
        if match and MUTANT_NAME.match(match.group("name")):
            results.append(MutantResult(match.group("name"), match.group("status")))
    return results


def select(results: Iterable[MutantResult], patterns: Sequence[str] | None) -> list[MutantResult]:
    """Keep the results whose mutant matches one of the patterns, or all without patterns."""
    if patterns is None:
        return list(results)
    return [r for r in results if any(fnmatch.fnmatchcase(r.name, p) for p in patterns)]


def score_modules(results: Iterable[MutantResult]) -> list[ModuleScore]:
    """Count the statuses per module, weakest first (most missed mutants, then lowest score)."""
    scores: dict[str, ModuleScore] = {}
    for result in results:
        scores.setdefault(result.module, ModuleScore(result.module)).statuses[result.status] += 1
    return sorted(
        scores.values(),
        key=lambda s: (-s.missed, s.score if s.score is not None else 1.0, s.module),
    )


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _ordered_statuses(counts: Counter[str]) -> list[str]:
    known = [status for status in STATUS_ORDER if counts[status]]
    return known + sorted(status for status in counts if status not in STATUS_ORDER)


def render_summary(title: str, results: Sequence[MutantResult]) -> str:
    """Render the Markdown report: totals, the weakest modules and their surviving mutants.

    Args:
        title: The report's heading.
        results: The mutants to report on.

    Returns:
        The report, ending with a newline.
    """
    lines = [f"## {title}", ""]
    if not results:
        lines += ["No mutants to report: the selected code has no functions mutmut can change.", ""]
        return "\n".join(lines)
    totals = Counter(result.status for result in results)
    overall = ModuleScore("all", totals)
    lines += [
        f"Mutation score: **{_percent(overall.score)}** of {overall.tested} tested mutants "
        f"were caught. {overall.missed} were missed (survived or no test runs them).",
        "",
        "| Status | Mutants |",
        "|---|---:|",
        *(f"| {status} | {totals[status]} |" for status in _ordered_statuses(totals)),
        "",
    ]
    if totals[NOT_CHECKED]:
        lines += [
            f"{totals[NOT_CHECKED]} mutants were not checked: "
            "the run stopped before them, usually at its time limit.",
            "",
        ]
    modules = score_modules(results)
    weakest = [module for module in modules if module.missed][:WEAKEST_MODULES_SHOWN]
    if weakest:
        lines += [
            "### Weakest-tested modules",
            "",
            "| Module | Missed | Tested | Score |",
            "|---|---:|---:|---:|",
            *(f"| `{m.module}` | {m.missed} | {m.tested} | {_percent(m.score)} |" for m in weakest),
            "",
            "### Missed mutants",
            "",
            "Show one with `mutmut show <name>`. A survivor that changes nothing a caller "
            "could notice is an equivalent mutant, not a gap.",
            "",
        ]
        lines += _missed_mutant_lines(results, weakest)
    return "\n".join(lines)


def _missed_mutant_lines(
    results: Sequence[MutantResult], modules: Sequence[ModuleScore]
) -> list[str]:
    lines = []
    for module in modules:
        missed = [
            r for r in results if r.module == module.module and r.status in (SURVIVED, NO_TESTS)
        ]
        lines.append(f"- `{module.module}`")
        for result in missed[:SURVIVORS_LISTED_PER_MODULE]:
            lines.append(f"  - `{result.name}` ({result.status})")
        hidden = len(missed) - SURVIVORS_LISTED_PER_MODULE
        if hidden > 0:
            lines.append(f"  - … and {hidden} more in the artifact")
    lines.append("")
    return lines


def survivor_names(results: Iterable[MutantResult]) -> list[str]:
    """Return the names of the mutants that survived, in order."""
    return [result.name for result in results if result.status == SURVIVED]


def _read_lines(path: str) -> list[str]:
    with open(path, encoding="utf-8") as file:
        return file.read().splitlines()


def _read_patterns(path: str | None) -> list[str] | None:
    if path is None:
        return None
    return [line for line in _read_lines(path) if line.strip()]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    targets = commands.add_parser("targets", help="changed files → mutmut name patterns")
    targets.add_argument("changed_files", help="file with one changed path per line")
    for name, text in (("summary", "Markdown report"), ("survivors", "surviving mutants")):
        command = commands.add_parser(name, help=f"mutmut results → {text}")
        command.add_argument("results", help="output of `mutmut results --all true`")
        command.add_argument("--patterns", help="report only the mutants these patterns select")
        if name == "summary":
            command.add_argument("--title", default="Mutation testing")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command and print its output.

    Args:
        argv: The command-line arguments, without the program name.

    Returns:
        The exit code, 0.
    """
    arguments = _build_parser().parse_args(argv)
    if arguments.command == "targets":
        output = mutant_patterns(_read_lines(arguments.changed_files))
        sys.stdout.write("".join(f"{pattern}\n" for pattern in output))
        return 0
    results = select(
        parse_results(_read_lines(arguments.results)), _read_patterns(arguments.patterns)
    )
    if arguments.command == "summary":
        sys.stdout.write(render_summary(arguments.title, results))
    else:
        sys.stdout.write("".join(f"{name}\n" for name in survivor_names(results)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
