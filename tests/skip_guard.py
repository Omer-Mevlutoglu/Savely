"""Turns skipped tests into errors when every test service must be present.

Tests that need Postgres, Redis or ffmpeg skip themselves when those are missing,
so a run without them still looks green. CI sets `FAIL_ON_SKIPPED_TESTS=1`: then
every skip is reported as an error that names the original reason, and pytest
fails. Only tests marked `live` may still skip, because they need a paid model
key that CI never has. Expected failures (`xfail`) are not skips and stay as they are.
"""

import os
from collections.abc import Generator, Mapping

import pytest

FAIL_ON_SKIP_VARIABLE = "FAIL_ON_SKIPPED_TESTS"
SWITCHED_ON_VALUE = "1"
ALLOWED_TO_SKIP_MARKER = "live"


def skips_must_fail(environ: Mapping[str, str]) -> bool:
    """Return whether skipped tests must fail in this environment.

    Args:
        environ: The environment variables to read.

    Returns:
        True when `FAIL_ON_SKIPPED_TESTS` is `1`.
    """
    return environ.get(FAIL_ON_SKIP_VARIABLE) == SWITCHED_ON_VALUE


def _skip_reason(report: pytest.TestReport | pytest.CollectReport) -> str:
    longrepr = report.longrepr
    if isinstance(longrepr, tuple):
        return str(longrepr[2])
    return str(longrepr)


def _is_forbidden_skip(
    report: pytest.TestReport | pytest.CollectReport, node: pytest.Item | pytest.Collector
) -> bool:
    return (
        report.skipped
        and not hasattr(report, "wasxfail")
        and node.get_closest_marker(ALLOWED_TO_SKIP_MARKER) is None
        and skips_must_fail(os.environ)
    )


def _fail(report: pytest.TestReport | pytest.CollectReport) -> None:
    report.longrepr = (
        f"{_skip_reason(report)}\n"
        f"Skipped, but {FAIL_ON_SKIP_VARIABLE}={SWITCHED_ON_VALUE} lets only "
        f"`{ALLOWED_TO_SKIP_MARKER}` tests skip. "
        "Start the missing service (see docs/development.md)."
    )
    report.outcome = "failed"


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Fail a test's skip unless the test is marked `live` or skips are allowed."""
    report = yield
    if _is_forbidden_skip(report, item):
        _fail(report)
    return report


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(
    collector: pytest.Collector,
) -> Generator[None, pytest.CollectReport, pytest.CollectReport]:
    """Fail a module-level skip the same way, so a whole file cannot skip unseen."""
    report = yield
    if _is_forbidden_skip(report, collector):
        _fail(report)
    return report
