"""SAV-51 pytest plugin: print every median `test_retrieval_speed.py` computes.

Read-only: it wraps `statistics.median` for the pytest process, keeps the
values it was given and its result, and prints them in the terminal summary.
The test, its 200 ms limit and its assertion are unchanged.

    PYTHONPATH=docs/investigations/sav-51/plugins \
        pytest -p no:cacheprovider -p sav51_median_probe tests/agent/search/test_retrieval_speed.py
"""

import statistics
from collections.abc import Iterable

import pytest

_RECORDED: list[tuple[list[float], float]] = []
_MEDIAN = statistics.median


def _recording_median(data: Iterable[float]) -> float:
    values = list(data)
    result = _MEDIAN(values)
    _RECORDED.append((values, result))
    return result


# Replaced for this pytest process only; the test passes floats.
statistics.median = _recording_median  # type: ignore[assignment]


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """Print one line per median: the result, then the measured durations."""
    for values, result in _RECORDED:
        durations = ", ".join(f"{value:.4f}" for value in values)
        terminalreporter.write_line(f"SAV51-MEDIAN {result:.4f} s of {durations}")
