"""Helpers for the signup tests: pairing requests and linked accounts in the test database."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PairingRequest, PairingStatus, PlatformAccount, User
from app.signup.codes import pairing_code_digest

PLATFORM = "instagram"
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
CODE_LIFETIME = timedelta(minutes=10)
MASKED_EMAIL = "j***@g***.com"


def new_code() -> str:
    """A fresh code in the pairing alphabet, so tests never share a request."""
    return uuid.uuid4().hex.upper().translate(str.maketrans("01", "23"))[:8]


async def add_pairing_request(
    session: AsyncSession,
    code: str,
    *,
    expires_at: datetime = NOW + CODE_LIFETIME,
    status: PairingStatus = PairingStatus.OPEN,
    claimed_by: str | None = None,
) -> PairingRequest:
    """Store a request as the website will open it in ticket 2."""
    request = PairingRequest(
        provider_user_id=f"synthetic-provider-user-{uuid.uuid4()}",
        browser_session_digest=f"synthetic-session-digest-{uuid.uuid4()}",
        code_digest=pairing_code_digest(code),
        email_masked=MASKED_EMAIL,
        status=status,
        claimed_platform=None if claimed_by is None else PLATFORM,
        claimed_platform_user_id=claimed_by,
        expires_at=expires_at,
    )
    session.add(request)
    await session.flush()
    return request


async def add_linked_account(session: AsyncSession, sender_id: str) -> uuid.UUID:
    """Store a user with an Instagram account, as every user before the gate has."""
    user = User()
    session.add(user)
    await session.flush()
    session.add(PlatformAccount(user_id=user.id, platform=PLATFORM, platform_user_id=sender_id))
    await session.flush()
    return user.id
