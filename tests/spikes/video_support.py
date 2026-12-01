"""Synthetic cases, a fake media reader and a fake OpenRouter for the SAV-61 spike tests."""

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

FIXTURE = (
    Path(__file__).parents[1] / "fixtures/openrouter/video_models/chat_completion_video_place.json"
)
VIDEO_SECONDS = 20.0
SHEET_BYTES = b"synthetic frame grid"
PRIVATE_CAPTION = "a private caption that must never reach a log line"
REPLY_COST = 0.0013885

PLACE_ANSWER: dict[str, object] = {
    "summary": "A café with a flat white, its name on the sign.",
    "category": "specialty coffee shop",
    "tags": ["flat white"],
    "entities": [{"name": "Example Roasters", "area_hint": "Kadıköy", "cuisine": "coffee"}],
}


def case_line(
    media_path: Path,
    *,
    case_id: str = "cafe-sign-only",
    type_name: str = "place",
    name: object = ("Example Roasters",),
    area: object = ("Kadıköy",),
    category: object = ("cafe", "coffee shop"),
    caption: str | None = PRIVATE_CAPTION,
) -> dict[str, object]:
    """Return one case as a JSON object, with lists for its accepted wordings."""
    return {
        "id": case_id,
        "media_path": str(media_path),
        "caption": caption,
        "transcript": None,
        "collection": "Food",
        "expected": {
            "type": type_name,
            "category": list(category) if isinstance(category, tuple) else category,
            "name": list(name) if isinstance(name, tuple) else name,
            "area": list(area) if isinstance(area, tuple) else area,
            "notes": "synthetic",
        },
    }


def write_cases(folder: Path, lines: list[dict[str, object]]) -> Path:
    """Write the cases file into `folder` and return its path."""
    path = folder / "cases.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    return path


def write_media(folder: Path, name: str = "cafe.mp4", data: bytes = b"synthetic video") -> Path:
    """Write a synthetic media file and return its path."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(data)
    return path


class FakeMediaReader:
    """Reports a fixed length and returns a synthetic frame grid, recording every call."""

    def __init__(self, duration_seconds: float | None = VIDEO_SECONDS) -> None:
        """Create the fake with the length it reports for every video."""
        self.duration = duration_seconds
        self.probed: list[Path] = []
        self.sheets: list[tuple[Path, float]] = []

    async def duration_seconds(self, source: Path) -> float | None:
        """Record the probe and return the fixed length."""
        self.probed.append(source)
        return self.duration

    async def contact_sheet(self, source: Path, duration_seconds: float) -> bytes:
        """Record the request and return a synthetic JPEG."""
        self.sheets.append((source, duration_seconds))
        return SHEET_BYTES


Answer = Callable[[httpx.Request, dict[str, Any]], httpx.Response]


def fixture_reply(content: object = None, *, cost: object = REPLY_COST) -> httpx.Response:
    """Return the recorded reply, with another answer or charge if given."""
    body = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if content is not None:
        body["choices"][0]["message"]["content"] = (
            content if isinstance(content, str) else json.dumps(content)
        )
    body["usage"]["cost"] = cost
    return httpx.Response(200, json=body)


class FakeOpenRouter:
    """Answers chat completions from the fixture, and keeps every request it saw."""

    def __init__(self, answer: Answer | None = None) -> None:
        """Create the fake; `answer` replaces the fixture reply for every request."""
        self.answer = answer
        self.requests: list[httpx.Request] = []
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Record the request and answer it."""
        self.requests.append(request)
        body = json.loads(request.content)
        self.bodies.append(body)
        if self.answer is not None:
            return self.answer(request, body)
        return fixture_reply(copy.deepcopy(PLACE_ANSWER))

    def transport(self) -> httpx.MockTransport:
        """Return an httpx transport that sends every request here."""
        return httpx.MockTransport(self)

    def bodies_for(self, model_id: str) -> list[dict[str, Any]]:
        """Return the request bodies sent to one model."""
        return [body for body in self.bodies if body["model"] == model_id]
