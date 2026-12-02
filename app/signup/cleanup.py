"""The signup cleanup: old pairing requests and auth provider accounts (decision record 0021).

The chat worker runs `SignupCleanup.sweep` as an arq cron every
`SIGNUP_CLEANUP_INTERVAL_SECONDS`. Each run does two things, each at most
`SIGNUP_CLEANUP_BATCH_SIZE` times; the next run takes the rest.

1. **Old pairing requests are deleted**, whatever their status, once they
   expired more than `WEB_SESSION_MINUTES` ago. By then nothing can change
   them: a code or a tap is refused after `expires_at`, and the browser session
   that opened the request has ended, so no page shows it any more. When a
   deleted request's provider account has no web identity, the account never
   linked: it is recorded for deletion at the provider, due
   `UNLINKED_WEB_ACCOUNT_TTL_SECONDS` after its latest request was opened.
   Only accounts that reached the pairing code step are known this way;
   accounts that only verified an email stay at the provider.
2. **Due provider accounts are deleted at the provider** (Stytch), and then
   their `provider_account_deletion` row. They come from "delete my data"
   (due at once) and from step 1. An account is kept, and its row dropped,
   when it is linked by then: the person came back with the same email and
   finished signup. An account that still has a pairing request is postponed
   until that request is cleaned up, so a signup in progress is never broken.
   If the provider fails, the row stays with one more failed attempt, and the
   run stops deleting until the next one, so an outage isn't hammered.

"Delete my data" uses step 2 for one user's accounts right after its commit
(`delete_accounts_now`), so the provider account usually goes at once.

Nothing here logs an account id, an email or a code: only counts.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.sql.dml import Insert

from app.auth.base import AuthProvider, AuthProviderError
from app.db.deletion import ProviderAccount
from app.db.models import PairingRequest, ProviderAccountDeletion, ProviderDeletionReason
from app.signup.linking import email_is_linked

logger = logging.getLogger(__name__)

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class CleanupReport:
    """What one run of the cleanup did.

    Attributes:
        requests_removed: Pairing requests deleted.
        accounts_deleted: Provider accounts deleted at the provider.
        accounts_kept: Accounts not deleted because they are linked by now.
        accounts_postponed: Accounts left for later because a signup is in progress.
        accounts_failed: Accounts the provider failed to delete; retried later.
    """

    requests_removed: int = 0
    accounts_deleted: int = 0
    accounts_kept: int = 0
    accounts_postponed: int = 0
    accounts_failed: int = 0

    def as_log(self) -> dict[str, int]:
        """Return the counts for a log line or a job result."""
        return {
            "requests_removed": self.requests_removed,
            "accounts_deleted": self.accounts_deleted,
            "accounts_kept": self.accounts_kept,
            "accounts_postponed": self.accounts_postponed,
            "accounts_failed": self.accounts_failed,
        }


class _Deletion(Enum):
    DELETED = "deleted"
    KEPT = "kept"
    POSTPONED = "postponed"
    FAILED = "failed"
    GONE = "gone"  # Another run handled the row first.


class SignupCleanup:
    """Deletes old pairing requests, and provider accounts that are due."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        provider: AuthProvider,
        *,
        batch_size: int,
        request_retention: timedelta,
        unlinked_account_ttl: timedelta,
        clock: Clock = _utc_now,
    ) -> None:
        """Create the cleanup.

        Args:
            sessions: Opens a database session.
            provider: The auth provider, whose accounts are deleted.
            batch_size: `SIGNUP_CLEANUP_BATCH_SIZE`.
            request_retention: How long a pairing request is kept after it
                expired: `WEB_SESSION_MINUTES`.
            unlinked_account_ttl: `UNLINKED_WEB_ACCOUNT_TTL_SECONDS`.
            clock: Returns the current time in UTC; tests pass a fixed one.
        """
        self._sessions = sessions
        self._provider = provider
        self._batch_size = batch_size
        self._request_retention = request_retention
        self._unlinked_account_ttl = unlinked_account_ttl
        self._clock = clock

    async def sweep(self) -> CleanupReport:
        """Run the cleanup once.

        Returns:
            What it did.

        Raises:
            sqlalchemy.exc.SQLAlchemyError: If the database cannot be reached.
        """
        now = self._clock()
        report = CleanupReport(requests_removed=await self._remove_old_requests(now))
        async with self._sessions() as session:
            due = await session.execute(
                select(ProviderAccountDeletion.provider, ProviderAccountDeletion.provider_user_id)
                .where(
                    ProviderAccountDeletion.provider == self._provider.name,
                    ProviderAccountDeletion.delete_after <= now,
                )
                .order_by(ProviderAccountDeletion.delete_after)
                .limit(self._batch_size)
            )
            accounts = [ProviderAccount(*row) for row in due.all()]
        await self._delete_accounts(accounts, now, report)
        logger.info("signup_cleanup_finished", extra=report.as_log())
        return report

    async def delete_accounts_now(self, accounts: Sequence[ProviderAccount]) -> None:
        """Delete recorded accounts at the provider now; what fails is retried later.

        Args:
            accounts: Accounts with a committed `provider_account_deletion` row.

        Raises:
            sqlalchemy.exc.SQLAlchemyError: If the database cannot be reached.
        """
        report = CleanupReport()
        await self._delete_accounts(accounts, self._clock(), report)
        logger.info("provider_accounts_deleted", extra=report.as_log())

    async def _remove_old_requests(self, now: datetime) -> int:
        async with self._sessions.begin() as session:
            old = await session.execute(
                select(
                    PairingRequest.id, PairingRequest.provider_user_id, PairingRequest.created_at
                )
                .where(PairingRequest.expires_at < now - self._request_retention)
                .order_by(PairingRequest.expires_at)
                .limit(self._batch_size)
                .with_for_update(skip_locked=True)
            )
            rows = old.all()
            latest_request: dict[str, datetime] = {}
            for _, provider_user_id, created_at in rows:
                known = latest_request.get(provider_user_id, created_at)
                latest_request[provider_user_id] = max(known, created_at)
            for provider_user_id, created_at in latest_request.items():
                if not await email_is_linked(session, self._provider.name, provider_user_id):
                    delete_after = created_at + self._unlinked_account_ttl
                    await session.execute(self._record_never_linked(provider_user_id, delete_after))
            removed = [request_id for request_id, _, _ in rows]
            await session.execute(delete(PairingRequest).where(PairingRequest.id.in_(removed)))
        return len(removed)

    def _record_never_linked(self, provider_user_id: str, delete_after: datetime) -> Insert:
        statement = insert(ProviderAccountDeletion).values(
            provider=self._provider.name,
            provider_user_id=provider_user_id,
            reason=ProviderDeletionReason.NEVER_LINKED.value,
            delete_after=delete_after,
        )
        # A later request moves the deadline later; a "delete my data" row stays due.
        return statement.on_conflict_do_update(
            index_elements=[
                ProviderAccountDeletion.provider,
                ProviderAccountDeletion.provider_user_id,
            ],
            set_={
                "delete_after": func.greatest(
                    ProviderAccountDeletion.delete_after, statement.excluded.delete_after
                )
            },
            where=ProviderAccountDeletion.reason == ProviderDeletionReason.NEVER_LINKED.value,
        )

    async def _delete_accounts(
        self, accounts: Sequence[ProviderAccount], now: datetime, report: CleanupReport
    ) -> None:
        for account in accounts:
            outcome = await self._delete_account(account, now)
            if outcome is _Deletion.DELETED:
                report.accounts_deleted += 1
            elif outcome is _Deletion.KEPT:
                report.accounts_kept += 1
            elif outcome is _Deletion.POSTPONED:
                report.accounts_postponed += 1
            elif outcome is _Deletion.FAILED:
                report.accounts_failed += 1
                return

    async def _delete_account(self, account: ProviderAccount, now: datetime) -> _Deletion:
        async with self._sessions.begin() as session:
            # The row stays locked during the provider's call, so two runs never
            # delete the same account, and it is dropped only once that succeeded.
            locked = await session.execute(
                select(ProviderAccountDeletion)
                .where(
                    ProviderAccountDeletion.provider == account.provider,
                    ProviderAccountDeletion.provider_user_id == account.provider_user_id,
                )
                .with_for_update(skip_locked=True)
            )
            row = locked.scalar_one_or_none()
            if row is None:
                return _Deletion.GONE
            if await email_is_linked(session, account.provider, account.provider_user_id):
                await session.delete(row)
                return _Deletion.KEPT
            latest_expiry = await _latest_request_expiry(session, account.provider_user_id)
            if latest_expiry is not None:
                row.delete_after = max(row.delete_after, latest_expiry + self._request_retention)
                return _Deletion.POSTPONED
            try:
                await self._provider.delete_user(account.provider_user_id)
            except AuthProviderError as error:
                row.failed_attempts += 1
                logger.warning(
                    "provider_account_deletion_failed", extra={"error": type(error).__name__}
                )
                return _Deletion.FAILED
            await session.delete(row)
            return _Deletion.DELETED


async def _latest_request_expiry(session: AsyncSession, provider_user_id: str) -> datetime | None:
    statement = select(func.max(PairingRequest.expires_at)).where(
        PairingRequest.provider_user_id == provider_user_id
    )
    return (await session.execute(statement)).scalar_one_or_none()
