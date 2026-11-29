"""Check whether a user-filtered vector query can lose that user's own saves (SAV-52).

Every scenario runs in a new throwaway database on the server named by
`TEST_DATABASE_ADMIN_URL`, migrated like the test suite's (8-dimensional
embeddings), and dropped afterwards. All users, posts and vectors are
synthetic. Nothing is read from or written to any other database.

Each scenario adds one target user's saves: the ranking test's two saves
(`similar` on axis 0, `different` on axis 1) in one uncommitted transaction,
as `test_items_are_ranked_by_embedding_similarity` does, or, for the scale
scenario, 600 committed saves. It then records, with every plan from
`EXPLAIN (ANALYZE, BUFFERS)` of the exact statement that ran:

- an exact reference: the user's rows filtered in a materialized CTE, which no
  index can serve, then ranked;
- the ranking test's own query (`select(SavedItem.id, SavedItem.embedding)`
  built as the test builds it), as planned and with the planner pushed onto
  the HNSW index, and pushed with `hnsw.iterative_scan = strict_order`;
- the application's L0 query, captured from `HybridRetriever.search`, as
  planned and pushed onto the index, against an exact top-N reference in the
  application's own order.

Every probe lists its expected and returned synthetic ids; `--json` writes them
all. See `docs/investigations/sav-52-ranking-findings.md` for the complete
setup, run and cleanup commands.
"""

import argparse
import asyncio
import json
import os
import random
import sys
import tempfile
import uuid
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import URL, event, make_url, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.agent.search.fallback import FallbackLevel
from app.agent.search.query import SearchQuery
from app.db.models import SavedItem
from scripts.investigations.sav52_pytest_probe import TARGET_STATEMENT_PARTS, git_output
from tests.agent.retrieval_support import MappedEmbedder, build_retriever, retrieval_settings
from tests.database import (
    ADMIN_URL_VARIABLE,
    TEST_EMBEDDING_DIMENSION,
    create_database,
    drop_database,
    run_alembic,
)

# The test's question vector, close to axis 0 and far from axis 1.
TEST_QUESTION = [0.9, 0.1, *([0.0] * (TEST_EMBEDDING_DIMENSION - 2))]
# The fake embedder maps this text to axis 0, so the application ranks by axis 0.
QUERY_TEXT = "synthetic question"
QUERY_AXIS = 0
APPLICATION_LIMIT = retrieval_settings().search_max_results
DEFAULT_NEIGHBOURS = 2000
DEFAULT_LATER_NEIGHBOURS = 100
SCALE_NEIGHBOURS = 20_000
SCALE_TARGET_SAVES = 600
TEST_TARGET_SAVES = 2
NEIGHBOUR_SEED = 52
TARGET_SEED = 600
TARGET_RANDOM_AXES = 4
OTHER_USER_COUNT = 400
HEAVY_USER_COUNT = 3
# Probes list ids in full up to this many; `--json` always has them all.
IDS_SHOWN_IN_FULL = 20
IDS_SHOWN_WHEN_LONG = 5
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
# Planner switches that leave the HNSW index as the only way to produce the order.
FORCE_HNSW = (
    "SET LOCAL enable_seqscan = off",
    "SET LOCAL enable_bitmapscan = off",
    "SET LOCAL enable_sort = off",
)
STRICT_ORDER = "SET LOCAL hnsw.iterative_scan = strict_order"
APPLICATION_STATEMENT_PARTS = (
    "SELECT saved_item.id, saved_item.status",
    "saved_item.embedding <=>",
)
TEST_REFERENCE_QUERY = (
    "WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) "
    "SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)"
)
APPLICATION_REFERENCE_QUERY = (
    "WITH own AS MATERIALIZED (SELECT id, embedding, saved_at FROM saved_item "
    "WHERE user_id = :user_id AND status = 'done') "
    "SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector) NULLS LAST, "
    "saved_at DESC, id ASC LIMIT :limit"
)


def unit_vector(axis: int) -> list[float]:
    """Return a unit vector along one axis of the test embedding size."""
    return [1.0 if index == axis else 0.0 for index in range(TEST_EMBEDDING_DIMENSION)]


def vector_literal(values: Sequence[float]) -> str:
    """Write a vector the way pgvector reads it as text."""
    return "[" + ",".join(f"{value:.6f}" for value in values) + "]"


def neighbour_vectors(count: int) -> list[str]:
    """Vectors within a few hundredths of the question's direction, the same on every run."""
    generator = random.Random(NEIGHBOUR_SEED)
    vectors = []
    for _ in range(count):
        values = [0.0] * TEST_EMBEDDING_DIMENSION
        values[0] = 0.9 + generator.random() * 0.1
        values[1] = generator.random() * 0.1
        values[2] = generator.random() * 0.05
        vectors.append(vector_literal(values))
    return vectors


def target_vectors(count: int) -> list[str]:
    """The target's own vectors: the test's two, or spread over a few axes for the scale run."""
    if count == TEST_TARGET_SAVES:
        return [vector_literal(unit_vector(0)), vector_literal(unit_vector(1))]
    generator = random.Random(TARGET_SEED)
    vectors = []
    for _ in range(count):
        values = [0.0] * TEST_EMBEDDING_DIMENSION
        for axis in range(TARGET_RANDOM_AXES):
            values[axis] = generator.random()
        values[TARGET_RANDOM_AXES - 1] += 0.01  # never the zero vector
        vectors.append(vector_literal(values))
    return vectors


@dataclass
class Probe:
    """What one query returned, and how Postgres ran it."""

    name: str
    plan: list[str]
    returned: list[uuid.UUID]
    expected: list[uuid.UUID]
    statement: str = ""

    @property
    def missing(self) -> list[uuid.UUID]:
        """The expected rows the query did not return."""
        returned = set(self.returned)
        return [item_id for item_id in self.expected if item_id not in returned]

    @property
    def unexpected(self) -> list[uuid.UUID]:
        """Returned rows that are not expected, such as another user's."""
        expected = set(self.expected)
        return [item_id for item_id in self.returned if item_id not in expected]


@dataclass
class Target:
    """The target user and their saves; the test's two are `similar`, then `different`."""

    user_id: uuid.UUID
    item_ids: list[uuid.UUID]


@dataclass
class ScenarioReport:
    """Everything recorded for one scenario."""

    name: str
    description: str
    target_saves: int = 0
    settings: dict[str, str] = field(default_factory=dict)
    statistics: dict[str, str] = field(default_factory=dict)
    probes: list[Probe] = field(default_factory=list)


@dataclass(frozen=True)
class Volumes:
    """How many neighbouring saves a scenario adds.

    Attributes:
        neighbours: Saves of other users added first.
        later: Saves inserted and rolled back after maintenance, as later tests do.
    """

    neighbours: int
    later: int


Setup = Callable[[AsyncEngine, Volumes], Awaitable[None]]


@dataclass(frozen=True)
class Scenario:
    """One database state to probe.

    Attributes:
        description: What the setup leaves behind.
        setup: Prepares the database before the target is added.
        target_saves: How many saves the target user has.
        commit_target: Whether the target's saves are committed and analyzed
            before probing, as a real user's are; otherwise they stay in the
            probing transaction, as the ranking test's do.
    """

    description: str
    setup: Setup
    target_saves: int = TEST_TARGET_SAVES
    commit_target: bool = False


async def add_users(connection: AsyncConnection, count: int, label: str) -> list[uuid.UUID]:
    """Add synthetic users and return their ids."""
    user_ids = [uuid.uuid4() for _ in range(count)]
    await connection.execute(
        text('INSERT INTO "user" (id, display_name) VALUES (:id, :name)'),
        [{"id": user_id, "name": label} for user_id in user_ids],
    )
    return user_ids


async def add_saves(
    connection: AsyncConnection,
    owners: Sequence[uuid.UUID],
    vectors: Sequence[str],
    label: str,
) -> list[uuid.UUID]:
    """Add fully indexed saves with the given vectors, owned in turn by `owners`."""
    ids = [uuid.uuid4() for _ in vectors]
    rows = [
        {
            "id": item_id,
            "user_id": owners[index % len(owners)],
            "post_id": f"{label}-{index}",
            "embedding": vector,
        }
        for index, (item_id, vector) in enumerate(zip(ids, vectors, strict=True))
    ]
    await connection.execute(
        text(
            "INSERT INTO saved_item (id, user_id, platform, platform_post_id, post_url, "
            "media_type, status, embedding) VALUES (:id, :user_id, 'instagram', :post_id, "
            "'https://example.test/p', 'reel', 'done', CAST(:embedding AS vector))"
        ),
        rows,
    )
    return ids


async def add_neighbours(
    connection: AsyncConnection, owners: Sequence[uuid.UUID], count: int
) -> None:
    """Add fully indexed saves of other users with vectors next to the question."""
    await add_saves(connection, owners, neighbour_vectors(count), "neighbour")


async def add_target(connection: AsyncConnection, saves: int) -> Target:
    """Add the target user and their saves."""
    (user_id,) = await add_users(connection, 1, "target user")
    item_ids = await add_saves(connection, [user_id], target_vectors(saves), "target")
    return Target(user_id=user_id, item_ids=item_ids)


async def maintain(engine: AsyncEngine, command: str) -> None:
    """Run VACUUM or ANALYZE, which cannot run inside a transaction."""
    async with engine.connect() as connection:
        autocommit = await connection.execution_options(isolation_level="AUTOCOMMIT")
        await autocommit.execute(text(command))


async def vacuum_while_table_is_in_use(engine: AsyncEngine) -> None:
    """Run VACUUM while another transaction holds a lock on the table, as a running test does.

    VACUUM then cannot take the brief exclusive lock it needs to cut the empty
    pages off the end of the table, and keeps them.
    """
    async with engine.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(text("SELECT count(*) FROM saved_item"))
        await maintain(engine, "VACUUM saved_item")
        await transaction.rollback()


async def no_setup(engine: AsyncEngine, volumes: Volumes) -> None:
    """Leave the database fresh: no other rows, no statistics."""


async def roll_back_neighbours(engine: AsyncEngine, count: int) -> None:
    """Insert neighbours of another user and roll them back, as a test's fixture does."""
    async with engine.connect() as connection:
        transaction = await connection.begin()
        owners = await add_users(connection, 1, "rolled-back user")
        await add_neighbours(connection, owners, count)
        await transaction.rollback()


async def rolled_back_neighbours(engine: AsyncEngine, volumes: Volumes) -> None:
    """Leave dead heap tuples and HNSW entries, as tests that roll back do."""
    await roll_back_neighbours(engine, volumes.neighbours)


async def rolled_back_then_vacuumed(engine: AsyncEngine, volumes: Volumes) -> None:
    """Dead neighbours, then the VACUUM that autovacuum would run."""
    await roll_back_neighbours(engine, volumes.neighbours)
    await maintain(engine, "VACUUM saved_item")


async def rolled_back_then_analyzed(engine: AsyncEngine, volumes: Volumes) -> None:
    """Dead neighbours, then an ANALYZE of a table with no live rows."""
    await roll_back_neighbours(engine, volumes.neighbours)
    await maintain(engine, "ANALYZE saved_item")


async def vacuumed_then_more_dead(engine: AsyncEngine, volumes: Volumes) -> None:
    """Dead neighbours, a VACUUM that empties the table, then later rolled-back neighbours."""
    await roll_back_neighbours(engine, volumes.neighbours)
    await maintain(engine, "VACUUM saved_item")
    await roll_back_neighbours(engine, volumes.later)


async def vacuumed_in_use_then_more_dead(engine: AsyncEngine, volumes: Volumes) -> None:
    """As vacuumed-then-more-dead, but VACUUM runs while the table is in use."""
    await roll_back_neighbours(engine, volumes.neighbours)
    await vacuum_while_table_is_in_use(engine)
    await roll_back_neighbours(engine, volumes.later)


async def committed_neighbours(engine: AsyncEngine, owner_count: int, count: int) -> None:
    """Commit live neighbours spread over `owner_count` other users, then analyze."""
    async with engine.begin() as connection:
        owners = await add_users(connection, owner_count, "other user")
        await add_neighbours(connection, owners, count)
    await maintain(engine, "ANALYZE saved_item")


async def committed_many_users(engine: AsyncEngine, volumes: Volumes) -> None:
    """Live neighbours spread over many other users, analyzed."""
    await committed_neighbours(engine, OTHER_USER_COUNT, volumes.neighbours)


async def committed_heavy_users(engine: AsyncEngine, volumes: Volumes) -> None:
    """Live neighbours owned by a few heavy users, analyzed."""
    await committed_neighbours(engine, HEAVY_USER_COUNT, volumes.neighbours)


async def committed_at_scale(engine: AsyncEngine, volumes: Volumes) -> None:
    """Live neighbours at the scale of the recall claim, whatever `--neighbours` says."""
    await committed_neighbours(engine, OTHER_USER_COUNT, SCALE_NEIGHBOURS)


SCENARIOS: dict[str, Scenario] = {
    "fresh": Scenario("A new migrated database with only the target's two saves.", no_setup),
    "dead-neighbours": Scenario(
        "Neighbouring saves of another user inserted and rolled back (dead tuples), "
        "no VACUUM or ANALYZE.",
        rolled_back_neighbours,
    ),
    "dead-neighbours-vacuumed": Scenario(
        "As dead-neighbours, then VACUUM (what autovacuum does after the rollbacks).",
        rolled_back_then_vacuumed,
    ),
    "dead-neighbours-analyzed": Scenario(
        "As dead-neighbours, then ANALYZE.", rolled_back_then_analyzed
    ),
    "vacuumed-then-more-dead": Scenario(
        "Dead neighbours, VACUUM (table emptied and truncated), then later neighbours "
        "inserted and rolled back.",
        vacuumed_then_more_dead,
    ),
    "vacuumed-in-use-then-more-dead": Scenario(
        "Dead neighbours, VACUUM while another transaction holds a lock on the table "
        "(empty pages kept), then later neighbours inserted and rolled back.",
        vacuumed_in_use_then_more_dead,
    ),
    "live-many-users": Scenario(
        f"Neighbouring saves committed for {OTHER_USER_COUNT} other users, then ANALYZE.",
        committed_many_users,
    ),
    "live-heavy-users": Scenario(
        f"Neighbouring saves committed for {HEAVY_USER_COUNT} other users, then ANALYZE.",
        committed_heavy_users,
    ),
    "scale-live-many-users": Scenario(
        f"{SCALE_NEIGHBOURS} neighbouring saves committed for {OTHER_USER_COUNT} other users, "
        f"and {SCALE_TARGET_SAVES} committed target saves spread over {TARGET_RANDOM_AXES} "
        "axes, then ANALYZE.",
        committed_at_scale,
        target_saves=SCALE_TARGET_SAVES,
        commit_target=True,
    ),
}


async def read_settings(connection: AsyncConnection) -> dict[str, str]:
    """Record the server, pgvector and planner settings that decide the plan."""
    # A vector operation loads pgvector, which registers its `hnsw.*` settings.
    await connection.execute(text("SELECT CAST('[1]' AS vector) <=> CAST('[1]' AS vector)"))
    names = (
        "server_version",
        "hnsw.ef_search",
        "hnsw.iterative_scan",
        "hnsw.max_scan_tuples",
        "random_page_cost",
        "work_mem",
        "autovacuum",
        "autovacuum_naptime",
    )
    settings = {}
    for name in names:
        value = await connection.execute(
            text("SELECT current_setting(:name, true)"), {"name": name}
        )
        settings[name] = str(value.scalar_one())
    version = await connection.execute(
        text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
    )
    settings["pgvector"] = str(version.scalar_one())
    index = await connection.execute(
        text(
            "SELECT pg_get_indexdef(c.oid), coalesce(array_to_string(c.reloptions, ','), "
            "'defaults (m=16, ef_construction=64)') FROM pg_class c "
            "WHERE c.relname = 'ix_saved_item_embedding'"
        )
    )
    definition, options = index.one()
    settings["ix_saved_item_embedding"] = f"{definition}; {options}"
    return settings


async def read_statistics(connection: AsyncConnection) -> dict[str, str]:
    """Record what the planner believes about the table and what is really there."""
    row = (
        await connection.execute(
            text(
                "SELECT t.relpages, t.reltuples, i.relpages, i.reltuples, "
                "pg_relation_size('saved_item') / current_setting('block_size')::int, "
                "(SELECT count(*) FROM saved_item), "
                "(SELECT n_distinct FROM pg_stats WHERE tablename = 'saved_item' "
                "AND attname = 'user_id') "
                "FROM pg_class t, pg_class i "
                "WHERE t.relname = 'saved_item' AND i.relname = 'ix_saved_item_embedding'"
            )
        )
    ).one()
    labels = (
        "saved_item relpages",
        "saved_item reltuples",
        "hnsw relpages",
        "hnsw reltuples",
        "saved_item blocks on disk",
        "visible rows (incl. target)",
        "user_id n_distinct",
    )
    return {label: str(value) for label, value in zip(labels, row, strict=True)}


@dataclass
class CapturedStatement:
    """A statement as sent to the driver, with its parameters."""

    statement: str = ""
    parameters: tuple[Any, ...] = ()


@contextmanager
def capturing(connection: AsyncConnection, parts: Sequence[str]) -> Iterator[CapturedStatement]:
    """Record the first statement sent on this engine that contains every one of `parts`."""
    captured = CapturedStatement()

    def capture(
        _connection: object,
        _cursor: object,
        statement: str,
        parameters: tuple[Any, ...],
        _context: object,
        _executemany: bool,
    ) -> None:
        if not captured.statement and all(part in statement for part in parts):
            captured.statement = statement
            captured.parameters = parameters

    sync_engine = connection.sync_engine
    event.listen(sync_engine, "before_cursor_execute", capture)
    try:
        yield captured
    finally:
        event.remove(sync_engine, "before_cursor_execute", capture)


async def explain_analyze(connection: AsyncConnection, captured: CapturedStatement) -> list[str]:
    """Run a captured read-only statement under `EXPLAIN (ANALYZE, BUFFERS)` and return the plan."""
    if not captured.statement:
        return ["(no statement was captured)"]
    rows = await connection.exec_driver_sql(
        f"EXPLAIN (ANALYZE, BUFFERS) {captured.statement}", captured.parameters
    )
    return [row[0] for row in rows]


async def run_with(
    connection: AsyncConnection,
    settings: Sequence[str],
    action: Callable[[], Awaitable[Probe]],
) -> Probe:
    """Run one probe with planner settings that are undone afterwards."""
    savepoint = await connection.begin_nested()
    try:
        for setting in settings:
            await connection.execute(text(setting))
        return await action()
    finally:
        await savepoint.rollback()


async def reference_ids(
    connection: AsyncConnection, query: str, parameters: dict[str, Any]
) -> tuple[list[uuid.UUID], list[str]]:
    """Run an exact reference query and return its ids and plan."""
    plan = await connection.execute(text(f"EXPLAIN (ANALYZE, BUFFERS) {query}"), parameters)
    ids = await connection.execute(text(query), parameters)
    return list(ids.scalars()), [row[0] for row in plan]


async def probe_test_reference(connection: AsyncConnection, target: Target) -> Probe:
    """Rank the user's rows after filtering them, which is exact by construction."""
    parameters = {"user_id": target.user_id, "question": vector_literal(TEST_QUESTION)}
    ids, plan = await reference_ids(connection, TEST_REFERENCE_QUERY, parameters)
    # The test's two saves have a known order; a larger target is defined by this reference.
    expected = target.item_ids if len(target.item_ids) == TEST_TARGET_SAVES else ids
    return Probe(
        name="exact reference (test order)",
        plan=plan,
        returned=ids,
        expected=expected,
        statement=TEST_REFERENCE_QUERY,
    )


async def probe_test_query(
    connection: AsyncConnection, name: str, target: Target, expected: list[uuid.UUID]
) -> Probe:
    """Run the ranking test's own query, built as the test builds it."""
    statement = (
        select(SavedItem.id, SavedItem.embedding)
        .where(SavedItem.user_id == target.user_id)
        .order_by(SavedItem.embedding.op("<=>")(TEST_QUESTION))
    )
    with capturing(connection, TARGET_STATEMENT_PARTS) as captured:
        rows = (await connection.execute(statement)).all()
    plan = await explain_analyze(connection, captured)
    return Probe(
        name=name,
        plan=plan,
        returned=[row.id for row in rows],
        expected=expected,
        statement=captured.statement,
    )


async def probe_application_reference(connection: AsyncConnection, target: Target) -> Probe:
    """The application's order over the user's done saves, computed exactly."""
    parameters = {
        "user_id": target.user_id,
        "question": vector_literal(unit_vector(QUERY_AXIS)),
        "limit": APPLICATION_LIMIT,
    }
    ids, plan = await reference_ids(connection, APPLICATION_REFERENCE_QUERY, parameters)
    return Probe(
        name=f"exact reference (application order, top {APPLICATION_LIMIT})",
        plan=plan,
        returned=ids,
        expected=ids,
        statement=APPLICATION_REFERENCE_QUERY,
    )


async def probe_application(
    connection: AsyncConnection, name: str, target: Target, expected: list[uuid.UUID]
) -> Probe:
    """Run `HybridRetriever.search` and record its L0 vector query, plan and hits."""
    with capturing(connection, APPLICATION_STATEMENT_PARTS) as captured:
        retriever = build_retriever(embedder=MappedEmbedder(axes={QUERY_TEXT: QUERY_AXIS}))
        async with AsyncSession(bind=connection, join_transaction_mode="create_savepoint") as s:
            result = await retriever.search(s, SearchQuery(user_id=target.user_id, text=QUERY_TEXT))
    plan = await explain_analyze(connection, captured)
    returned = [hit.item_id for hit in result.hits if hit.level is FallbackLevel.NORMAL]
    return Probe(
        name=name, plan=plan, returned=returned, expected=expected, statement=captured.statement
    )


async def run_probes(connection: AsyncConnection, target: Target) -> list[Probe]:
    """Run every probe in the open transaction, each pushed variant in its own savepoint."""
    test_reference = await probe_test_reference(connection, target)
    test_expected = test_reference.expected
    application_reference = await probe_application_reference(connection, target)
    application_expected = application_reference.returned
    return [
        test_reference,
        await probe_test_query(connection, "test query", target, test_expected),
        await run_with(
            connection,
            FORCE_HNSW,
            lambda: probe_test_query(connection, "test query, HNSW forced", target, test_expected),
        ),
        await run_with(
            connection,
            (*FORCE_HNSW, STRICT_ORDER),
            lambda: probe_test_query(
                connection,
                "test query, HNSW forced, iterative_scan=strict_order",
                target,
                test_expected,
            ),
        ),
        application_reference,
        await probe_application(connection, "application L0", target, application_expected),
        await run_with(
            connection,
            FORCE_HNSW,
            lambda: probe_application(
                connection, "application L0, HNSW forced", target, application_expected
            ),
        ),
    ]


async def probe_scenario(
    engine: AsyncEngine, report: ScenarioReport, scenario: Scenario, target: Target | None
) -> None:
    """Add the target's saves unless they are committed already, run every probe, roll back."""
    async with engine.connect() as connection:
        transaction = await connection.begin()
        try:
            report.settings = await read_settings(connection)
            if target is None:
                target = await add_target(connection, scenario.target_saves)
            report.statistics = await read_statistics(connection)
            report.probes = await run_probes(connection, target)
        finally:
            await transaction.rollback()


async def commit_target(engine: AsyncEngine, saves: int) -> Target:
    """Commit the target's saves and analyze, as for a real user's saves."""
    async with engine.begin() as connection:
        target = await add_target(connection, saves)
    await maintain(engine, "ANALYZE saved_item")
    return target


async def run_scenario(
    admin_url: URL, name: str, volumes: Volumes, working_directory: Path
) -> ScenarioReport:
    """Create, migrate and set up a throwaway database, probe it and drop it."""
    scenario = SCENARIOS[name]
    report = ScenarioReport(
        name=name, description=scenario.description, target_saves=scenario.target_saves
    )
    database_url = await asyncio.to_thread(create_database, admin_url)
    try:
        await asyncio.to_thread(run_alembic, database_url, working_directory, "upgrade", "head")
        engine = create_async_engine(database_url, poolclass=NullPool)
        try:
            await scenario.setup(engine, volumes)
            target = (
                await commit_target(engine, scenario.target_saves)
                if scenario.commit_target
                else None
            )
            await probe_scenario(engine, report, scenario, target)
        finally:
            await engine.dispose()
    finally:
        await asyncio.to_thread(drop_database, admin_url, database_url)
    return report


def run_identity(volumes: Volumes, arguments: Sequence[str]) -> dict[str, Any]:
    """Name what produced this output: the code, its arguments and when it ran."""
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "git_head": git_output(REPOSITORY_ROOT, "rev-parse", "HEAD"),
        "git_changes": git_output(REPOSITORY_ROOT, "status", "--short"),
        "arguments": list(arguments),
        "volumes": asdict(volumes),
    }


def _id_lines(label: str, ids: Sequence[uuid.UUID]) -> list[str]:
    if len(ids) <= IDS_SHOWN_IN_FULL:
        shown = ", ".join(f"`{item_id}`" for item_id in ids) or "none"
        return [f"- {label} ({len(ids)}): {shown}"]
    first = ", ".join(f"`{item_id}`" for item_id in ids[:IDS_SHOWN_WHEN_LONG])
    return [f"- {label} ({len(ids)}): {first}, … (all in the JSON output)"]


def render_probe(probe: Probe) -> list[str]:
    """Write one probe as markdown: counts, ids, statement and plan."""
    verdict = "all expected rows" if not probe.missing else "MISSING ROWS"
    order = "matches" if probe.returned == probe.expected else "differs"
    lines = [
        f"### {probe.name}: {len(probe.returned)} of {len(probe.expected)} rows, "
        f"order {order} ({verdict})",
        "",
    ]
    lines += _id_lines("expected", probe.expected)
    lines += _id_lines("returned", probe.returned)
    lines += _id_lines("missing", probe.missing)
    lines += _id_lines("returned but not expected", probe.unexpected)
    lines += ["", "Statement:", "", "```sql", probe.statement, "```", "", "Plan:", ""]
    lines += ["```", *probe.plan, "```", ""]
    return lines


def render(reports: Sequence[ScenarioReport], identity: dict[str, Any]) -> str:
    """Write the reports as markdown."""
    lines = ["# SAV-52 synthetic vector-recall experiment", ""]
    lines += [f"- `{key}`: `{value}`" for key, value in identity.items()]
    lines.append("")
    if reports:
        lines += ["## Settings", ""]
        lines += [f"- `{key}`: `{value}`" for key, value in reports[0].settings.items()]
        lines.append("")
    for report in reports:
        lines += [f"## {report.name}", "", report.description, ""]
        lines += [f"- target saves: `{report.target_saves}`"]
        lines += [f"- {key}: `{value}`" for key, value in report.statistics.items()]
        lines.append("")
        for probe in report.probes:
            lines += render_probe(probe)
    return "\n".join(lines)


def to_json(reports: Sequence[ScenarioReport], identity: dict[str, Any]) -> str:
    """Write every report with its full id lists as JSON."""
    scenarios = []
    for report in reports:
        probes = [
            {
                **{key: value for key, value in asdict(probe).items() if key != "plan"},
                "plan": probe.plan,
                "missing": probe.missing,
                "unexpected": probe.unexpected,
            }
            for probe in report.probes
        ]
        scenarios.append({**asdict(report), "probes": probes})
    return json.dumps({"run": identity, "scenarios": scenarios}, default=str, indent=2)


def parse_arguments(arguments: Sequence[str]) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--neighbours", type=int, default=DEFAULT_NEIGHBOURS)
    parser.add_argument("--later-neighbours", type=int, default=DEFAULT_LATER_NEIGHBOURS)
    parser.add_argument("--scenario", action="append", choices=sorted(SCENARIOS))
    parser.add_argument("--json", type=Path, help="also write every id and plan to this file")
    return parser.parse_args(arguments)


async def main(arguments: Sequence[str]) -> int:
    """Run the chosen scenarios and print the markdown report."""
    options = parse_arguments(arguments)
    admin_url = os.environ.get(ADMIN_URL_VARIABLE)
    if not admin_url:
        sys.stderr.write(f"Set {ADMIN_URL_VARIABLE} to a throwaway Postgres server.\n")
        return 2
    volumes = Volumes(neighbours=options.neighbours, later=options.later_neighbours)
    identity = run_identity(volumes, arguments)
    reports = []
    with tempfile.TemporaryDirectory() as working_directory:
        for name in options.scenario or list(SCENARIOS):
            reports.append(
                await run_scenario(make_url(admin_url), name, volumes, Path(working_directory))
            )
    if options.json is not None:
        options.json.write_text(to_json(reports, identity) + "\n", encoding="utf-8")
    sys.stdout.write(render(reports, identity).rstrip() + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
