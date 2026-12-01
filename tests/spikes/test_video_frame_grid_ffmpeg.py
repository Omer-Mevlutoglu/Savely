"""The frame grid, made by real ffmpeg from an invented video whose brightness tells the time.

Each frame of the clock video is one flat grey whose brightness grows with its
timestamp. Decoding the video gives a table from brightness to time; decoding
each tile of the grid and looking its brightness up gives the moment the tile
shows. A grid of the middle of 8 equal stretches of a 16-second video must show
about 1, 3, ..., 15 seconds.

Skipped without ffmpeg, as the pipeline's own ffmpeg tests are. CI installs
ffmpeg and fails on skipped tests.
"""

import asyncio
import shutil
import statistics
from pathlib import Path

import pytest

from scripts.spikes.video_models.media import FfmpegMediaReader
from scripts.spikes.video_models.settings import (
    CONTACT_SHEET_COLUMNS,
    CONTACT_SHEET_ROWS,
    FRAMES_PER_VIDEO,
)

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
needs_ffmpeg = pytest.mark.skipif(
    FFMPEG is None or FFPROBE is None,
    reason="ffmpeg and ffprobe are not installed, so the tests that run them are skipped",
)

SIDE_PIXELS = 64
FRAMES_PER_SECOND = 24
VIDEO_SECONDS = 16
# Luma 20 at 0 s, rising 13 levels a second: inside video range for the whole clip.
BRIGHTNESS = "20+T*13"
# A tile's edges blur into its neighbours in the JPEG, so only its middle is read.
TILE_MARGIN_PIXELS = 12
# Half a second either side: a frame taken at the end of a stretch is a second off.
TOLERANCE_SECONDS = 0.5


async def ffmpeg(*arguments: str) -> bytes:
    assert FFMPEG is not None
    process = await asyncio.create_subprocess_exec(
        FFMPEG,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        *arguments,
        stdout=asyncio.subprocess.PIPE,
    )
    output, _ = await process.communicate()
    assert process.returncode == 0
    return output


async def make_clock_video(path: Path) -> None:
    await ffmpeg(
        "-f",
        "lavfi",
        "-i",
        f"color=c=black:s={SIDE_PIXELS}x{SIDE_PIXELS}:r={FRAMES_PER_SECOND}:d={VIDEO_SECONDS}",
        "-vf",
        f"geq=lum='{BRIGHTNESS}':cb=128:cr=128",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(path),
    )


async def grey_pixels(source: Path) -> bytes:
    return await ffmpeg("-i", str(source), "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1")


def frame_brightness(pixels: bytes) -> list[float]:
    """Return the mean grey of every frame of the decoded clock video, in order."""
    size = SIDE_PIXELS * SIDE_PIXELS
    return [statistics.fmean(pixels[start : start + size]) for start in range(0, len(pixels), size)]


def tile_brightness(pixels: bytes) -> list[float]:
    """Return the mean grey of the middle of each grid tile, left to right, top to bottom."""
    width = SIDE_PIXELS * CONTACT_SHEET_COLUMNS
    means = []
    for row in range(CONTACT_SHEET_ROWS):
        for column in range(CONTACT_SHEET_COLUMNS):
            values = [
                pixels[y * width + x]
                for y in range(
                    row * SIDE_PIXELS + TILE_MARGIN_PIXELS,
                    (row + 1) * SIDE_PIXELS - TILE_MARGIN_PIXELS,
                )
                for x in range(
                    column * SIDE_PIXELS + TILE_MARGIN_PIXELS,
                    (column + 1) * SIDE_PIXELS - TILE_MARGIN_PIXELS,
                )
            ]
            means.append(statistics.fmean(values))
    return means


def time_of(brightness: float, by_frame: list[float]) -> float:
    """Return the timestamp of the video frame whose grey is nearest."""
    nearest = min(range(len(by_frame)), key=lambda index: abs(by_frame[index] - brightness))
    return nearest / FRAMES_PER_SECOND


@needs_ffmpeg
async def test_the_grid_shows_the_middle_of_each_stretch(tmp_path: Path) -> None:
    assert FFMPEG is not None and FFPROBE is not None
    video = tmp_path / "clock.mp4"
    await make_clock_video(video)
    reader = FfmpegMediaReader(
        ffmpeg_path=FFMPEG, ffprobe_path=FFPROBE, timeout_seconds=60, stop_timeout_seconds=5
    )

    duration = await reader.duration_seconds(video)
    assert duration is not None
    grid = tmp_path / "grid.jpg"
    grid.write_bytes(await reader.contact_sheet(video, duration))
    by_frame = frame_brightness(await grey_pixels(video))
    shown = [time_of(value, by_frame) for value in tile_brightness(await grey_pixels(grid))]

    stretch = VIDEO_SECONDS / FRAMES_PER_VIDEO
    midpoints = [stretch * (index + 0.5) for index in range(FRAMES_PER_VIDEO)]
    assert duration == pytest.approx(VIDEO_SECONDS, abs=0.1)
    assert len(by_frame) == VIDEO_SECONDS * FRAMES_PER_SECOND
    assert shown == pytest.approx(midpoints, abs=TOLERANCE_SECONDS)
