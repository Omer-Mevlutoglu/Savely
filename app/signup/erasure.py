"""Erases what the signup gate keeps in Redis about a user, for "delete my data"."""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import PlatformAccount, WebIdentity
from app.signup.state import SignupState


class SignupDataEraser:
    """The signup gate's store, in `UserDataEraser`'s list of stores outside Postgres.

    Signup keeps its counters per platform account and per verified email, not
    per user, so this looks up the user's accounts and web identity first. It
    runs while "delete my data" holds the user's row lock, before the accounts
    are deleted.
    """

    def __init__(self, sessions: async_sessionmaker[AsyncSession], state: SignupState) -> None:
        """Create the eraser.

        Args:
            sessions: Opens a database session, to read the user's accounts.
            state: The signup gate's Redis state.
        """
        self._sessions = sessions
        self._state = state

    async def erase_user(self, user_id: uuid.UUID, saved_item_ids: Sequence[uuid.UUID]) -> None:
        """Delete the counters of each of the user's accounts and of their verified email.

        Args:
            user_id: The user.
            saved_item_ids: Not used; the gate keeps nothing per item.

        Raises:
            redis.exceptions.RedisError: If Redis cannot be reached.
            sqlalchemy.exc.SQLAlchemyError: If the database cannot be reached.
        """
        statement = select(PlatformAccount.platform, PlatformAccount.platform_user_id).where(
            PlatformAccount.user_id == user_id
        )
        identities = select(WebIdentity.provider_user_id).where(WebIdentity.user_id == user_id)
        async with self._sessions() as session:
            accounts = (await session.execute(statement)).all()
            provider_user_ids = (await session.execute(identities)).scalars().all()
        for platform, sender_id in accounts:
            await self._state.erase_sender(platform, sender_id)
        for provider_user_id in provider_user_ids:
            await self._state.erase_web_account(provider_user_id)
