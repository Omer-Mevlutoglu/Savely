import stat
from pathlib import Path

import pytest

from app.pipeline.steps.fetch import MediaKind as StoredMediaKind
from scripts.spikes.video_models.cases import VideoCase
from scripts.spikes.video_models.media import (
    FfmpegMediaReader,
    MediaPreparationError,
    StoredFile,
    frame_times,
    prepare_media,
)
from scripts.spikes.video_models.settings import MediaInput
from tests.spikes.video_support import (
    SHEET_BYTES,
    VIDEO_SECONDS,
    FakeMediaReader,
    case_line,
    write_media,
)


def media_case(tmp_path: Path, name: str = "cafe.mp4", case_id: str = "cafe") -> VideoCase:
    return VideoCase.model_validate(
        case_line(write_media(tmp_path / "media", name), case_id=case_id)
    )


async def test_a_video_is_kept_whole_and_gets_one_frame_grid(tmp_path: Path) -> None:
    reader = FakeMediaReader()
    case = media_case(tmp_path)

    (prepared,) = await prepare_media([case], reader)

    assert reader.sheets == [(case.media_path, VIDEO_SECONDS)]
    assert prepared.file_for(MediaInput.VIDEO) == StoredFile(
        StoredMediaKind.VIDEO, b"synthetic video"
    )
    assert prepared.file_for(MediaInput.CONTACT_SHEET) == StoredFile(
        StoredMediaKind.IMAGE, SHEET_BYTES
    )
    assert prepared.duration_seconds == VIDEO_SECONDS


async def test_an_image_is_shown_as_it_is_to_every_model(tmp_path: Path) -> None:
    reader = FakeMediaReader()

    (prepared,) = await prepare_media([media_case(tmp_path, "poster.jpg")], reader)

    assert reader.probed == []
    assert reader.sheets == []
    image = StoredFile(StoredMediaKind.IMAGE, b"synthetic video")
    assert prepared.file_for(MediaInput.VIDEO) == image
    assert prepared.file_for(MediaInput.CONTACT_SHEET) == image


async def test_a_video_of_unknown_length_is_refused_with_its_case(tmp_path: Path) -> None:
    with pytest.raises(MediaPreparationError, match="case cafe: the video's length is unknown"):
        await prepare_media([media_case(tmp_path)], FakeMediaReader(duration_seconds=None))


def fake_program(folder: Path, script: str) -> str:
    path = folder / "fake-ffmpeg"
    path.write_text("#!/bin/sh\n" + script + "\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def reader_for(program: str, timeout_seconds: float = 5.0) -> FfmpegMediaReader:
    return FfmpegMediaReader(
        ffmpeg_path=program,
        ffprobe_path=program,
        timeout_seconds=timeout_seconds,
        stop_timeout_seconds=1.0,
    )


async def test_each_grid_frame_is_an_exact_seek_to_a_stretch_middle(tmp_path: Path) -> None:
    # Prints the arguments ffmpeg was given, one per line.
    program = fake_program(tmp_path, 'for argument in "$@"; do echo "$argument"; done')
    source = tmp_path / "cafe.mp4"

    output = await reader_for(program).contact_sheet(source, 16.0)

    arguments = output.decode().splitlines()
    seeks = [arguments[index + 1] for index, value in enumerate(arguments) if value == "-ss"]
    assert seeks == [f"{second:.6f}" for second in (1, 3, 5, 7, 9, 11, 13, 15)]
    assert [arguments[index + 1] for index, value in enumerate(arguments) if value == "-i"] == [
        str(source)
    ] * 8
    graph = arguments[arguments.index("-filter_complex") + 1]
    assert graph.count("trim=end_frame=1") == 8
    assert graph.endswith("concat=n=8:v=1:a=0,tile=4x2[grid]")
    assert arguments[-9:] == [
        "-map",
        "[grid]",
        "-frames:v",
        "1",
        "-f",
        "image2pipe",
        "-c:v",
        "mjpeg",
        "pipe:1",
    ]


def test_frames_are_taken_at_the_middle_of_equal_stretches() -> None:
    assert frame_times(16.0) == (1.0, 3.0, 5.0, 7.0, 9.0, 11.0, 13.0, 15.0)


async def test_the_same_video_always_gets_the_same_command(tmp_path: Path) -> None:
    program = fake_program(tmp_path, 'echo "$@"')
    reader = reader_for(program)

    first = await reader.contact_sheet(tmp_path / "cafe.mp4", 23.5)
    second = await reader.contact_sheet(tmp_path / "cafe.mp4", 23.5)

    assert first == second


@pytest.mark.parametrize(
    ("script", "timeout_seconds", "problem"),
    [
        ("exit 1", 5.0, "exit code 1"),
        ("exit 0", 5.0, "exit code 0"),
        ("exec sleep 5", 0.2, "too long"),
    ],
)
async def test_ffmpeg_that_fails_writes_nothing_or_hangs_is_an_error(
    tmp_path: Path, script: str, timeout_seconds: float, problem: str
) -> None:
    program = fake_program(tmp_path, script)

    with pytest.raises(MediaPreparationError, match=problem):
        await reader_for(program, timeout_seconds).contact_sheet(tmp_path / "cafe.mp4", 8.0)


async def test_a_missing_ffmpeg_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(MediaPreparationError, match="could not be started"):
        await reader_for(str(tmp_path / "no-such-program")).contact_sheet(
            tmp_path / "cafe.mp4", 8.0
        )
