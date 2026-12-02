"""An area finds every save that spells it, whatever the case (SAV-49).

In the 26 Nov 2026 retest two saves had the area hint Kadıköy, one written
"Kadıköy" and one "kadıköy". "Places in Kadıköy" found only one: normalization
mapped the wording to one stored spelling, and the filter compared it exactly,
so the other spelling never matched. Normalization now hands the filter every
stored spelling of the value it found, and offers the decision model one
option per spelling. Decision record 0017.

These tests need Postgres with PostGIS and pgvector. See `tests/database.py`.
No model is called: the decision model and the embedder are fakes. Every save
is synthetic.
"""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.search.fallback import FallbackLevel
from app.agent.search.normalization import NormalizationMethod
from app.agent.search.query import SearchQuery
from app.agent.search.retrieval import SearchResult
from app.db.models import ItemStatus, SavedItem, User
from tests.agent.retrieval_support import (
    NOW,
    PickingClassifier,
    Saves,
    build_retriever,
    place_fields,
    seed_saves,
)


@pytest.fixture
async def saves(db_session: AsyncSession) -> Saves:
    return await seed_saves(db_session)


async def add_unresolved_post(
    session: AsyncSession, user: User, key: str, name: str | None, area_hint: str
) -> SavedItem:
    """A place post with one mention that no resolver has linked to an entity."""
    item = SavedItem(
        user_id=user.id,
        platform="instagram",
        platform_post_id=f"synthetic-spelling-{user.id.hex[:8]}-{key}",
        type="place",
        category="restaurant",
        collection="Food",
        fields=place_fields((name, area_hint, "italian")),
        status=ItemStatus.DONE,
        saved_at=NOW,
    )
    session.add(item)
    await session.flush()
    return item


def ids(result: SearchResult) -> set[object]:
    return {hit.item_id for hit in result.hits}


def in_area(saves: Saves, area: str) -> SearchQuery:
    return SearchQuery(user_id=saves.user.id, type="place", filters={"area": area})


def normalized_method(result: SearchResult) -> NormalizationMethod:
    return next(item.method for item in result.normalized if item.slot == "filters.area")


@pytest.mark.parametrize("wording", ["Kadıköy", "kadıköy", "KADIKÖY", " kadıköy "])
async def test_an_area_finds_both_saves_when_their_hints_differ_only_in_case(
    db_session: AsyncSession, saves: Saves, wording: str
) -> None:
    capitalised = await add_unresolved_post(
        db_session, saves.user, "capitalised", "Synthetic Bistro", "Kadıköy"
    )
    # The retest's second save: lower case, and with no venue name.
    lower_case = await add_unresolved_post(db_session, saves.user, "lower", None, "kadıköy")
    classifier = PickingClassifier()

    result = await build_retriever(classifier=classifier).search(
        db_session, in_area(saves, wording)
    )

    assert ids(result) == {capitalised.id, lower_case.id}
    assert result.level is FallbackLevel.NORMAL
    assert normalized_method(result) is NormalizationMethod.SAVED_VALUE
    assert classifier.calls == []


@pytest.mark.parametrize(
    ("hints", "wording"),
    [
        pytest.param(("İzmir", "izmir"), "IZMIR", id="dotted-capital-and-plain-i"),
        pytest.param(("İzmir", "Izmir"), "izmir", id="dotted-and-dotless-capital"),
        pytest.param(("Kadıköy", "KADIKÖY"), "kadıköy", id="dotless-small-and-capital"),
        pytest.param(("München", "MÜNCHEN"), "münchen", id="german"),
        pytest.param(("Straße", "STRA\u1e9eE"), "Straße", id="german-capital-sharp-s"),
        pytest.param(("Ρόδος", "ΡΌΔΟΣ"), "ρόδος", id="greek-final-sigma"),
    ],
)
async def test_case_variants_match_in_any_script_including_turkish_i(
    db_session: AsyncSession, saves: Saves, hints: tuple[str, str], wording: str
) -> None:
    first = await add_unresolved_post(db_session, saves.user, "first", "Synthetic A", hints[0])
    second = await add_unresolved_post(db_session, saves.user, "second", "Synthetic B", hints[1])

    result = await build_retriever().search(db_session, in_area(saves, wording))

    assert ids(result) == {first.id, second.id}
    assert result.level is FallbackLevel.NORMAL


async def test_a_linked_place_and_a_hint_in_another_case_are_both_found(
    db_session: AsyncSession, saves: Saves
) -> None:
    # Kronotrop is linked to an entity in the district "Beşiktaş".
    hinted = await add_unresolved_post(db_session, saves.user, "hinted", None, "BEŞİKTAŞ")
    classifier = PickingClassifier()

    result = await build_retriever(classifier=classifier).search(
        db_session, in_area(saves, "beşiktaş")
    )

    assert ids(result) == {saves.items["kronotrop"].id, hinted.id}
    assert result.level is FallbackLevel.NORMAL
    assert classifier.calls == []


async def test_the_decision_model_is_offered_each_area_once_and_its_pick_finds_every_spelling(
    db_session: AsyncSession, saves: Saves
) -> None:
    capitalised = await add_unresolved_post(
        db_session, saves.user, "capitalised", "Synthetic Bistro", "Kadıköy"
    )
    lower_case = await add_unresolved_post(db_session, saves.user, "lower", None, "kadıköy")
    classifier = PickingClassifier(picks={("area", "kadikoy"): "Kadıköy"})

    result = await build_retriever(classifier=classifier).search(
        db_session, in_area(saves, "kadikoy")
    )

    [(_, offered)] = classifier.calls
    assert sum(option.casefold() == "kadıköy" for option in offered) == 1
    assert ids(result) == {capitalised.id, lower_case.id}
    assert normalized_method(result) is NormalizationMethod.DECISION


async def test_spellings_that_differ_in_more_than_case_stay_apart(
    db_session: AsyncSession, saves: Saves
) -> None:
    exact = await add_unresolved_post(db_session, saves.user, "exact", "Synthetic A", "Kadıköy")
    without_marks = await add_unresolved_post(
        db_session, saves.user, "plain", "Synthetic B", "Kadikoy"
    )

    result = await build_retriever().search(db_session, in_area(saves, "Kadıköy"))

    assert exact.id in ids(result)
    assert without_marks.id not in ids(result)


async def test_another_users_spelling_is_never_matched(
    db_session: AsyncSession, saves: Saves
) -> None:
    mine = await add_unresolved_post(db_session, saves.user, "mine", "Synthetic A", "Kadıköy")
    theirs = await add_unresolved_post(db_session, saves.other_user, "theirs", None, "kadıköy")

    result = await build_retriever().search(db_session, in_area(saves, "kadıköy"))

    assert ids(result) == {mine.id}
    assert theirs.id not in ids(result)


async def add_collection_post(session: AsyncSession, user: User, collection: str) -> SavedItem:
    """A saved post in one of the user's collections."""
    item = SavedItem(
        user_id=user.id,
        platform="instagram",
        platform_post_id=f"synthetic-collection-{user.id.hex[:8]}-{collection}",
        type="place",
        category="restaurant",
        collection=collection,
        fields=place_fields(("Synthetic Venue", None, None)),
        status=ItemStatus.DONE,
        saved_at=NOW,
    )
    session.add(item)
    await session.flush()
    return item


async def test_a_collection_keeps_the_exact_collection_asked_for(
    db_session: AsyncSession, saves: Saves
) -> None:
    # Only areas match every spelling; two collections stay two collections.
    dotted = await add_collection_post(db_session, saves.user, "İzmir")
    await add_collection_post(db_session, saves.user, "izmir")

    result = await build_retriever().search(
        db_session, SearchQuery(user_id=saves.user.id, collection="İzmir")
    )

    collection = next(item for item in result.normalized if item.slot == "collection")
    assert (collection.value, collection.method) == ("İzmir", NormalizationMethod.SAVED_VALUE)
    assert collection.spellings == ("İzmir",)
    assert ids(result) == {dotted.id}
    assert result.level is FallbackLevel.NORMAL
