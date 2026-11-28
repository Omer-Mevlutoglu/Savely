import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from scripts.spikes import collection_caption_probe as probe
from scripts.spikes.collection_caption_probe import HttpResponse

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "webhooks"
FAKE_TOKEN = "EAA-test-not-a-real-token"
CAPTION = "Beyaz pizza, Maslak'ta yeni açılan yerde 🍕\n#maslak"
CONVERSATION_ID = "aWdfZAGFAKECONVERSATION"
GRAPH_MESSAGE_ID = "aWdfZAGFAKEGRAPHMESSAGE"
# The collection fixture's webhook is at 1768481618664 ms (2026-01-15 12:53:38.664 UTC).
MATCHING_CREATED_TIME = "2026-01-15T12:53:37+0000"
FAR_CREATED_TIME = "2026-01-15T12:40:00+0000"


def load(name: str) -> object:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def write_webhook(folder: Path, name: str, body: object) -> Path:
    path = folder / name
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def send_share_with_caption(reel_video_id: str) -> object:
    body = load("instagram_reel_share.json")
    assert isinstance(body, dict)
    payload = body["entry"][0]["messaging"][0]["message"]["attachments"][0]["payload"]
    payload["title"] = CAPTION
    payload["reel_video_id"] = reel_video_id
    return body


class FakeGraph:
    """Answers like the Graph API for M1/M2 and a configurable answer for everything else."""

    def __init__(self, other: HttpResponse) -> None:
        self.other = other
        self.calls: list[tuple[str, Mapping[str, str], str]] = []

    def __call__(self, url: str, params: Mapping[str, str], token: str) -> HttpResponse:
        self.calls.append((url, params, token))
        if url.endswith("/conversations"):
            return HttpResponse(200, {"data": [{"id": CONVERSATION_ID, "updated_time": "x"}]})
        if url.endswith(f"/{CONVERSATION_ID}"):
            messages = [
                {"id": "other", "created_time": FAR_CREATED_TIME},
                {
                    "id": GRAPH_MESSAGE_ID,
                    "created_time": MATCHING_CREATED_TIME,
                    "is_unsupported": True,
                },
            ]
            return HttpResponse(200, {"messages": {"data": messages}, "id": CONVERSATION_ID})
        return self.other


def never_asked(prompt: str) -> str:
    raise AssertionError("a dry run must not ask for a token")


def test_collection_save_fixture_yields_asset_id_and_no_caption() -> None:
    sample = probe.parse_sample(load("instagram_collection_save_reel_with_caption.json"), "c")

    assert sample.attachment_type == "unsupported_type"
    assert sample.payload_keys == ("url",)
    assert sample.asset_id == "18000000000001101"
    assert sample.caption is None
    assert sample.media_id == "18000000000001101"


def test_send_share_fixture_yields_reel_video_id_and_caption() -> None:
    sample = probe.parse_sample(load("instagram_reel_share.json"), probe.SEND)

    assert sample.attachment_type == "ig_reel"
    assert sample.asset_id is None
    assert sample.reel_video_id == "18000000000000201"
    assert sample.caption


def test_text_message_is_rejected_with_a_clear_error() -> None:
    with pytest.raises(probe.ProbeError, match="not a message with an attachment"):
        probe.parse_sample(load("instagram_text_short.json"), "c")


def test_webhook_facts_report_asset_id_match_without_values() -> None:
    collection = probe.parse_sample(
        load("instagram_collection_save_reel_with_caption.json"), probe.COLLECTION
    )
    send = probe.parse_sample(send_share_with_caption("18000000000001101"), probe.SEND)

    lines = "\n".join(probe.describe_webhooks([collection, send]))

    assert "equals the Send share's `reel_video_id`: yes" in lines
    assert f"yes ({len(CAPTION)} chars)" in lines
    assert CAPTION not in lines
    assert "18000000000001101" not in lines


def test_plan_for_three_samples_fits_the_cap() -> None:
    collection = probe.parse_sample(
        load("instagram_collection_save_reel_with_caption.json"), probe.COLLECTION
    )
    own = probe.parse_sample(load("instagram_collection_save_reel_1.json"), probe.OWN_COLLECTION)

    plan = probe.plan_requests([collection, own], probe.DEFAULT_VERSIONS)

    assert [request.step for request in plan[:2]] == ["M1", "M2"]
    per_sample = ["M3", "M3", "M4", "M5", "G1", "G1", "G2", "G2"]
    assert [request.step for request in plan[2:]] == per_sample * 2
    assert len(plan) <= probe.MAX_REQUESTS


def test_message_match_picks_closest_within_tolerance() -> None:
    messages = [
        {"id": "far", "created_time": FAR_CREATED_TIME},
        {"id": "near", "created_time": MATCHING_CREATED_TIME},
    ]

    match = probe.match_message(messages, 1768481618664)

    assert match is not None
    assert match[0] == "near"
    assert match[1] == pytest.approx(1.664)


def test_message_outside_tolerance_is_not_matched() -> None:
    messages = [{"id": "far", "created_time": FAR_CREATED_TIME}]

    assert probe.match_message(messages, 1768481618664) is None


def test_summary_reports_lengths_and_reference_location_not_text() -> None:
    request = probe.PlannedRequest("G2", "collection", "v27.0", "/{asset_id}", "/1", {})
    body = {"id": "1", "caption": f"  {CAPTION}  ", "media_type": "VIDEO"}

    row = probe.summarize(request, HttpResponse(200, body), CAPTION)

    assert row.caption == f"yes ({len(CAPTION) + 4} chars)"
    assert row.reference == "found (exact) at `caption`"
    assert row.fields == "caption, id, media_type"
    assert CAPTION not in "|".join(probe.format_table([row]))


def test_summary_finds_caption_inside_a_longer_share_description() -> None:
    request = probe.PlannedRequest("M3", "collection", "v27.0", "/{m}", "/m", {})
    body = {"shares": {"data": [{"description": f"@creator {CAPTION}"}]}}

    row = probe.summarize(request, HttpResponse(200, body), CAPTION)

    assert row.reference == "found (inside) at `shares.data[0].description`"
    assert row.caption == "no"


def test_summary_of_graph_error_shows_code_subcode_and_type_only() -> None:
    request = probe.PlannedRequest("G1", "collection", "v27.0", "/{asset_id}", "/1", {})
    error = {
        "message": "Object with ID '1' does not exist",
        "type": "GraphMethodException",
        "code": 100,
        "error_subcode": 33,
    }

    row = probe.summarize(request, HttpResponse(400, {"error": error}), None)

    assert row.status == "400"
    assert row.error == "100/33 (GraphMethodException)"
    assert row.strings == "-"
    assert row.reference == "n/a"
    assert "does not exist" not in "|".join(probe.format_table([row]))


def test_dry_run_sends_nothing_and_prints_plan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    webhook = write_webhook(
        tmp_path, "c1.json", load("instagram_collection_save_reel_with_caption.json")
    )

    def no_network(url: str, params: Mapping[str, str], token: str) -> HttpResponse:
        raise AssertionError("a dry run must not send requests")

    status = probe.main(["--collection-webhook", str(webhook)], no_network, never_asked)

    output = capsys.readouterr().out
    assert status == 0
    assert "dry run, nothing sent" in output
    assert "`/{asset_id}?fields=id`" in output
    assert "18000000000001101" not in output


def test_live_run_sends_token_in_header_and_reports_recovered_caption(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    collection = write_webhook(
        tmp_path, "c1.json", load("instagram_collection_save_reel_with_caption.json")
    )
    send = write_webhook(tmp_path, "s1.json", send_share_with_caption("18000000000001101"))
    graph = FakeGraph(HttpResponse(200, {"id": "18000000000001101", "caption": CAPTION}))

    status = probe.main(
        ["--collection-webhook", str(collection), "--send-webhook", str(send), "--live"],
        graph,
        lambda prompt: f" {FAKE_TOKEN}\n",
    )

    output = capsys.readouterr().out
    assert status == 0
    assert len(graph.calls) == 10
    assert all(token == FAKE_TOKEN for _, _, token in graph.calls)
    assert all(
        FAKE_TOKEN not in url and FAKE_TOKEN not in str(params) for url, params, _ in graph.calls
    )
    assert graph.calls[2][0] == f"https://graph.facebook.com/v27.0/{GRAPH_MESSAGE_ID}"
    assert graph.calls[-1][0] == "https://graph.facebook.com/v21.0/18000000000001101"
    assert "collection: matched a Graph message 1.7 s from the webhook." in output
    assert "found (exact) at `caption`" in output
    assert FAKE_TOKEN not in output
    assert CAPTION not in output
    assert GRAPH_MESSAGE_ID not in output


def test_live_run_skips_message_steps_when_no_message_matches(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = load("instagram_collection_save_reel_with_caption.json")
    assert isinstance(body, dict)
    body["entry"][0]["messaging"][0]["timestamp"] = 1768400000000
    collection = write_webhook(tmp_path, "c1.json", body)
    graph = FakeGraph(HttpResponse(400, {"error": {"code": 100, "error_subcode": 33}}))

    status = probe.main(
        ["--collection-webhook", str(collection), "--live"], graph, lambda prompt: FAKE_TOKEN
    )

    output = capsys.readouterr().out
    assert status == 0
    assert [call[0].rsplit("/", 1)[-1] for call in graph.calls[2:]] == ["18000000000001101"] * 4
    assert "no message in M2 within 10 s" in output


def test_raw_bodies_are_kept_with_the_token_redacted(tmp_path: Path) -> None:
    collection = write_webhook(
        tmp_path, "c1.json", load("instagram_collection_save_reel_with_caption.json")
    )
    raw_dir = tmp_path / "raw"
    echo = HttpResponse(200, {"paging": {"next": f"https://x/?access_token={FAKE_TOKEN}"}})

    status = probe.main(
        ["--collection-webhook", str(collection), "--live", "--raw-dir", str(raw_dir)],
        FakeGraph(echo),
        lambda prompt: FAKE_TOKEN,
    )

    files = sorted(raw_dir.iterdir())
    assert status == 0
    assert files
    assert all(FAKE_TOKEN not in path.read_text(encoding="utf-8") for path in files)


def test_files_inside_a_git_tree_are_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".git").write_text("gitdir: elsewhere", encoding="utf-8")
    webhook = write_webhook(
        tmp_path, "c1.json", load("instagram_collection_save_reel_with_caption.json")
    )

    status = probe.main(
        ["--collection-webhook", str(webhook)], FakeGraph(HttpResponse(200, {})), never_asked
    )

    assert status == 2
    assert "outside every Git repository" in capsys.readouterr().err


def test_empty_token_stops_before_any_request(tmp_path: Path) -> None:
    webhook = write_webhook(
        tmp_path, "c1.json", load("instagram_collection_save_reel_with_caption.json")
    )
    graph = FakeGraph(HttpResponse(200, {}))

    status = probe.main(["--collection-webhook", str(webhook), "--live"], graph, lambda p: "  ")

    assert status == 2
    assert graph.calls == []


def test_request_cap_is_enforced() -> None:
    run = probe.LiveRun(
        "https://graph.facebook.com", FAKE_TOKEN, FakeGraph(HttpResponse(200, {})), None, None
    )
    request = probe.PlannedRequest("G1", "c", "v27.0", "/{asset_id}", "/1", {})
    for _ in range(probe.MAX_REQUESTS):
        run.send(request)

    with pytest.raises(probe.ProbeError, match="request cap"):
        run.send(request)


@pytest.mark.parametrize("text", ["27.0", "v27", "v27.0,latest", ""])
def test_malformed_versions_are_refused(text: str) -> None:
    with pytest.raises(probe.ProbeError):
        probe.parse_versions(text)
