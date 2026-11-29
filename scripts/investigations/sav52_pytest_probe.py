r"""A pytest plugin that records why the vector-ranking test picked its plan (SAV-52).

Load it with `-p scripts.investigations.sav52_pytest_probe`. Right before
`test_items_are_ranked_by_embedding_similarity` opens its transaction, it reads the shared
test database's statistics for `saved_item` (what the planner believes and what
autovacuum did) and the plan Postgres picks for the test's query, and appends
them with the test's outcome as one JSON line to `--sav52-log`.

`--sav52-before` optionally runs one maintenance step on the shared test
database first, to show cause and effect inside the real suite:

- `analyze`: ANALYZE `saved_item`;
- `vacuum`: VACUUM it while nothing else holds it, so its empty pages are cut off;
- `vacuum-in-use`: VACUUM it while another transaction holds it, as a running
  test does, so its empty pages are kept.

It only touches the throwaway database the test run created. It changes no
test, fixture or assertion.

    pytest -p scripts.investigations.sav52_pytest_probe --sav52-log probe.jsonl \\
        --sav52-before vacuum-in-use tests/adapters tests/agent tests/api tests/config tests/db
"""

import asyncio
import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

TARGET_TEST = "test_items_are_ranked_by_embedding_similarity"
QUESTION = "[0.9,0.1,0,0,0,0,0,0]"
MAINTENANCE_CHOICES = ("none", "analyze", "vacuum", "vacuum-in-use")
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


async def _observe(database_url: URL) -> dict[str, Any]:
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
            ef_search = await connection.execute(
                text("SELECT current_setting('hnsw.ef_search', true)")
            )
            return {
                "statistics": {key: _jsonable(value) for key, value in statistics.items()},
                "plan": [row[0] for row in plan],
                "hnsw.ef_search": ef_search.scalar_one(),
            }
    finally:
        await engine.dispose()


def _jsonable(value: object) -> object:
    return value.isoformat() if isinstance(value, datetime) else value


@pytest.fixture(autouse=True)
def sav52_probe(request: pytest.FixtureRequest) -> None:
    """Run the chosen maintenance step and record the planner's view before the target test.

    Autouse fixtures are set up before the test's own fixtures, so this runs
    before `db_session` opens the test's transaction.
    """
    if request.node.name != TARGET_TEST:
        return
    database_url: URL = request.getfixturevalue("migrated_database_url")
    step = request.config.getoption("--sav52-before")
    if step != "none":
        asyncio.run(_maintain(database_url, step))
    record = {"observed_at": datetime.now(UTC).isoformat(), "before": step}
    record.update(asyncio.run(_observe(database_url)))
    request.node.stash[_RECORD_KEY] = record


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
