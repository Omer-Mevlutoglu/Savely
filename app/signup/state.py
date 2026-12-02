"""What signup keeps in Redis: the reminder limit, wrong codes and codes handed out.

A sender here may have no Savely account, so the keys are named after the
platform and the sender's platform id, `savely:signup:<platform>:<sender id>:<name>`:

- `reminder` (string): set when an invitation is sent; it expires after
  `SIGNUP_REMINDER_INTERVAL_SECONDS`.
- `failed_claims` (sorted set): the message ids of the sender's wrong codes,
  scored by when they arrived.

The website's verified emails are counted the same way, under the auth
provider's account id, `savely:signup:web:<provider user id>:codes` (sorted
set): the ids of the pairing requests opened in the last hour.

Nothing else is kept: no message text, no code, no email. Every key expires by
itself, and "delete my data" deletes them for each of the user's accounts.
"""

from datetime import datetime, timedelta
from typing import Final

from redis.asyncio import Redis

from app.config.base import SECONDS_PER_HOUR

_KEY_PREFIX: Final = "savely:signup"
_REMINDER: Final = "reminder"
_FAILED_CLAIMS: Final = "failed_claims"
_ALL_KEY_NAMES: Final = (_REMINDER, _FAILED_CLAIMS)
_WEB: Final = "web"
_CODES: Final = "codes"
# Wrong codes are counted over the last hour (`PAIRING_MAX_FAILED_CLAIMS_PER_HOUR`).
FAILED_CLAIMS_WINDOW: Final = timedelta(seconds=SECONDS_PER_HOUR)
# So are codes handed out (`PAIRING_MAX_CODES_PER_HOUR`).
CODES_WINDOW: Final = timedelta(seconds=SECONDS_PER_HOUR)


def _key(platform: str, sender_id: str, name: str) -> str:
    return f"{_KEY_PREFIX}:{platform}:{sender_id}:{name}"


class SignupState:
    """The signup gate's short-lived state per sender, in Redis."""

    def __init__(self, redis: Redis) -> None:
        """Wrap a Redis client.

        Args:
            redis: The client of the job queue's Redis.
        """
        self._redis = redis

    async def take_reminder_slot(self, platform: str, sender_id: str, interval: timedelta) -> bool:
        """Reserve the right to send this sender an invitation now.

        Args:
            platform: The sender's platform.
            sender_id: The sender's platform id.
            interval: How long the next invitation must wait.

        Returns:
            Whether an invitation may be sent: `False` when one was sent less
            than `interval` ago.

        Raises:
            redis.exceptions.RedisError: If Redis cannot be reached.
        """
        reserved = await self._redis.set(
            _key(platform, sender_id, _REMINDER), 1, nx=True, ex=interval
        )
        return bool(reserved)

    async def release_reminder_slot(self, platform: str, sender_id: str) -> None:
        """Give a reserved invitation back, because it could not be queued.

        Args:
            platform: The sender's platform.
            sender_id: The sender's platform id.

        Raises:
            redis.exceptions.RedisError: If Redis cannot be reached.
        """
        await self._redis.delete(_key(platform, sender_id, _REMINDER))

    async def failed_claims(self, platform: str, sender_id: str, now: datetime) -> int:
        """Count the sender's wrong codes within the last hour.

        Args:
            platform: The sender's platform.
            sender_id: The sender's platform id.
            now: The current time.

        Returns:
            How many different messages carried a wrong code.

        Raises:
            redis.exceptions.RedisError: If Redis cannot be reached.
        """
        key = _key(platform, sender_id, _FAILED_CLAIMS)
        window_start = (now - FAILED_CLAIMS_WINDOW).timestamp()
        async with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.zremrangebyscore(key, "-inf", window_start)
            pipeline.zcard(key)
            _, count = await pipeline.execute()
        return int(count)

    async def record_failed_claim(
        self, platform: str, sender_id: str, message_id: str, now: datetime
    ) -> None:
        """Count one message as a wrong code. A repeated delivery counts once.

        Args:
            platform: The sender's platform.
            sender_id: The sender's platform id.
            message_id: The platform's id of the message.
            now: When it arrived.

        Raises:
            redis.exceptions.RedisError: If Redis cannot be reached.
        """
        key = _key(platform, sender_id, _FAILED_CLAIMS)
        async with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.zadd(key, {message_id: now.timestamp()}, nx=True)
            pipeline.expire(key, FAILED_CLAIMS_WINDOW)
            await pipeline.execute()

    async def erase_sender(self, platform: str, sender_id: str) -> None:
        """Delete everything kept about one sender.

        Args:
            platform: The sender's platform.
            sender_id: The sender's platform id.

        Raises:
            redis.exceptions.RedisError: If Redis cannot be reached.
        """
        await self._redis.delete(*(_key(platform, sender_id, name) for name in _ALL_KEY_NAMES))

    async def take_code_slot(
        self, provider_user_id: str, code_id: str, now: datetime, limit: int
    ) -> bool:
        """Count one pairing code for a verified email, if it is within the hourly limit.

        A refused attempt counts too, so asking again and again does not help.

        Args:
            provider_user_id: The auth provider's id of the email's account.
            code_id: A new random id for this attempt.
            now: The current time.
            limit: How many codes are allowed within an hour.

        Returns:
            Whether a code may be handed out.

        Raises:
            redis.exceptions.RedisError: If Redis cannot be reached.
        """
        key = _key(_WEB, provider_user_id, _CODES)
        async with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.zremrangebyscore(key, "-inf", (now - CODES_WINDOW).timestamp())
            pipeline.zadd(key, {code_id: now.timestamp()})
            pipeline.zcard(key)
            pipeline.expire(key, CODES_WINDOW)
            _, _, count, _ = await pipeline.execute()
        return int(count) <= limit

    async def erase_web_account(self, provider_user_id: str) -> None:
        """Delete what is kept about one verified email.

        Args:
            provider_user_id: The auth provider's id of the email's account.

        Raises:
            redis.exceptions.RedisError: If Redis cannot be reached.
        """
        await self._redis.delete(_key(_WEB, provider_user_id, _CODES))
