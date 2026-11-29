"""Check whether a user-filtered vector query can lose that user's own saves (SAV-52).

Every scenario runs in a new throwaway database on the server named by
`TEST_DATABASE_ADMIN_URL`, migrated like the test suite's (8-dimensional
embeddings), and dropped afterwards. All users, posts and vectors are
synthetic. Nothing is read from or written to any other database.

For each scenario the script adds one target user with two saves, in one
uncommitted transaction as `test_items_are_ranked_by_embedding_similarity`
does, and records:

- the plan and rows of that test's query, against an exact reference that
  ranks the user's rows after filtering them (a materialized CTE the index
  cannot serve);
- the same query with the planner pushed onto the HNSW index;
- the application's own L0 query, captured from `HybridRetriever.search`,
  with its plan, natural and pushed onto the index;
- candidate fixes, applied only inside this throwaway transaction.

    TEST_DATABASE_ADMIN_URL=postgresql+asyncpg://user:pass@localhost:5432/postgres \
        python -m scripts.investigations.sav52_vector_recall > report.md
"""

import argparse
import asyncio
import os
import random
import sys
import tempfile
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import URL, event, make_url, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.agent.search.fallback import FallbackLevel
from app.agent.search.query import SearchQuery
from tests.agent.retrieval_support import MappedEmbedder, build_retriever
from tests.database import (
    ADMIN_URL_VARIABLE,
    TEST_EMBEDDING_DIMENSION,
    create_database,
    drop_database,
    run_alembic,
)

# The test's question vector, close to axis 0 and far from axis 1.
TEST_QUESTION = [0.9, 0.1, *([0.0] * (TEST_EMBEDDING_DIMENSION - 2))]
QUERY_TEXT = "synthetic question"
DEFAULT_NEIGHBOURS = 2000
DEFAULT_LATER_NEIGHBOURS = 100
NEIGHBOUR_SEED = 52
OTHER_USER_COUNT = 400
HEAVY_USER_COUNT = 3
# Planner switches that leave the HNSW index as the only way to produce the order.
FORCE_HNSW = (
    "SET LOCAL enable_seqscan = off",
    "SET LOCAL enable_bitmapscan = off",
    "SET LOCAL enable_sort = off",
)
TEST_QUERY = (
    "SELECT id FROM saved_item WHERE user_id = :user_id "
    "ORDER BY embedding <=> CAST(:question AS vector)"
)
REFERENCE_QUERY = (
    "WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) "
    "SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)"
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


@dataclass
class Probe:
    """What one query returned, and how Postgres ran it."""

    name: str
    plan: list[str]
    returned: list[uuid.UUID]
    expected: list[uuid.UUID]

    @property
    def missing(self) -> list[uuid.UUID]:
        """The expected rows the query did not return."""
        return [item_id for item_id in self.expected if item_id not in self.returned]


@dataclass
class ScenarioReport:
    """Everything recorded for one scenario."""

    name: str
    description: str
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


async def add_users(connection: AsyncConnection, count: int, label: str) -> list[uuid.UUID]:
    """Add synthetic users and return their ids."""
    user_ids = [uuid.uuid4() for _ in range(count)]
    await connection.execute(
        text('INSERT INTO "user" (id, display_name) VALUES (:id, :name)'),
        [{"id": user_id, "name": label} for user_id in user_ids],
    )
    return user_ids


async def add_neighbours(
    connection: AsyncConnection, owners: Sequence[uuid.UUID], count: int
) -> None:
    """Add fully indexed saves of other users with vectors next to the question."""
    rows = [
        {
            "user_id": owners[index % len(owners)],
            "post_id": f"neighbour-{index}",
            "embedding": vector,
        }
        for index, vector in enumerate(neighbour_vectors(count))
    ]
    await connection.execute(
        text(
            "INSERT INTO saved_item (user_id, platform, platform_post_id, post_url, media_type, "
            "status, embedding) VALUES (:user_id, 'instagram', :post_id, 'https://example.test/p', "
            "'reel', 'done', CAST(:embedding AS vector))"
        ),
        rows,
    )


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


async def committed_many_users(engine: AsyncEngine, volumes: Volumes) -> None:
    """Live neighbours spread over many other users, analyzed."""
    async with engine.begin() as connection:
        owners = await add_users(connection, OTHER_USER_COUNT, "other user")
        await add_neighbours(connection, owners, volumes.neighbours)
    await maintain(engine, "ANALYZE saved_item")


async def committed_heavy_users(engine: AsyncEngine, volumes: Volumes) -> None:
    """Live neighbours owned by a few heavy users, analyzed."""
    async with engine.begin() as connection:
        owners = await add_users(connection, HEAVY_USER_COUNT, "heavy user")
        await add_neighbours(connection, owners, volumes.neighbours)
    await maintain(engine, "ANALYZE saved_item")


SCENARIOS: dict[str, tuple[str, Setup]] = {
    "fresh": ("A new migrated database with only the target's two saves.", no_setup),
    "dead-neighbours": (
        "Neighbouring saves of another user inserted and rolled back (dead tuples), "
        "no VACUUM or ANALYZE.",
        rolled_back_neighbours,
    ),
    "dead-neighbours-vacuumed": (
        "As dead-neighbours, then VACUUM (what autovacuum does after the rollbacks).",
        rolled_back_then_vacuumed,
    ),
    "dead-neighbours-analyzed": (
        "As dead-neighbours, then ANALYZE.",
        rolled_back_then_analyzed,
    ),
    "vacuumed-then-more-dead": (
        "Dead neighbours, VACUUM (table emptied and truncated), then later neighbours "
        "inserted and rolled back.",
        vacuumed_then_more_dead,
    ),
    "vacuumed-in-use-then-more-dead": (
        "Dead neighbours, VACUUM while another transaction holds a lock on the table "
        "(empty pages kept), then later neighbours inserted and rolled back.",
        vacuumed_in_use_then_more_dead,
    ),
    "live-many-users": (
        f"Neighbouring saves committed for {OTHER_USER_COUNT} other users, then ANALYZE.",
        committed_many_users,
    ),
    "live-heavy-users": (
        f"Neighbouring saves committed for {HEAVY_USER_COUNT} other users, then ANALYZE.",
        committed_heavy_users,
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
    settings = {
        name: str(
            (
                await connection.execute(
                    text("SELECT current_setting(:name, true)"), {"name": name}
                )
            ).scalar_one()
        )
        for name in names
    }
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


async def explain(
    connection: AsyncConnection, statement: str, parameters: dict[str, Any] | tuple[Any, ...]
) -> list[str]:
    """Return the plan Postgres picks for a statement, without running it."""
    if isinstance(parameters, tuple):
        rows = await connection.exec_driver_sql(f"EXPLAIN {statement}", parameters)
    else:
        rows = await connection.execute(text(f"EXPLAIN {statement}"), parameters)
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


async def probe_test_query(
    connection: AsyncConnection, name: str, user_id: uuid.UUID, expected: list[uuid.UUID]
) -> Probe:
    """Run the ranking test's query and compare it with the expected order."""
    parameters = {"user_id": user_id, "question": vector_literal(TEST_QUESTION)}
    plan = await explain(connection, TEST_QUERY, parameters)
    returned = list((await connection.execute(text(TEST_QUERY), parameters)).scalars())
    return Probe(name=name, plan=plan, returned=returned, expected=expected)


async def probe_reference(
    connection: AsyncConnection, user_id: uuid.UUID, expected: list[uuid.UUID]
) -> Probe:
    """Rank the user's rows after filtering them, which is exact by construction."""
    parameters = {"user_id": user_id, "question": vector_literal(TEST_QUESTION)}
    plan = await explain(connection, REFERENCE_QUERY, parameters)
    returned = list((await connection.execute(text(REFERENCE_QUERY), parameters)).scalars())
    return Probe(name="exact reference", plan=plan, returned=returned, expected=expected)


@dataclass
class CapturedStatement:
    """The application's vector query, as sent to the driver."""

    statement: str = ""
    parameters: tuple[Any, ...] = ()


async def probe_application(
    connection: AsyncConnection, name: str, user_id: uuid.UUID, expected: list[uuid.UUID]
) -> Probe:
    """Run `HybridRetriever.search` and record its L0 vector query, plan and hits."""
    captured = CapturedStatement()

    def capture(
        _connection: object,
        _cursor: object,
        statement: str,
        parameters: tuple[Any, ...],
        _context: object,
        _executemany: bool,
    ) -> None:
        if "<=>" in statement and "saved_item.embedding" in statement and not captured.statement:
            captured.statement = statement
            captured.parameters = parameters

    sync_engine = connection.sync_engine
    event.listen(sync_engine, "before_cursor_execute", capture)
    try:
        retriever = build_retriever(embedder=MappedEmbedder(axes={QUERY_TEXT: 0}))
        async with AsyncSession(bind=connection, join_transaction_mode="create_savepoint") as s:
            result = await retriever.search(s, SearchQuery(user_id=user_id, text=QUERY_TEXT))
    finally:
        event.remove(sync_engine, "before_cursor_execute", capture)
    plan = await explain(connection, captured.statement, captured.parameters)
    returned = [hit.item_id for hit in result.hits if hit.level is FallbackLevel.NORMAL]
    return Probe(name=name, plan=plan, returned=returned, expected=expected)


async def add_target(connection: AsyncConnection) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """Add the target user's two saves as the ranking test does; return the expected order."""
    (user_id,) = await add_users(connection, 1, "target user")
    ids = {"similar": uuid.uuid4(), "different": uuid.uuid4()}
    await connection.execute(
        text(
            "INSERT INTO saved_item (id, user_id, platform, platform_post_id, post_url, "
            "media_type, status, embedding) VALUES (:id, :user_id, 'instagram', :post_id, "
            "'https://example.test/p', 'reel', 'done', CAST(:embedding AS vector))"
        ),
        [
            {
                "id": ids["different"],
                "user_id": user_id,
                "post_id": "target-different",
                "embedding": vector_literal(unit_vector(1)),
            },
            {
                "id": ids["similar"],
                "user_id": user_id,
                "post_id": "target-similar",
                "embedding": vector_literal(unit_vector(0)),
            },
        ],
    )
    return user_id, [ids["similar"], ids["different"]]


async def probe_scenario(engine: AsyncEngine, report: ScenarioReport) -> None:
    """Add the target's saves in one transaction, run every probe, then roll back."""
    async with engine.connect() as connection:
        transaction = await connection.begin()
        try:
            report.settings = await read_settings(connection)
            user_id, expected = await add_target(connection)
            report.statistics = await read_statistics(connection)
            report.probes.append(await probe_reference(connection, user_id, expected))
            report.probes.append(
                await probe_test_query(connection, "test query", user_id, expected)
            )
            report.probes.append(
                await run_with(
                    connection,
                    FORCE_HNSW,
                    lambda: probe_test_query(
                        connection, "test query, HNSW forced", user_id, expected
                    ),
                )
            )
            report.probes.append(
                await run_with(
                    connection,
                    (*FORCE_HNSW, "SET LOCAL hnsw.iterative_scan = strict_order"),
                    lambda: probe_test_query(
                        connection,
                        "test query, HNSW forced, iterative_scan=strict_order",
                        user_id,
                        expected,
                    ),
                )
            )
            report.probes.append(
                await probe_application(connection, "application L0", user_id, expected)
            )
            report.probes.append(
                await run_with(
                    connection,
                    FORCE_HNSW,
                    lambda: probe_application(
                        connection, "application L0, HNSW forced", user_id, expected
                    ),
                )
            )
        finally:
            await transaction.rollback()


async def run_scenario(
    admin_url: URL, name: str, volumes: Volumes, working_directory: Path
) -> ScenarioReport:
    """Create, migrate and set up a throwaway database, probe it and drop it."""
    description, setup = SCENARIOS[name]
    report = ScenarioReport(name=name, description=description)
    database_url = await asyncio.to_thread(create_database, admin_url)
    try:
        await asyncio.to_thread(run_alembic, database_url, working_directory, "upgrade", "head")
        engine = create_async_engine(database_url, poolclass=NullPool)
        try:
            await setup(engine, volumes)
            await probe_scenario(engine, report)
        finally:
            await engine.dispose()
    finally:
        await asyncio.to_thread(drop_database, admin_url, database_url)
    return report


def render(reports: Sequence[ScenarioReport], volumes: Volumes) -> str:
    """Write the reports as markdown."""
    lines = [
        f"# SAV-52 synthetic vector-recall experiment ({volumes.neighbours} neighbours, "
        f"{volumes.later} later)",
        "",
    ]
    if reports:
        lines += ["## Settings", ""]
        lines += [f"- `{key}`: `{value}`" for key, value in reports[0].settings.items()]
        lines.append("")
    for report in reports:
        lines += [f"## {report.name}", "", report.description, ""]
        lines += [f"- {key}: `{value}`" for key, value in report.statistics.items()]
        lines.append("")
        for probe in report.probes:
            verdict = "all expected rows" if not probe.missing else "MISSING ROWS"
            lines.append(
                f"### {probe.name}: {len(probe.returned)} of {len(probe.expected)} rows, "
                f"order {'matches' if probe.returned == probe.expected else 'differs'} "
                f"({verdict})"
            )
            lines += ["", "```", *probe.plan, "```", ""]
    return "\n".join(lines)


def parse_arguments(arguments: Sequence[str]) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--neighbours", type=int, default=DEFAULT_NEIGHBOURS)
    parser.add_argument("--later-neighbours", type=int, default=DEFAULT_LATER_NEIGHBOURS)
    parser.add_argument("--scenario", action="append", choices=sorted(SCENARIOS))
    return parser.parse_args(arguments)


async def main(arguments: Sequence[str]) -> int:
    """Run the chosen scenarios and print the markdown report."""
    options = parse_arguments(arguments)
    admin_url = os.environ.get(ADMIN_URL_VARIABLE)
    if not admin_url:
        sys.stderr.write(f"Set {ADMIN_URL_VARIABLE} to a throwaway Postgres server.\n")
        return 2
    volumes = Volumes(neighbours=options.neighbours, later=options.later_neighbours)
    reports = []
    with tempfile.TemporaryDirectory() as working_directory:
        for name in options.scenario or list(SCENARIOS):
            reports.append(
                await run_scenario(make_url(admin_url), name, volumes, Path(working_directory))
            )
    sys.stdout.write(render(reports, volumes) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
