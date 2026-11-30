"""SAV-51: timeline of the media timeout-cleanup cancellation scenario.

Runs the scenario of
`tests/pipeline/media/test_media.py::test_a_cancellation_during_timeout_cleanup_still_kills_and_reaps_the_tool`
against the unchanged `FfmpegMediaTools`, with a synthetic stand-in tool, and
records for every run: when the child was spawned, when it was ready (its
Python started, which is after the shell's `trap`), when SIGTERM and SIGKILL
were sent to the exact child pid, how it exited, which exception the run
raised, whether the run's own deadline arrived during the timeout clean-up,
and whether the pid was reaped.

It is an investigation tool, not a test: it calls no external service and
changes no app code. The spawn and signal times are read by wrapping the
`Process` object that `asyncio.create_subprocess_exec` returns, in this
process only.

    python docs/investigations/sav-51/media_timeout_timeline.py --mode test --runs 100

Modes:
    test:        the stand-in exactly as the test builds it
                 (`trap '' TERM` in `/bin/sh`, then `exec python`).
    paused:      the same, but the exact child is stopped (SIGSTOP) right
                 after it is spawned and continued (SIGCONT) `--delay` seconds
                 later, as a child that is not scheduled in time would be.
    late-start:  control: the shell sleeps `--delay` seconds *after* `trap`,
                 a late child that already refuses SIGTERM.
    inherited:   the proposed test fix, paused like `paused`: SIGTERM is
                 blocked in the spawning thread while the tool starts, so
                 the child refuses it from its first instruction.
"""

import argparse
import asyncio
import json
import os
import signal
import statistics
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final

from app.pipeline.media.tools import FfmpegMediaTools, MediaToolError

# The test's own numbers (tests/pipeline/media/test_media.py).
TOOL_TIMEOUT_SECONDS: Final = 0.3
STOP_TIMEOUT_SECONDS: Final = 0.8
DEADLINE_SECONDS: Final = 0.5
SLOW_TOOL_SECONDS: Final = 3
MODES: Final = ("test", "paused", "late-start", "inherited")
PAUSED_MODES: Final = ("paused", "inherited")


@dataclass
class RunRecord:
    """What one run did, in seconds since the run's deadline was set."""

    mode: str
    delay: float
    pid: int | None = None
    spawned: float | None = None
    trap_set: float | None = None
    child_ready: float | None = None
    continued: float | None = None
    sigterm_sent: float | None = None
    sigkill_sent: float | None = None
    returncode: int | None = None
    outcome: str = ""
    deadline_during_cleanup: bool = False
    elapsed: float = 0.0
    reaped: bool | None = None
    alive_after: bool | None = None


def write_tool(folder: Path, mode: str, delay: float) -> tuple[Path, Path, Path]:
    """Write the stand-in tool.

    Returns:
        The tool, the file the shell touches right after `trap` (a builtin, so
        no process is started and the unprotected window is not lengthened),
        and the file its Python writes when it runs.
    """
    trap_file = folder / "tool.trapped"
    ready_file = folder / "tool.ready"
    script = folder / "slow_tool.py"
    script.write_text(
        "import os, pathlib, time\n"
        f"pathlib.Path({str(ready_file)!r}).write_text("
        "f'{os.getpid()} {time.monotonic()}')\n"
        f"time.sleep({SLOW_TOOL_SECONDS})\n",
        encoding="utf-8",
    )
    after_trap = f"sleep {delay}\n" if mode == "late-start" else ""
    wrapper = folder / "slow_tool"
    wrapper.write_text(
        f"#!/bin/sh\ntrap '' TERM\n: > {trap_file}\n{after_trap}"
        f'exec {sys.executable} -I {script} "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    return wrapper, trap_file, ready_file


@contextmanager
def recording_spawns(
    record: RunRecord, origin: float, pause_seconds: float | None
) -> Iterator[list[asyncio.subprocess.Process]]:
    """Record the spawn and the signals sent to the child, by wrapping its `Process`.

    With `pause_seconds`, the child is stopped as soon as it is spawned and
    continued that long after.
    """
    original = asyncio.create_subprocess_exec
    spawned: list[asyncio.subprocess.Process] = []

    async def spawn(*args: object, **kwargs: object) -> asyncio.subprocess.Process:
        process = await original(*args, **kwargs)  # type: ignore[arg-type]
        record.pid = process.pid
        record.spawned = time.monotonic() - origin
        spawned.append(process)
        if pause_seconds is not None:
            os.kill(process.pid, signal.SIGSTOP)
            asyncio.get_running_loop().call_later(pause_seconds, resume, process.pid)
        process.terminate = sent(process.terminate, "sigterm_sent")  # type: ignore[method-assign]
        process.kill = sent(process.kill, "sigkill_sent")  # type: ignore[method-assign]
        return process

    def resume(pid: int) -> None:
        record.continued = time.monotonic() - origin
        try:
            os.kill(pid, signal.SIGCONT)
        except ProcessLookupError:
            return

    def sent(send: Callable[[], None], name: str) -> Callable[[], None]:
        def send_and_record() -> None:
            setattr(record, name, time.monotonic() - origin)
            send()

        return send_and_record

    asyncio.create_subprocess_exec = spawn
    try:
        yield spawned
    finally:
        asyncio.create_subprocess_exec = original


@contextmanager
def sigterm_blocked_for_children(enabled: bool) -> Iterator[None]:
    """Block SIGTERM in this thread, so a child forked here starts with it blocked."""
    if not enabled:
        yield
        return
    previous = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, previous)


def reaped(pid: int) -> bool:
    """Whether the child is gone from the process table (no zombie left)."""
    try:
        os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        return True
    return False


def is_running(pid: int) -> bool:
    """Whether a process with this pid exists; an unreaped child still does."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


async def run_once(mode: str, delay: float, folder: Path) -> RunRecord:
    """Run the scenario once with a fresh stand-in tool and return its timeline."""
    program, trap_file, ready_file = write_tool(folder, mode, delay)
    tools = FfmpegMediaTools(
        ffmpeg_path=str(program),
        ffprobe_path=str(program),
        timeout_seconds=TOOL_TIMEOUT_SECONDS,
        stop_timeout_seconds=STOP_TIMEOUT_SECONDS,
    )
    record = RunRecord(mode=mode, delay=delay)
    origin = time.monotonic()
    origin_wall = time.time()
    blocked = sigterm_blocked_for_children(mode == "inherited")
    pause = delay if mode in PAUSED_MODES else None
    with recording_spawns(record, origin, pause) as spawned, blocked:
        try:
            async with asyncio.timeout(DEADLINE_SECONDS):
                await tools.probe(folder / "clip.mp4")
            record.outcome = "returned"
        except TimeoutError as raised:
            record.outcome = "TimeoutError"
            # The deadline's CancelledError is raised inside the tool-timeout handler,
            # so its context is the tool's TimeoutError when it came during clean-up.
            record.deadline_during_cleanup = isinstance(
                getattr(raised.__cause__, "__context__", None), TimeoutError
            )
        except MediaToolError as raised:
            record.outcome = f"MediaToolError: {raised}"
    record.elapsed = time.monotonic() - origin
    if spawned:
        record.returncode = spawned[0].returncode
    if trap_file.exists():
        record.trap_set = trap_file.stat().st_mtime - origin_wall
    if ready_file.exists() and ready_file.read_text():
        _, ready_at = ready_file.read_text().split()
        record.child_ready = float(ready_at) - origin
    if record.pid is not None:
        record.alive_after = is_running(record.pid)
        record.reaped = reaped(record.pid)
    return record


def summarize(records: list[RunRecord]) -> dict[str, object]:
    """Count outcomes, signals and reaping over all runs."""
    outcomes: dict[str, int] = {}
    for record in records:
        outcomes[record.outcome] = outcomes.get(record.outcome, 0) + 1
    spawns = [record.spawned for record in records if record.spawned is not None]
    trapped = [record.trap_set for record in records if record.trap_set is not None]
    ready = [record.child_ready for record in records if record.child_ready is not None]
    return {
        "runs": len(records),
        "outcomes": outcomes,
        "deadline_during_cleanup": sum(record.deadline_during_cleanup for record in records),
        "returncodes": sorted({str(record.returncode) for record in records}),
        "trap_set_before_sigterm": sum(
            record.trap_set is not None
            and record.sigterm_sent is not None
            and record.trap_set < record.sigterm_sent
            for record in records
        ),
        "child_ready_before_sigterm": sum(
            record.child_ready is not None
            and record.sigterm_sent is not None
            and record.child_ready < record.sigterm_sent
            for record in records
        ),
        "sigkill_sent": sum(record.sigkill_sent is not None for record in records),
        "alive_after": sum(bool(record.alive_after) for record in records),
        "not_reaped": sum(record.reaped is False for record in records),
        "spawn_seconds_median_max": [statistics.median(spawns), max(spawns)] if spawns else None,
        "trap_seconds_median_max": [statistics.median(trapped), max(trapped)] if trapped else None,
        "ready_seconds_median_max": [statistics.median(ready), max(ready)] if ready else None,
        "elapsed_max": max(record.elapsed for record in records),
    }


async def collect(mode: str, runs: int, delay: float) -> list[RunRecord]:
    """Run the scenario `runs` times, one after the other."""
    records = []
    for _ in range(runs):
        with tempfile.TemporaryDirectory(prefix="sav51-") as folder:
            records.append(await run_once(mode, delay, Path(folder)))
    return records


def main(mode: str, runs: int, delay: float, details: Path | None) -> None:
    """Run, write one JSON line per run to `details`, and print the summary."""
    records = asyncio.run(collect(mode, runs, delay))
    if details is not None:
        details.write_text(
            "\n".join(json.dumps(asdict(record)) for record in records) + "\n", encoding="utf-8"
        )
    summary = {"mode": mode, "delay": delay, **summarize(records)}
    sys.stdout.write(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mode", choices=MODES, default="test")
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--delay", type=float, default=0.0)
    parser.add_argument("--details", type=Path, default=None)
    arguments = parser.parse_args()
    main(arguments.mode, arguments.runs, arguments.delay, arguments.details)
