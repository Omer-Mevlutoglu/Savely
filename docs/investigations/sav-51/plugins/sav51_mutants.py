"""SAV-51 pytest plugin: break one clean-up guarantee, to check the tests notice.

`SAV51_MUTANT` selects the mutant. The app's files are not edited; the method
is replaced in this pytest process only.

- `no-shield`: stopping is no longer shielded, so a cancellation that arrives
  while a timed-out tool is being stopped cuts the stop short.
- `no-kill`: stopping sends SIGTERM and waits, but never SIGKILL.

    SAV51_MUTANT=no-kill PYTHONPATH=docs/investigations/sav-51/plugins \
        pytest -p no:cacheprovider -p sav51_mutants tests/pipeline/media/test_media.py
"""

import asyncio
import os

import pytest

from app.pipeline.media.tools import FfmpegMediaTools

_MUTANT_VARIABLE = "SAV51_MUTANT"


async def _stop_without_shield(
    self: FfmpegMediaTools, process: asyncio.subprocess.Process, name: str
) -> None:
    await self._stop(process, name)


async def _stop_without_kill(
    self: FfmpegMediaTools, process: asyncio.subprocess.Process, name: str
) -> None:
    if process.returncode is not None:
        return
    try:
        process.terminate()
    except ProcessLookupError:
        return
    try:
        async with asyncio.timeout(self._stop_timeout_seconds):
            await process.wait()
    except TimeoutError:
        return


_MUTANTS = {
    "no-shield": ("_stop_even_if_cancelled", _stop_without_shield),
    "no-kill": ("_stop", _stop_without_kill),
}

_SELECTED = os.environ.get(_MUTANT_VARIABLE)
if _SELECTED:
    _method, _replacement = _MUTANTS[_SELECTED]
    setattr(FfmpegMediaTools, _method, _replacement)


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """Name the mutant this run used."""
    terminalreporter.write_line(f"SAV51-MUTANT {_SELECTED or 'none'}")
