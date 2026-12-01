"""A note about one save quotes its reel, and falls back to a plain message once (SAV-41).

The Send API is a scripted mock answering with the synthetic payloads in
`tests/fixtures/send_api/`. A recorded request counts as delivered.
"""

import httpx
import pytest

from app.agent.replies.messenger import (
    MessengerDeliveryUnknownError,
    MessengerRateLimitError,
    MessengerRequestError,
    OutgoingMessage,
    SendStatus,
)
from app.agent.replies.quoting import QuoteOutcome, send_quoting
from tests.agent.support import (
    MAX_ATTEMPTS,
    NOW,
    RECIPIENT_ID,
    SAVED_MESSAGE_ID,
    build_messenger,
    json_response,
    rate_limited,
    sent,
)

NOTE = "Saved as car review"


def refused() -> httpx.Response:
    """Meta's answer to a `reply_to.mid` it won't quote, e.g. a deleted message (record 0004)."""
    return json_response("synthetic_error_invalid_parameter.json", 400)


def quoting(message_id: str | None = SAVED_MESSAGE_ID) -> OutgoingMessage:
    return OutgoingMessage(NOTE, reply_to_message_id=message_id)


def replied_to(bodies: list[object]) -> list[str | None]:
    return [body.get("reply_to", {}).get("mid") for body in bodies]  # type: ignore[attr-defined]


def texts(bodies: list[object]) -> list[str]:
    return [body["message"]["text"] for body in bodies]  # type: ignore[index]


async def test_the_note_replies_to_the_message_the_item_was_saved_with() -> None:
    under_test = build_messenger([sent()])

    quoted = await send_quoting(under_test.messenger, RECIPIENT_ID, quoting(), NOW)

    assert quoted.quote is QuoteOutcome.QUOTED
    assert quoted.result.status is SendStatus.SENT
    assert replied_to(under_test.api.bodies()) == [SAVED_MESSAGE_ID]


async def test_a_refused_reply_is_sent_once_as_a_plain_message() -> None:
    under_test = build_messenger([refused(), sent()])

    quoted = await send_quoting(under_test.messenger, RECIPIENT_ID, quoting(), NOW)

    bodies = under_test.api.bodies()
    assert quoted.quote is QuoteOutcome.REFUSED_SENT_PLAIN
    assert quoted.result.status is SendStatus.SENT
    assert replied_to(bodies) == [SAVED_MESSAGE_ID, None]
    assert texts(bodies) == [NOTE, NOTE]


async def test_a_refused_plain_message_is_not_tried_a_third_time() -> None:
    under_test = build_messenger([refused(), refused()])

    with pytest.raises(MessengerRequestError):
        await send_quoting(under_test.messenger, RECIPIENT_ID, quoting(), NOW)

    assert replied_to(under_test.api.bodies()) == [SAVED_MESSAGE_ID, None]


async def test_a_reply_that_may_have_arrived_gets_no_plain_copy() -> None:
    under_test = build_messenger([httpx.Response(503)])

    with pytest.raises(MessengerDeliveryUnknownError):
        await send_quoting(under_test.messenger, RECIPIENT_ID, quoting(), NOW)

    assert replied_to(under_test.api.bodies()) == [SAVED_MESSAGE_ID]


async def test_a_reply_still_throttled_after_its_retries_gets_no_plain_copy() -> None:
    under_test = build_messenger([rate_limited()] * MAX_ATTEMPTS)

    with pytest.raises(MessengerRateLimitError):
        await send_quoting(under_test.messenger, RECIPIENT_ID, quoting(), NOW)

    assert replied_to(under_test.api.bodies()) == [SAVED_MESSAGE_ID] * MAX_ATTEMPTS


async def test_a_closed_reply_window_sends_no_plain_copy() -> None:
    under_test = build_messenger([json_response("synthetic_error_outside_window.json", 400)])

    quoted = await send_quoting(under_test.messenger, RECIPIENT_ID, quoting(), NOW)

    assert quoted.result.status is SendStatus.OUTSIDE_REPLY_WINDOW
    assert replied_to(under_test.api.bodies()) == [SAVED_MESSAGE_ID]


async def test_an_item_without_a_message_id_gets_a_plain_message() -> None:
    under_test = build_messenger([sent()])

    quoted = await send_quoting(under_test.messenger, RECIPIENT_ID, quoting(None), NOW)

    assert quoted.quote is QuoteOutcome.NO_SOURCE_MESSAGE
    assert replied_to(under_test.api.bodies()) == [None]
