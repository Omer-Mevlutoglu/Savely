"""Reads each case's media once, before any request, and builds frame grids for image-only models.

Every model sees the same bytes in every run: the stored file as it is, or, for
a model that takes no video, one JPEG grid of `FRAMES_PER_VIDEO` frames.
Production's escalation sends exactly one media part, so the frames travel as
one picture (`CONTACT_SHEET_COLUMNS` x `CONTACT_SHEET_ROWS`, left to right, top
to bottom).

**Where the frames come from.** The video is cut into `FRAMES_PER_VIDEO` equal
stretches of length S, and the first frame at or after the middle of each,
(i + 1/2) x S, is taken. One ffmpeg run opens the video once per frame, each
time with an exact seek (`-ss` before `-i`, which decodes up to that point and
drops the frames before it), keeps the first frame of each (`trim=end_frame=1`),
and joins them into the grid (`concat`, then `tile`). The rule depends only on
the video's length, so the grid is the same for every run and every case is
sampled the same way. `tests/spikes/test_video_frame_grid_ffmpeg.py` checks it
with real ffmpeg.

The length comes from ffprobe through the pipeline's `FfmpegMediaTools`.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from app.pipeline.media.tools import FfmpegMediaTools, MediaToolError
from app.pipeline.steps.fetch import MediaKind as StoredMediaKind
from scripts.spikes.video_models.cases import MediaKind, VideoCase
from scripts.spikes.video_models.settings import (
    CONTACT_SHEET_COLUMNS,
    CONTACT_SHEET_ROWS,
    FRAME_HEIGHT_PIXELS,
    FRAMES_PER_VIDEO,
    MediaInput,
)

logger = logging.getLogger(__name__)

_SECONDS_DECIMALS = 6
_FFMPEG_QUIET = ("-nostdin", "-hide_banner", "-loglevel", "error")
_ONE_JPEG_TO_STDOUT = ("-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "pipe:1")
_FRAME_LABEL = "frame"
_GRID_LABEL = "grid"


class MediaPreparationError(RuntimeError):
    """A case's media could not be read, measured or sampled."""


class MediaReader(Protocol):
    """Measures a video and builds its frame grid."""

    async def duration_seconds(self, source: Path) -> float | None:
        """Return a video's length; `None` if it cannot be told.

        Raises:
            MediaPreparationError: If the file cannot be probed.
        """
        ...

    async def contact_sheet(self, source: Path, duration_seconds: float) -> bytes:
        """Return the grid of the video's frames as one JPEG.

        Raises:
            MediaPreparationError: If the grid cannot be made.
        """
        ...


@dataclass(frozen=True)
class StoredFile:
    """One file as the fetch step would have stored it.

    Attributes:
        kind: Video (MP4) or image (JPEG), as the pipeline names them.
        data: The file's bytes.
    """

    kind: StoredMediaKind
    data: bytes = field(repr=False)


@dataclass(frozen=True)
class PreparedMedia:
    """What the models are shown for one case.

    Attributes:
        case_id: The case.
        kind: Video or image.
        original: The stored file as it is.
        contact_sheet: The frame grid of a video; `None` for an image.
        duration_seconds: The video's length; `None` for an image.
    """

    case_id: str
    kind: MediaKind
    original: StoredFile
    contact_sheet: StoredFile | None
    duration_seconds: float | None

    def file_for(self, media_input: MediaInput) -> StoredFile:
        """Return the file a model with this kind of input is shown.

        Args:
            media_input: Whether the model takes the video or the grid.

        Returns:
            The grid for an image-only model and a video; otherwise the file itself.
        """
        if media_input is MediaInput.CONTACT_SHEET and self.contact_sheet is not None:
            return self.contact_sheet
        return self.original


class FfmpegMediaReader(MediaReader):
    """`MediaReader` on ffprobe (through the pipeline's tools) and ffmpeg."""

    def __init__(
        self,
        *,
        ffmpeg_path: str,
        ffprobe_path: str,
        timeout_seconds: float,
        stop_timeout_seconds: float,
    ) -> None:
        """Create the reader.

        Args:
            ffmpeg_path: The `ffmpeg` program, a name on `PATH` or a path.
            ffprobe_path: The `ffprobe` program.
            timeout_seconds: Time limit of one program run.
            stop_timeout_seconds: How long a stopped probe waits for ffprobe to exit.
        """
        self._ffmpeg_path = ffmpeg_path
        self._timeout_seconds = timeout_seconds
        self._tools = FfmpegMediaTools(
            ffmpeg_path=ffmpeg_path,
            ffprobe_path=ffprobe_path,
            timeout_seconds=timeout_seconds,
            stop_timeout_seconds=stop_timeout_seconds,
        )

    async def duration_seconds(self, source: Path) -> float | None:
        """Return a video's length as ffprobe reports it.

        Args:
            source: The video.

        Returns:
            Its length; `None` if ffprobe reports none.

        Raises:
            MediaPreparationError: If ffprobe fails.
        """
        try:
            probe = await self._tools.probe(source)
        except MediaToolError as error:
            raise MediaPreparationError(f"ffprobe failed: {error}") from error
        return probe.duration_seconds

    async def contact_sheet(self, source: Path, duration_seconds: float) -> bytes:
        """Return the grid of the video's frames as one JPEG, each frame no taller than 480 px.

        Args:
            source: The video.
            duration_seconds: Its length, above zero.

        Returns:
            The JPEG's bytes.

        Raises:
            MediaPreparationError: If ffmpeg cannot start, fails, times out or writes nothing.
        """
        inputs = [
            argument
            for at_seconds in frame_times(duration_seconds)
            for argument in ("-ss", f"{at_seconds:.{_SECONDS_DECIMALS}f}", "-i", str(source))
        ]
        return await self._run_ffmpeg(
            (
                *_FFMPEG_QUIET,
                *inputs,
                "-filter_complex",
                _grid_filter(),
                "-map",
                f"[{_GRID_LABEL}]",
                *_ONE_JPEG_TO_STDOUT,
            )
        )

    async def _run_ffmpeg(self, arguments: Sequence[str]) -> bytes:
        try:
            process = await asyncio.create_subprocess_exec(
                self._ffmpeg_path,
                *arguments,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as error:
            raise MediaPreparationError("ffmpeg could not be started") from error
        try:
            output, _ = await asyncio.wait_for(process.communicate(), self._timeout_seconds)
        except TimeoutError:
            _kill(process)
            await process.wait()
            raise MediaPreparationError("ffmpeg took too long to make the frame grid") from None
        except asyncio.CancelledError:
            # The run is being stopped: end ffmpeg too, without waiting for it.
            _kill(process)
            raise
        if process.returncode != 0 or not output:
            raise MediaPreparationError(
                f"ffmpeg made no frame grid (exit code {process.returncode})"
            )
        return output


def frame_times(duration_seconds: float) -> tuple[float, ...]:
    """Return where the grid's frames are taken: the middle of each equal stretch.

    Args:
        duration_seconds: The video's length, above zero.

    Returns:
        `FRAMES_PER_VIDEO` points in seconds, in order.
    """
    stretch = duration_seconds / FRAMES_PER_VIDEO
    return tuple(stretch * (index + 0.5) for index in range(FRAMES_PER_VIDEO))


def _grid_filter() -> str:
    # Each input is one seek; its first frame is the one at the midpoint.
    frames = ";".join(
        f"[{index}:v]trim=end_frame=1,setpts=PTS-STARTPTS,"
        f"scale=-2:'min({FRAME_HEIGHT_PIXELS},ih)'[{_FRAME_LABEL}{index}]"
        for index in range(FRAMES_PER_VIDEO)
    )
    joined = "".join(f"[{_FRAME_LABEL}{index}]" for index in range(FRAMES_PER_VIDEO))
    return (
        f"{frames};{joined}concat=n={FRAMES_PER_VIDEO}:v=1:a=0,"
        f"tile={CONTACT_SHEET_COLUMNS}x{CONTACT_SHEET_ROWS}[{_GRID_LABEL}]"
    )


def _kill(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        process.kill()


async def prepare_media(
    cases: Sequence[VideoCase], reader: MediaReader
) -> tuple[PreparedMedia, ...]:
    """Read every case's media and build the frame grid of every video, one case at a time.

    Args:
        cases: The cases.
        reader: Measures videos and builds grids.

    Returns:
        One entry per case, in the same order.

    Raises:
        MediaPreparationError: If a file cannot be read, a video's length is
            unknown, or its grid cannot be made. The message names the case.
    """
    prepared = []
    for case in cases:
        try:
            prepared.append(await _prepare(case, reader))
        except MediaPreparationError as error:
            raise MediaPreparationError(f"case {case.id}: {error}") from error
    return tuple(prepared)


async def _prepare(case: VideoCase, reader: MediaReader) -> PreparedMedia:
    try:
        data = await asyncio.to_thread(case.media_path.read_bytes)
    except OSError as error:
        raise MediaPreparationError("the media file cannot be read") from error
    if case.media_kind is MediaKind.IMAGE:
        return PreparedMedia(
            case_id=case.id,
            kind=MediaKind.IMAGE,
            original=StoredFile(StoredMediaKind.IMAGE, data),
            contact_sheet=None,
            duration_seconds=None,
        )
    duration_seconds = await reader.duration_seconds(case.media_path)
    if duration_seconds is None or duration_seconds <= 0:
        raise MediaPreparationError("the video's length is unknown")
    sheet = await reader.contact_sheet(case.media_path, duration_seconds)
    logger.info(
        "case_media_prepared", extra={"case": case.id, "duration_seconds": duration_seconds}
    )
    return PreparedMedia(
        case_id=case.id,
        kind=MediaKind.VIDEO,
        original=StoredFile(StoredMediaKind.VIDEO, data),
        contact_sheet=StoredFile(StoredMediaKind.IMAGE, sheet),
        duration_seconds=duration_seconds,
    )
