"""SAV-51 pytest plugin: start every child late, as an unscheduled child would.

With `SAV51_CHILD_START_DELAY=<seconds>`, every child that
`asyncio.create_subprocess_exec` starts is stopped (SIGSTOP) as soon as the
call returns, and continued (SIGCONT) that many seconds later. Only that exact
pid is signalled. Measured on this Mac, the stand-in's shell reaches its first
line about 200 ms after the call returns, so the stop normally lands before
`trap`, but this is not guaranteed. Without the variable, nothing is changed.
The terminal summary lists every child that was delayed.

    SAV51_CHILD_START_DELAY=1.5 PYTHONPATH=docs/investigations/sav-51/plugins \
        pytest -p no:cacheprovider -p sav51_startup_delay tests/pipeline/media/test_media.py
"""

import asyncio
import os
import signal
import time

import pytest

_DELAY_VARIABLE = "SAV51_CHILD_START_DELAY"
_DELAYED: list[str] = []
_SPAWN = asyncio.create_subprocess_exec


def _resume(pid: int, stopped_at: float) -> None:
    try:
        os.kill(pid, signal.SIGCONT)
    except ProcessLookupError:
        _DELAYED.append(f"pid {pid}: gone before SIGCONT")
        return
    _DELAYED.append(f"pid {pid}: continued after {time.monotonic() - stopped_at:.3f} s")


async def _spawn_late(
    program: str, *arguments: str, **options: object
) -> asyncio.subprocess.Process:
    process = await _SPAWN(program, *arguments, **options)  # type: ignore[arg-type]
    delay = float(os.environ[_DELAY_VARIABLE])
    os.kill(process.pid, signal.SIGSTOP)
    asyncio.get_running_loop().call_later(delay, _resume, process.pid, time.monotonic())
    return process


if os.environ.get(_DELAY_VARIABLE):
    # Replaced for this pytest process only; the narrower signature covers the app's calls.
    asyncio.create_subprocess_exec = _spawn_late  # type: ignore[assignment]


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """List the delay and every delayed child."""
    delay = os.environ.get(_DELAY_VARIABLE)
    terminalreporter.write_line(f"SAV51-STARTUP-DELAY {delay or 'off'}")
    for line in _DELAYED:
        terminalreporter.write_line(f"SAV51-DELAYED {line}")
