"""The chat worker's own collection confirmation quotes the reel it is about (SAV-41).

When the user names a collection after the post's save confirmation already
started, the chat worker sends "Saved to Food" itself (decision record 0018).
That message replies to the share, so a user who shared several reels sees
which one went into the collection. These tests need Postgres
(`TEST_DATABASE_ADMIN_URL`) and Redis (`TEST_REDIS_URL`). The Send API is a
scripted mock answering with the synthetic payloads in
`tests/fixtures/send_api/`. Every id and text is synthetic.
"""

import uuid
from datetime import timedelta

import httpx
from sqlalchemy import select

from app.adapters.base import CaptureEvent
from app.agent.chat import ChatOutcome
from app.db.models import EnrichmentRun, SavedItem
from app.ingestion.text_routing import COLLECTION_NAME_QUESTION_KEY
from app.models.base import YesNoAnswer
from app.models.fakes import FakeClassifier
from app.pipeline.recovery.runs import RunStatus, Step
from tests.agent.agent_support import final_answer
from tests.agent.chat_support import ChatStores, ChatUnderTest, build_chat
from tests.agent.support import json_response, sent

SENDER_ID = "1000000000000411"
COLLECTION = "Filmler"
RIGHT_AFTER = timedelta(seconds=9)
NAMES_IT = YesNoAnswer(probability_yes=0.97, confidence=None)


def refused() -> httpx.Response:
    return json_response("synthetic_error_invalid_parameter.json", 400)


def chat_with(stores: ChatStores, send_answers: list[httpx.Response]) -> ChatUnderTest:
    return build_chat(
        stores,
        [final_answer("en", "unused")],
        send_answers=send_answers,
        routing_model=FakeClassifier({COLLECTION_NAME_QUESTION_KEY: NAMES_IT}),
    )


async def named_after_its_confirmation(
    stores: ChatStores, user_id: uuid.UUID
) -> tuple[CaptureEvent, uuid.UUID]:
    """A share, its save confirmation started without a collection, then the collection's name."""
    share = await stores.share(user_id)
    receipt = await stores.send_text(user_id, COLLECTION, sent_at=share.received_at + RIGHT_AFTER)
    async with stores.sessions.begin() as session:
        item = (
            await session.execute(
                select(SavedItem).where(SavedItem.source_message_id == share.source_message_id)
            )
        ).scalar_one()
        session.add(
            EnrichmentRun(
                saved_item_id=item.id,
                step=Step.CONFIRM,
                status=RunStatus.STARTED,
                output={"collection_included": False},
            )
        )
    return share, receipt


def replied_to(chat: ChatUnderTest) -> list[str | None]:
    return [body.get("reply_to", {}).get("mid") for body in chat.sent_bodies()]  # type: ignore[misc]


async def test_the_collection_confirmation_quotes_the_named_reel(chat_stores: ChatStores) -> None:
    user_id = await chat_stores.new_user(SENDER_ID)
    chat = chat_with(chat_stores, [sent()])
    share, receipt = await named_after_its_confirmation(chat_stores, user_id)

    outcome = await chat.responder.respond(user_id, receipt, last_try=False)

    assert outcome is ChatOutcome.COLLECTION_CONFIRMED
    assert chat.sent_texts() == [f"Saved to {COLLECTION}"]
    assert replied_to(chat) == [share.source_message_id]


async def test_a_refused_quote_is_sent_once_as_a_plain_message_and_never_again(
    chat_stores: ChatStores,
) -> None:
    user_id = await chat_stores.new_user(SENDER_ID)
    chat = chat_with(chat_stores, [refused(), sent()])
    share, receipt = await named_after_its_confirmation(chat_stores, user_id)

    first = await chat.responder.respond(user_id, receipt, last_try=False)
    again = await chat.responder.respond(user_id, receipt, last_try=True)

    assert (first, again) == (ChatOutcome.COLLECTION_CONFIRMED, ChatOutcome.ALREADY_SENT)
    assert replied_to(chat) == [share.source_message_id, None]
    assert chat.sent_texts() == [f"Saved to {COLLECTION}"] * 2


async def test_a_quote_whose_delivery_is_unknown_gets_no_plain_copy(
    chat_stores: ChatStores,
) -> None:
    user_id = await chat_stores.new_user(SENDER_ID)
    chat = chat_with(chat_stores, [httpx.Response(503)])
    share, receipt = await named_after_its_confirmation(chat_stores, user_id)

    first = await chat.responder.respond(user_id, receipt, last_try=False)
    again = await chat.responder.respond(user_id, receipt, last_try=True)

    assert (first, again) == (ChatOutcome.SEND_FAILED, ChatOutcome.ALREADY_SENT)
    assert replied_to(chat) == [share.source_message_id]
