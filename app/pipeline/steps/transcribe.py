"""Step 3, speech-to-text: routed by the audio track and the transcript, never by a model's opinion.

The owner's rule (SAV-7, decision record 0008, `docs/ARCHITECTURE.md` §3.3):

- No media, or media with no audio track: no speech, and speech-to-text is skipped.
- An audio track: speech-to-text always runs, through the default model with
  the fallback model on an error or an empty answer (`FallbackTranscriber`).
  A caption that already names the thing does not skip it, and no model's
  "has speech" answer is asked for or used.
- The final transcript is **near-empty** when it has fewer letters and digits
  than `TRANSCRIPT_MIN_SPEECH_CHARACTERS` (see `count_speech_characters`). An
  empty or near-empty transcript means no speech.
- A failure is not silence. When no model produced a transcript, or the
  default model heard nothing and the fallback then failed, the result is
  `FAILED`, never `NO_SPEECH`. The indexer records the step as failed and
  saves the item without a transcript (SAV-47).
- Out of credits is not a failed transcription: `ModelCreditsError` is raised,
  and the indexer stops the whole save.
"""

import asyncio
import tempfile
import unicodedata
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Final

from app.models.base import Audio, Transcriber, Transcript, TranscriptionAttempt
from app.models.errors import ModelCreditsError, ModelError, TranscriptionFailedError
from app.pipeline.costs import CallCosts
from app.pipeline.media.storage import MediaStore
from app.pipeline.media.tools import AUDIO_FORMAT, MediaTools
from app.pipeline.steps.fetch import StoredMedia

# Unicode general categories that count as speech: letters (L), digits and
# other numbers (N), and the marks that combine with letters (M), which many
# scripts need to write a syllable. Punctuation, symbols and spaces don't count.
_SPEECH_CATEGORY_CLASSES: Final = frozenset({"L", "N", "M"})
_VIDEO_FILE_NAME: Final = "video.mp4"
_ERROR_OUTCOME: Final = "error"
_INCOMPLETE_TRANSCRIPTION: Final = "the default model found no words and the fallback failed"


class SpeechOutcome(StrEnum):
    """How the step decided whether the item has speech."""

    NO_MEDIA = "no_media"
    NO_AUDIO_TRACK = "no_audio_track"
    NO_SPEECH = "no_speech"
    SPEECH = "speech"
    FAILED = "failed"


def count_speech_characters(text: str) -> int:
    """Count the characters of a transcript that carry speech, in any script.

    Letters, digits and combining marks count; spaces, punctuation and symbols
    such as "♪" don't. Words are not counted, because many languages don't
    separate words with spaces.

    Args:
        text: The transcript.

    Returns:
        How many of its characters are letters, digits or combining marks.
    """
    return sum(
        1 for character in text if unicodedata.category(character)[0] in _SPEECH_CATEGORY_CLASSES
    )


@dataclass(frozen=True)
class SpeechResult:
    """What speech-to-text found.

    Attributes:
        outcome: How the decision was made.
        transcript: The final transcript when speech-to-text ran and succeeded;
            `None` when skipped or failed.
        costs: The charges of the speech-to-text calls.
        error: What went wrong when the outcome is `FAILED`, without content.
        failed_attempts: Every model that was asked, when the outcome is `FAILED`.
    """

    outcome: SpeechOutcome
    transcript: Transcript | None = field(default=None, repr=False)
    costs: CallCosts = field(default_factory=CallCosts)
    error: str | None = None
    failed_attempts: tuple[TranscriptionAttempt, ...] = ()

    @property
    def failed(self) -> bool:
        """Return whether speech-to-text ran and failed, as opposed to finding no speech."""
        return self.outcome is SpeechOutcome.FAILED

    @property
    def has_speech(self) -> bool:
        """Return whether the item has speech."""
        return self.outcome is SpeechOutcome.SPEECH

    @property
    def speech_text(self) -> str | None:
        """Return the transcript to store on the item, or `None` without speech."""
        if not self.has_speech or self.transcript is None:
            return None
        return self.transcript.text.strip()

    def to_output(self) -> dict[str, object]:
        """Return the step's output for `enrichment_run.output`.

        The transcript's text is stored on the saved item, not here. Language
        and timestamps are kept; `None` means the answering model did not
        return them.

        Returns:
            A JSON object.
        """
        transcript = self.transcript
        attempts = transcript.attempts if transcript else self.failed_attempts
        return {
            "outcome": self.outcome,
            "has_speech": self.has_speech,
            "model": transcript.model if transcript else None,
            "language": transcript.language if transcript else None,
            "duration_seconds": transcript.duration_seconds if transcript else None,
            "segments": _segments(transcript),
            "words": _words(transcript),
            "attempts": [
                {"model": attempt.model, "outcome": attempt.outcome, "error": attempt.error}
                for attempt in attempts
            ],
            "costs": self.costs.to_output(),
        }


class SpeechToText:
    """Decides whether an item has speech, and transcribes it when it has an audio track."""

    def __init__(
        self,
        transcriber: Transcriber,
        tools: MediaTools,
        store: MediaStore,
        *,
        min_speech_characters: int,
    ) -> None:
        """Create the step.

        Args:
            transcriber: Speech-to-text with its fallback.
            tools: ffmpeg, to take the audio out of the stored video.
            store: Where the video is kept.
            min_speech_characters: The near-empty rule's threshold.
        """
        self._transcriber = transcriber
        self._tools = tools
        self._store = store
        self._min_speech_characters = min_speech_characters

    async def transcribe(self, media: StoredMedia) -> SpeechResult:
        """Transcribe an item's audio track, if it has one.

        Args:
            media: What the fetch step kept.

        Returns:
            Whether the item has speech, with the transcript when one was made.
            `FAILED` when every model the transcriber asked failed, or the
            default model heard nothing and the fallback failed.

        Raises:
            ModelCreditsError: If a model answered that the account is out of credits.
            MediaToolError: If the audio could not be taken out of the video.
            MediaNotFoundError: If the stored video is gone.
        """
        if media.kind is None or media.media_key is None:
            return SpeechResult(outcome=SpeechOutcome.NO_MEDIA)
        if not media.has_audio:
            return SpeechResult(outcome=SpeechOutcome.NO_AUDIO_TRACK)
        audio = await self._audio_of(media.media_key)
        try:
            transcript = await self._transcriber.transcribe(Audio(data=audio, format=AUDIO_FORMAT))
        except ModelCreditsError:
            raise
        except ModelError as error:
            return _failed_transcription(error)
        costs = _transcription_costs(transcript)
        last_attempt = transcript.attempts[-1] if transcript.attempts else None
        if last_attempt is not None and last_attempt.outcome == _ERROR_OUTCOME:
            return SpeechResult(
                outcome=SpeechOutcome.FAILED,
                costs=costs,
                error=f"{_INCOMPLETE_TRANSCRIPTION}: {last_attempt.model} ({last_attempt.error})",
                failed_attempts=transcript.attempts,
            )
        speech = count_speech_characters(transcript.text) >= self._min_speech_characters
        outcome = SpeechOutcome.SPEECH if speech else SpeechOutcome.NO_SPEECH
        return SpeechResult(outcome=outcome, transcript=transcript, costs=costs)

    async def _audio_of(self, media_key: str) -> bytes:
        video = await self._store.get(media_key)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / _VIDEO_FILE_NAME
            await asyncio.to_thread(path.write_bytes, video)
            return await self._tools.extract_audio(path)


def _failed_transcription(error: ModelError) -> SpeechResult:
    # A transcriber with a fallback lists every model it asked. Any other
    # transcriber asked one model, the one the error names.
    attempts = (
        error.attempts
        if isinstance(error, TranscriptionFailedError)
        else (TranscriptionAttempt(model=error.model, outcome="error", error=type(error).__name__),)
    )
    # No model answered, so no call reported a charge.
    calls = len(attempts)
    return SpeechResult(
        outcome=SpeechOutcome.FAILED,
        costs=CallCosts(cost_usd=0.0, calls=calls, unpriced_calls=calls),
        # Model errors are written to carry no content (`app.models.errors`).
        error=f"{type(error).__name__}: {error}",
        failed_attempts=attempts,
    )


def _transcription_costs(transcript: Transcript) -> CallCosts:
    # The transcript reports the charge of the model whose answer it is. A
    # model asked before it (the default, when the fallback answered) reported
    # its charge to nobody, so that call is counted as unpriced.
    calls = max(len(transcript.attempts), 1)
    priced = 0 if transcript.cost_usd is None else 1
    return CallCosts(
        cost_usd=transcript.cost_usd or 0.0, calls=calls, unpriced_calls=calls - priced
    )


def _segments(transcript: Transcript | None) -> list[dict[str, object]] | None:
    if transcript is None or transcript.segments is None:
        return None
    return [
        {
            "start_seconds": segment.start_seconds,
            "end_seconds": segment.end_seconds,
            "text": segment.text,
        }
        for segment in transcript.segments
    ]


def _words(transcript: Transcript | None) -> list[dict[str, object]] | None:
    if transcript is None or transcript.words is None:
        return None
    return [
        {"start_seconds": word.start_seconds, "end_seconds": word.end_seconds, "word": word.word}
        for word in transcript.words
    ]
