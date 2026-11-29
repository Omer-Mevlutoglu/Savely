"""The skip guard: with `FAIL_ON_SKIPPED_TESTS=1` only `live` tests may skip.

Each test runs a small pytest session on generated test files, in this process.
"""

import pytest

from tests.skip_guard import FAIL_ON_SKIP_VARIABLE, skips_must_fail

GUARD_PLUGIN = "tests.skip_guard"
LIVE_MARKER_INI = """
[pytest]
asyncio_default_fixture_loop_scope = function
markers =
    live: calls a paid model
"""
TESTS_THAT_SKIP = """
import pytest


@pytest.fixture
def service_url():
    pytest.skip("TEST_SERVICE_URL is not set")


def test_that_passes():
    pass


def test_that_needs_a_service(service_url):
    pass


@pytest.mark.skipif(True, reason="the tool is not installed")
def test_that_needs_a_tool():
    pass


def test_that_skips_itself():
    pytest.skip("skipped from inside the test")


@pytest.mark.live
def test_that_calls_a_paid_model():
    pytest.skip("no model key")


@pytest.mark.xfail(reason="a known bug")
def test_of_a_known_bug():
    assert False
"""
MODULE_THAT_SKIPS = """
import pytest

pytest.skip("this whole file needs a service", allow_module_level=True)


def test_never_collected():
    pass
"""


@pytest.fixture
def skipping_tests(pytester: pytest.Pytester) -> pytest.Pytester:
    pytester.makeini(LIVE_MARKER_INI)
    pytester.makepyfile(test_skipping=TESTS_THAT_SKIP)
    return pytester


def test_without_the_switch_skipped_tests_stay_skipped(
    skipping_tests: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(FAIL_ON_SKIP_VARIABLE, raising=False)

    result = skipping_tests.runpytest("-p", GUARD_PLUGIN)

    result.assert_outcomes(passed=1, skipped=4, xfailed=1)
    assert result.ret == pytest.ExitCode.OK


def test_with_the_switch_every_skip_but_live_fails_the_run(
    skipping_tests: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(FAIL_ON_SKIP_VARIABLE, "1")

    result = skipping_tests.runpytest("-p", GUARD_PLUGIN, "-rA")

    # A skip in a fixture or a skipif mark happens at setup, so pytest reports an error.
    result.assert_outcomes(passed=1, failed=1, errors=2, skipped=1, xfailed=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines_random(
        [
            "*TEST_SERVICE_URL is not set*",
            "*the tool is not installed*",
            "*skipped from inside the test*",
            "*Skipped, but FAIL_ON_SKIPPED_TESTS=1 lets only `live` tests skip*",
            "SKIPPED*no model key*",
        ]
    )


def test_with_the_switch_a_skipped_module_fails_the_run(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(FAIL_ON_SKIP_VARIABLE, "1")
    pytester.makeini(LIVE_MARKER_INI)
    pytester.makepyfile(test_module_skip=MODULE_THAT_SKIPS)

    result = pytester.runpytest("-p", GUARD_PLUGIN)

    result.assert_outcomes(errors=1)
    assert result.ret == pytest.ExitCode.INTERRUPTED
    result.stdout.fnmatch_lines(["*this whole file needs a service*"])


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1", True), ("0", False), ("", False), ("true", False)],
)
def test_only_the_value_1_switches_the_guard_on(value: str, expected: bool) -> None:
    assert skips_must_fail({FAIL_ON_SKIP_VARIABLE: value}) is expected


def test_the_guard_is_off_when_the_variable_is_missing() -> None:
    assert skips_must_fail({}) is False


def test_the_suite_loads_the_guard(pytestconfig: pytest.Config) -> None:
    assert pytestconfig.pluginmanager.has_plugin(GUARD_PLUGIN)
