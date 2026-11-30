r"""A pytest plugin that records vector-ranking tests' actual plans and outcomes (SAV-52).

Load it with `-p scripts.investigations.sav52_pytest_probe`. For each test
function named by `--sav52-test` (repeatable; by default
`test_items_are_ranked_by_embedding_similarity`), it appends one JSON line per
run to `--sav52-log` with:

- `actual`: the plan of the first vector-ranking statement the test sends.
  While the test runs, the plugin listens to every SQLAlchemy engine. It
  captures the schema tests' ranking query (`SELECT saved_item.id,
  saved_item.embedding … saved_item.embedding <=> …`) or search's L0
  query (`SELECT saved_item.id, saved_item.status … saved_item.embedding <=> …`),
  and first runs `EXPLAIN (ANALYZE, BUFFERS)` of exactly that statement with
  exactly its parameters, on the same connection and in the same transaction,
  so planner settings the test made apply. The query only reads, so running it
  once more does not change what the test sees; this is instrumentation, and
  its timings are not the test's.
- `surrogate`: what was recorded before the test's transaction opened, on a
  separate connection: the table's statistics and the plan of `SELECT id …`
  for a random user. Records written before this plugin captured `actual`
  have only this part; it is not the test's plan.
- the git head, whether the worktree had changes, the pytest arguments, and
  the test's outcome with its complete failure output.

`--sav52-before` optionally runs one maintenance step on the shared test
database before the target test, to show cause and effect inside the suite:

- `analyze`: ANALYZE `saved_item`;
- `vacuum`: VACUUM it while nothing else holds it, so its empty pages are cut off;
- `vacuum-in-use`: VACUUM it while another transaction holds it, as a running
  test does, so its empty pages are kept.

It only touches the throwaway database the test run created. It changes no
test, fixture or assertion. See `docs/investigations/sav-52-ranking-findings.md`
for complete commands.
"""

import asyncio
import json
import subprocess
import uuid
from collections.abc import Generator, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import URL, event, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

RECORD_FORMAT = "sav52-probe/3"
TARGET_TEST = "test_items_are_ranked_by_embedding_similarity"
QUESTION = "[0.9,0.1,0,0,0,0,0,0]"
MAINTENANCE_CHOICES = ("none", "analyze", "vacuum", "vacuum-in-use")
# Parts of the SQL SQLAlchemy compiles for the test's ranking query.
TARGET_STATEMENT_PARTS = (
    "SELECT saved_item.id, saved_item.embedding",
    "WHERE saved_item.user_id =",
    "saved_item.embedding <=>",  # with or without the parentheses `.asc()` adds
)
# Parts of the SQL of search's L0 query (`HybridRetriever._find`).
APPLICATION_STATEMENT_PARTS = (
    "SELECT saved_item.id, saved_item.status",
    "saved_item.embedding <=>",
)
CAPTURED_STATEMENTS = {
    "test ranking": TARGET_STATEMENT_PARTS,
    "search L0": APPLICATION_STATEMENT_PARTS,
}
STATISTICS_QUERY = """
SELECT t.relpages, t.reltuples, i.relpages AS hnsw_relpages, i.reltuples AS hnsw_reltuples,
       pg_relation_size('saved_item') / current_setting('block_size')::int AS blocks,
       pg_relation_size('ix_saved_item_embedding') / current_setting('block_size')::int
           AS hnsw_blocks,
       s.n_live_tup, s.n_dead_tup, s.n_mod_since_analyze, s.n_ins_since_vacuum,
       s.last_vacuum, s.last_autovacuum, s.last_analyze, s.last_autoanalyze,
       s.vacuum_count, s.autovacuum_count, s.analyze_count, s.autoanalyze_count
FROM pg_class t, pg_class i, pg_stat_user_tables s
WHERE t.relname = 'saved_item' AND i.relname = 'ix_saved_item_embedding'
  AND s.relid = t.oid
"""
_RECORD_KEY = pytest.StashKey[dict[str, Any]]()


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add the plugin's options."""
    group = parser.getgroup("sav52", "SAV-52 vector-ranking probe")
    group.addoption("--sav52-log", default="sav52-probe.jsonl", help="JSON lines to append to")
    group.addoption("--sav52-before", default="none", choices=MAINTENANCE_CHOICES)
    group.addoption(
        "--sav52-test",
        action="append",
        default=None,
        help=f"test function to probe, repeatable (default: {TARGET_TEST})",
    )


async def _maintain(database_url: URL, step: str) -> None:
    engine = create_async_engine(database_url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as holder, engine.connect() as maintainer:
            if step == "vacuum-in-use":
                await holder.execute(text("BEGIN"))
                await holder.execute(text("SELECT count(*) FROM saved_item"))
            command = "ANALYZE saved_item" if step == "analyze" else "VACUUM saved_item"
            await maintainer.execute(text(command))
            if step == "vacuum-in-use":
                await holder.execute(text("ROLLBACK"))
    finally:
        await engine.dispose()


async def _observe_surrogate(database_url: URL) -> dict[str, Any]:
    """Read statistics and a stand-in query's plan before the test's transaction opens."""
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            statistics = (await connection.execute(text(STATISTICS_QUERY))).mappings().one()
            plan = await connection.execute(
                text(
                    "EXPLAIN SELECT id FROM saved_item WHERE user_id = :user_id "
                    "ORDER BY embedding <=> CAST(:question AS vector)"
                ),
                {"user_id": uuid.uuid4(), "question": QUESTION},
            )
            return {
                "observed_at": datetime.now(UTC).isoformat(),
                "statistics": {key: _jsonable(value) for key, value in statistics.items()},
                "plan": [row[0] for row in plan],
                "query": "SELECT id … random user_id, separate connection, before the test",
            }
    finally:
        await engine.dispose()


def _jsonable(value: object) -> object:
    return value.isoformat() if isinstance(value, datetime) else value


def git_output(directory: Path, *arguments: str) -> str:
    """Run a read-only git command in `directory` and return its output."""
    completed = subprocess.run(
        ["git", *arguments], cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def _run_identity(config: pytest.Config) -> dict[str, Any]:
    """Name the tree under test (pytest's root), which may not be this file's repository."""
    return {
        "rootpath": str(config.rootpath),
        "git_head": git_output(config.rootpath, "rev-parse", "HEAD"),
        "git_changes": git_output(config.rootpath, "status", "--short"),
        "pytest_args": list(config.invocation_params.args),
    }


@dataclass
class _ActualPlanCapture:
    """Plans the test's own ranking statement on its connection, right before it runs."""

    record: dict[str, Any] = field(default_factory=dict)

    def __call__(
        self,
        connection: Connection,
        _cursor: object,
        statement: str,
        parameters: Sequence[object],  # the driver's own form: a tuple for asyncpg
        _context: object,
        _executemany: bool,
    ) -> None:
        if "actual" in self.record:
            return
        kind = next(
            (
                name
                for name, parts in CAPTURED_STATEMENTS.items()
                if all(part in statement for part in parts)
            ),
            None,
        )
        if kind is None:
            return
        actual: dict[str, Any] = {
            "observed_at": datetime.now(UTC).isoformat(),
            "kind": kind,
            "statement": statement,
            "parameters": [str(value) for value in parameters],
        }
        cursor = connection.connection.cursor()
        try:
            cursor.execute(f"EXPLAIN (ANALYZE, BUFFERS) {statement}", parameters)
            actual["plan"] = [row[0] for row in cursor.fetchall()]
        except Exception as error:  # noqa: BLE001 - a probe must never change the test's outcome
            actual["error"] = f"{type(error).__name__}: {error}"
        finally:
            cursor.close()
        self.record["actual"] = actual


@pytest.fixture(autouse=True)
def sav52_probe(request: pytest.FixtureRequest) -> Iterator[None]:
    """Record the surrogate view before the target test and capture its actual plan during it.

    Autouse fixtures are set up before the test's own fixtures, so the
    surrogate is read before `db_session` opens the test's transaction, and the
    listener is in place when the test sends its query.
    """
    probed = request.config.getoption("--sav52-test") or [TARGET_TEST]
    if getattr(request.node, "originalname", request.node.name) not in probed:
        yield
        return
    database_url: URL = request.getfixturevalue("migrated_database_url")
    step = request.config.getoption("--sav52-before")
    if step != "none":
        asyncio.run(_maintain(database_url, step))
    record: dict[str, Any] = {
        "format": RECORD_FORMAT,
        "test": request.node.nodeid,
        "before": step,
    }
    record.update(_run_identity(request.config))
    record["surrogate"] = asyncio.run(_observe_surrogate(database_url))
    request.node.stash[_RECORD_KEY] = record
    capture = _ActualPlanCapture(record)
    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, Any, None]:
    """Append the record with the target test's outcome once its call phase is reported."""
    outcome = yield
    record = item.stash.get(_RECORD_KEY, None)
    if record is None or call.when != "call":
        return
    report: pytest.TestReport = outcome.get_result()
    record["outcome"] = report.outcome
    record["failure"] = str(report.longrepr) if report.failed else None
    log = Path(item.config.getoption("--sav52-log"))
    with log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record) + "\n")
