""" "Delete my data" reaches what signup keeps: pairing requests, the web identity, counters."""

import uuid
from collections.abc import Sequence

from arq.connections import ArqRedis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.deletion import UserDataEraser, delete_user_data
from app.db.models import PairingRequest, PairingStatus, WebIdentity
from app.signup.erasure import SignupDataEraser
from app.signup.state import SignupState
from tests.signup.support import (
    NOW,
    PLATFORM,
    add_linked_account,
    add_pairing_request,
    add_web_identity,
    new_code,
    new_provider_user_id,
)


class NothingOutsidePostgres:
    async def erase_user(self, user_id: uuid.UUID, saved_item_ids: Sequence[uuid.UUID]) -> None:
        return None


def new_sender() -> str:
    return str(uuid.uuid4().int)[:16]


async def remaining_request_ids(session: AsyncSession) -> set[uuid.UUID]:
    return set((await session.execute(select(PairingRequest.id))).scalars())


async def test_delete_my_data_removes_the_requests_the_users_account_claimed(
    db_session: AsyncSession,
) -> None:
    sender_id = new_sender()
    user_id = await add_linked_account(db_session, sender_id)
    claimed = await add_pairing_request(
        db_session, new_code(), status=PairingStatus.CLAIMED, claimed_by=sender_id
    )
    someone_elses = await add_pairing_request(
        db_session, new_code(), status=PairingStatus.CLAIMED, claimed_by=new_sender()
    )
    unclaimed = await add_pairing_request(db_session, new_code())

    await delete_user_data(db_session, user_id, NothingOutsidePostgres())

    remaining = await remaining_request_ids(db_session)
    assert claimed.id not in remaining
    assert {someone_elses.id, unclaimed.id} <= remaining


async def test_the_signup_eraser_clears_the_counters_of_each_of_the_users_accounts(
    session_factory: async_sessionmaker[AsyncSession], ingestion_redis: ArqRedis
) -> None:
    state = SignupState(ingestion_redis)
    sender_id = new_sender()
    stranger_id = new_sender()
    async with session_factory.begin() as session:
        user_id = await add_linked_account(session, sender_id)
    for sender in (sender_id, stranger_id):
        await state.record_failed_claim(PLATFORM, sender, "synthetic-mid", NOW)

    await UserDataEraser(session_factory, [SignupDataEraser(session_factory, state)]).erase(user_id)

    assert await state.failed_claims(PLATFORM, sender_id, NOW) == 0
    assert await state.failed_claims(PLATFORM, stranger_id, NOW) == 1


async def test_delete_my_data_removes_the_web_identity_and_the_requests_its_email_opened(
    db_session: AsyncSession,
) -> None:
    provider_user_id = new_provider_user_id()
    user_id = await add_linked_account(db_session, new_sender())
    await add_web_identity(db_session, user_id, provider_user_id)
    opened = await add_pairing_request(db_session, new_code(), provider_user_id=provider_user_id)
    someone_elses = await add_pairing_request(db_session, new_code())

    await delete_user_data(db_session, user_id, NothingOutsidePostgres())

    remaining = await remaining_request_ids(db_session)
    assert opened.id not in remaining
    assert someone_elses.id in remaining
    identities = select(WebIdentity).where(WebIdentity.provider_user_id == provider_user_id)
    assert (await db_session.execute(identities)).first() is None


async def test_the_signup_eraser_clears_the_code_count_of_the_users_email(
    session_factory: async_sessionmaker[AsyncSession], ingestion_redis: ArqRedis
) -> None:
    state = SignupState(ingestion_redis)
    provider_user_id = new_provider_user_id()
    async with session_factory.begin() as session:
        user_id = await add_linked_account(session, new_sender())
        await add_web_identity(session, user_id, provider_user_id)
    await state.take_code_slot(provider_user_id, "synthetic-code-id", NOW, limit=1)

    await UserDataEraser(session_factory, [SignupDataEraser(session_factory, state)]).erase(user_id)

    assert await state.take_code_slot(provider_user_id, "synthetic-code-id-2", NOW, limit=1)
