# SAV-52 round 0: historical evidence (29 Nov 2026)

These files are the synthetic outputs that survived the first investigation round, copied as they were written, except that a trailing blank line was removed from the two experiment files so git's whitespace check passes. Nothing here was reconstructed or edited. They were produced by code older than this directory's commit, so read them with the caveats below. Round 1 regenerates the evidence with the corrected scripts (see the report).

All runs used this ticket's own Compose Postgres (16.16, pgvector 0.8.7) at `127.0.0.1:55452` and Redis at `127.0.0.1:56452`, with the dummy environment in the report. Times are UTC.

## Files and what produced them

### Suite probe records (`*.jsonl`)

One JSON line per run of `tests/db/test_db_schema.py::test_items_are_ranked_by_embedding_similarity` inside the sequence `tests/adapters tests/agent tests/api tests/config tests/db`. Each line has `before` (the `--sav52-before` step), `observed_at`, `statistics`, `plan`, `hnsw.ef_search`, `outcome` and, for failures, the complete pytest failure text in `failure`.

**The `plan` and `statistics` in these records are surrogate observations, not the test's plan.** They were read on a separate connection *before* the test's transaction opened, and the plan is of `SELECT id FROM saved_item WHERE user_id = <random uuid> ORDER BY embedding <=> '[0.9,0.1,0,0,0,0,0,0]'`. The test selects `id, embedding` for its own user after flushing two rows. Row width, the flushed rows and any statistics change in between can change the plan. These records do not contain the git SHA or the command; the mapping below comes from the shell commands of that session.

| File | Lines | Tree under test | Plugin version | Command |
|---|---|---|---|---|
| `suite-probe-base.jsonl` | 1–8 (observed 16:10:36–16:16:57) | worktree at `2b3e84c7575072b6c0f1d573167d231b85d40efd` plus the uncommitted plugin | first version: a `pytest_runtest_setup` hook, never committed | A, with `--sav52-before` as the line's `before` field |
| `suite-probe-base.jsonl` | 9–11 (16:25:37–16:26:40) | the same | second version: an autouse fixture, identical to the one committed in `ab6d479` | A plus `-W error::pytest.PytestDeprecationWarning` |
| `suite-probe-sav50-head.jsonl` | 1–4 (16:21:42–16:23:12) | temporary detached worktree at `ee469d92cbafeb50626056b2bb1d1594cd2a05d7`, removed afterwards | first version, copied to a temporary directory | B |
| `suite-probe-base-autovacuum-log.jsonl` | 1–3 (16:29:51–16:31:01) | worktree at `2b3e84c` plus the uncommitted plugin | second version | A, with autovacuum logging on (below) |

Command A (from the worktree root):

```bash
TEST_DATABASE_ADMIN_URL=postgresql+asyncpg://savely:sav52-synthetic@localhost:55452/postgres \
TEST_REDIS_URL=redis://localhost:56452/0 \
.venv/bin/python -m pytest -p no:cacheprovider -p scripts.investigations.sav52_pytest_probe \
  --sav52-log /tmp/sav52-alembic/probe.jsonl \
  tests/adapters tests/agent tests/api tests/config tests/db -q
```

Command B (from the temporary SAV-50 worktree, with this worktree's `.venv`; the plugin was copied to `/tmp/sav52-alembic/plugin/sav52_pytest_probe.py`):

```bash
PYTHONPATH=/tmp/sav52-alembic/plugin \
TEST_DATABASE_ADMIN_URL=postgresql+asyncpg://savely:sav52-synthetic@localhost:55452/postgres \
TEST_REDIS_URL=redis://localhost:56452/0 \
/Users/muhammederbay/Documents/Work/Personal_projects/SavedAgents-worktrees/sav-52-vector-ranking-investigation/.venv/bin/python \
  -m pytest -p no:cacheprovider -p sav52_pytest_probe --sav52-log /tmp/sav52-alembic/probe-sav50.jsonl \
  tests/adapters tests/agent tests/api tests/config tests/db -q
```

### Autovacuum log (`autovacuum-log.txt`)

`docker logs --since 2026-11-29T16:29:00Z savedagent-sav-52-vector-ranking-investigation-db-1`, filtered to the automatic vacuums of `saved_item`. It was taken after `ALTER SYSTEM SET log_autovacuum_min_duration = 0` and `SELECT pg_reload_conf()` on this ticket's server only; the setting was reset afterwards. It holds one vacuum per run of `suite-probe-base-autovacuum-log.jsonl`, in the same order:

| Vacuum logged | Its database | Probe line | Outcome |
|---|---|---|---|
| 16:29:31 `pages: 94 removed, 0 remain` | `savely_test_793e4a…` | 1 (16:29:51) | passed |
| 16:30:01 `pages: 0 removed, 25 remain` | `savely_test_0d0d5d…` | 2 (16:30:27) | failed |
| 16:30:36 `pages: 22 removed, 0 remain` | `savely_test_a3b064…` | 3 (16:31:01) | passed |

The pairing is by time order: each run created its own test database, and each vacuum came 20–26 seconds before its run's probe line.

### Standalone experiment (`experiment-*.md`)

Output of `scripts/investigations/sav52_vector_recall.py` as committed in `ab6d47936b26e31ff06886d70f3282914077b947` (the file did not change between these runs at about 16:28 and that commit):

```bash
TEST_DATABASE_ADMIN_URL=postgresql+asyncpg://savely:sav52-synthetic@localhost:55452/postgres \
  .venv/bin/python -m scripts.investigations.sav52_vector_recall > experiment-2000-neighbours-100-later.md
TEST_DATABASE_ADMIN_URL=postgresql+asyncpg://savely:sav52-synthetic@localhost:55452/postgres \
  .venv/bin/python -m scripts.investigations.sav52_vector_recall \
  --scenario vacuumed-in-use-then-more-dead --later-neighbours 40 > experiment-2000-neighbours-40-later.md
```

Caveats of that version: its "test query" was `SELECT id …` written by hand, not the test's `SELECT id, embedding` built with SQLAlchemy; its plans are plain `EXPLAIN`; it prints counts, not ids.

## Output that was lost

These existed only in the terminal or under `/tmp/sav52-alembic/`, which was deleted at the end of round 0. The report's statements that rest on them are marked as such; they are not reconstructed here.

- **The pytest console output of every run**, including the complete output of the full-suite run at `ab6d479` (only its summary `1 failed, 1898 passed, 48 skipped in 104.61s` and the line `FAILED tests/pipeline/test_worker_deadline.py::test_a_start_stalled_by_the_owners_lock_is_retried_before_arq_cancels_it` were seen).
- Three sequence runs that wrote no probe line: the first run, stopped by `-x` at the retrieval-speed failure (its last lines showed a median of 0.2292 s), and two runs at 16:23 and 16:24 in which the plugin's deprecation warning, made an error by `-W`, stopped the target test in setup.
- The name of the other test that failed in the `vacuum-in-use` control run (line 7 of `suite-probe-base.jsonl`).
- The retrieval-speed failure outputs of the runs at 16:24 and 16:30.
- The early hand-run `psql` probes, and the earlier, superseded outputs of the experiment script.
- The `EXPLAIN ANALYZE` output behind "0.198 ms for 600 saves among 20,600 rows", and the "0 of 600 / 12 of 600" forced-index counts. They came from a hand-run `psql` session, not from a committed script. Round 1's `scale-live-many-users` scenario regenerates them.
- No file was attached to any issue comment: every attachment upload failed on the platform.
