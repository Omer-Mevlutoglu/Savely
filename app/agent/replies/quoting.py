"""Sends a note about one save as a reply that quotes the saved reel (SAV-41, record 0004).

Saving takes long enough that a user who shares several reels in a row gets
the notes about them later, one after another. Each note therefore replies to
the message its item was saved with (`reply_to.mid` = the item's
`source_message_id`), so Instagram shows the right reel above it. This holds
for DM shares and for saves into the collaborative collection alike: both
arrive as a message with a `mid` (record 0004).

**One plain fallback, only after a definite refusal.** When Meta refuses the
reply (`MessengerRequestError`, e.g. the quoted message was deleted), nothing
was sent, so the same text goes out once more without the quote. It is never
sent a third time. Every other outcome is final: a closed reply window sends
nothing more, and a reply that may have arrived (a timeout or a 5xx), that
Meta still throttled after the messenger's own retries, or that was answered
without a message id is raised as it is, so the user never gets a copy.
"""

import logging
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from app.agent.replies.messenger import MessengerRequestError, OutgoingMessage, SendResult

logger = logging.getLogger(__name__)


class Messenger(Protocol):
    """Sends one DM; `InstagramMessenger` in production."""

    async def send(
        self, recipient_id: str, message: OutgoingMessage, last_user_message_at: datetime
    ) -> SendResult:
        """Send one message, unless the reply window has closed."""
        ...


class QuoteOutcome(StrEnum):
    """Whether a note quoted its reel."""

    QUOTED = "quoted"
    REFUSED_SENT_PLAIN = "refused_sent_plain"
    NO_SOURCE_MESSAGE = "no_source_message"


@dataclass(frozen=True)
class QuotedSend:
    """The outcome of a note that raised no error.

    Attributes:
        result: The messenger's result for the last request.
        quote: Whether the note quoted its reel, fell back to a plain
            message, or had no message to quote.
    """

    result: SendResult
    quote: QuoteOutcome


async def send_quoting(
    messenger: Messenger,
    recipient_id: str,
    message: OutgoingMessage,
    last_user_message_at: datetime,
) -> QuotedSend:
    """Send a note that quotes `message.reply_to_message_id`, or once plain if Meta refuses that.

    Args:
        messenger: Sends one DM.
        recipient_id: The user's id on the platform.
        message: The note; its `reply_to_message_id` is the item's
            `source_message_id`, or `None` when the item has none.
        last_user_message_at: When the user last wrote, as the platform reported it.

    Returns:
        The last request's result and whether the note quoted its reel.

    Raises:
        MessengerRequestError: If Meta refused the plain message too, or a
            note without a quote.
        MessengerError: Any other failure to send; it is not repeated.
    """
    if message.reply_to_message_id is None:
        result = await messenger.send(recipient_id, message, last_user_message_at)
        return QuotedSend(result, QuoteOutcome.NO_SOURCE_MESSAGE)
    try:
        result = await messenger.send(recipient_id, message, last_user_message_at)
    except MessengerRequestError as error:
        logger.warning(
            "quoted_reply_refused_sending_plain",
            extra={"error_code": error.error_code, "error_subcode": error.error_subcode},
        )
        plain = replace(message, reply_to_message_id=None)
        result = await messenger.send(recipient_id, plain, last_user_message_at)
        return QuotedSend(result, QuoteOutcome.REFUSED_SENT_PLAIN)
    return QuotedSend(result, QuoteOutcome.QUOTED)
