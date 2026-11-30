# SAV-52: missing rows in user-filtered vector ranking

Status: findings, and the small fix Muhammed approved on 30 Nov 2026 (see [Fix](#fix-approved-30-nov-2026)): the schema test ranks like search with a regression test, search gets an exact-order and user-isolation guard, and ADR 0014 is clarified. The index stays. No production code, query, index, migration, fixture or architecture text is changed.

All data is synthetic. No real save, caption, transcript or user was read.

**Evidence rounds.**
- **Round 1** is the primary evidence: 29 Nov 2026, 17:36–17:52 UTC, scripts as committed in `582d0ebbc4aeb97749891d00369eb566edc25835`. It ran in the one slot Jarvis granted, each step once, with no retries. Its complete outputs, commands, SHAs and runner checks are in [`sav-52-evidence/round-1/`](sav-52-evidence/round-1/README.md).
- **Round 0** is the first investigation (scripts as in `ab6d479`), kept as history. What survived is in [`sav-52-evidence/round-0-historical/`](sav-52-evidence/round-0-historical/README.md), with what produced each file and what was lost.

Numbers below are round 1 unless labelled round 0.

## Summary

- **Mechanism (controlled evidence).** In throwaway databases, the ranking test's own query, `select(SavedItem.id, SavedItem.embedding)` filtered by user and ordered by `embedding <=> question` alone, ran as an HNSW index scan whenever the planner believed `saved_item` had pages but no rows (`relpages > 0`, `reltuples = 0`).
  - That scan takes the `hnsw.ef_search` (40) nearest graph entries first and applies `user_id = …` afterwards.
  - When dead entries of rolled-back rows, or other users' rows, were nearer to the question than the user's own rows, the user's rows were not returned: 0 of 2 with 2,000 dead neighbours, and **1 of 2 with 40 later dead neighbours**, the test's exact symptom.
  - With a plan that filters by user first, the same data returned both rows. Round 0 found the same with a hand-written `SELECT id`.
- **What the suite showed (instrumented observations).** In the sequence `tests/adapters tests/agent tests/api tests/config tests/db` at `582d0eb` (the base's application and tests), the ranking test failed in **2 of 10** runs.
  - The probe recorded the test's **actual** statement and its `EXPLAIN (ANALYZE, BUFFERS)` plan, run on the test's connection just before the test ran it (instrumented: one extra read-only execution).
  - Both failures used `Index Scan using ix_saved_item_embedding` and returned 1 row. The 7 runs whose actual plan sorted the user's rows all passed. One run used the HNSW scan and still returned both rows.
  - Each HNSW run followed an autovacuum that kept its empty pages (`pages: 0 removed, 100 / 27 / 11 remain`), and each Sort run followed one that removed them.
  - At SAV-50's head the test passed 4 of 4 times in round 1; round 0 had seen 3 of 4 fail. Its frequency varies with autovacuum timing.
  - The full suite, run once without the probe, also failed this test.
- **Production search: no bug found.** The application's L0 query orders by `distance, saved_at DESC, id`. On Postgres 16.16 the planner never used the HNSW index for it, even when pushed towards it, and it returned exactly the expected ids in every scenario, including 600 target saves among 20,000 neighbours. **No production search/recall bug was found.**
  - The risk is latent: the same 600 saves queried with distance alone and the index pushed returned **0 of 600** (14 of 600 with `hnsw.iterative_scan = strict_order`).
  - ADR 0014's "exact at Phase 1" claim is not enforced by anything.
- **SAV-49:** no evidence connects them (see [Relationship to SAV-49](#relationship-to-sav-49)).

## Investigated code

| | SHA |
|---|---|
| Base (`origin/main`) | `2b3e84c7575072b6c0f1d573167d231b85d40efd` |
| SAV-50 head | `ee469d92cbafeb50626056b2bb1d1594cd2a05d7` (base is its ancestor) |

`git diff --stat 2b3e84c ee469d92` touches only `app/models/`, `docs/decisions/0010-model-clients.md`, `tests/fixtures/openrouter/`, `tests/live/` and `tests/models/`. No database, search or schema-test file differs, and nothing that runs in the sequence above differs. This branch adds only `docs/investigations/` and `scripts/investigations/`, so the application and tests at its head are the base's.

## Environment

- Mac: Apple M3, 8 cores, 24 GB RAM, macOS 27.0.1. Docker 29.8.2.
- Postgres 16.16 (Debian 16.16-1.pgdg12+1) from `docker/postgres`, the same image and version the local app stack runs. pgvector 0.8.7, PostGIS 3.7.0.
- pgvector defaults: `hnsw.ef_search = 40`, `hnsw.iterative_scan = off`, `hnsw.max_scan_tuples = 20000`. Index `USING hnsw (embedding vector_cosine_ops)` with default `m = 16`, `ef_construction = 64`. Planner: `random_page_cost = 4`, `work_mem = 4MB`; `autovacuum = on`, `autovacuum_naptime = 1min`.
- Python 3.12.15, pytest 9.2.0, pytest-asyncio 1.5.0, SQLAlchemy 2.1.9, asyncpg 0.32.0.
- Round 0 suite runs: 1-minute load average 2.2–5.3, `memory_pressure` 41–43 % free, swap 8.2–8.8 GB used of 9–10 GB.
- Round 1 (the same Mac, versions and settings, recorded in `round-1/environment.txt`): 1-minute load average 2.8–5.4, `memory_pressure` 36–43 % free, swap about 8.7 GB used of 10 GB (per step in `round-1/occupancy.log`).
- One pytest process at a time in both rounds; no other process was stopped.

## How to reproduce (complete commands, no `.env`)

Run from the worktree. Every value below is a dummy for this ticket's own throwaway Compose project. `--env-file /dev/null` makes Compose ignore any `.env`; the worktree has none.

**Before running any pytest, mutation or database batch on the shared Mac:** the slot must be scheduled by Jarvis, and both checks must be empty. An empty list does not cancel someone else's reservation.

```bash
pgrep -fl -- '(^|[ /])pytest( |$)|-m pytest|(^|[ /])mutmut( |$)'
docker ps --format '{{.Names}} {{.Command}}' | grep -iE 'pytest|mutmut'
```

(A plain `pgrep -fl pytest` also matches unrelated commands that only mention a file named `…pytest…`; round 1 hit one.)

Setup:

```bash
cd /Users/muhammederbay/Documents/Work/Personal_projects/SavedAgents-worktrees/sav-52-vector-ranking-investigation
uv venv --python 3.12
uv pip install -e ".[dev]"
export COMPOSE_PROJECT=savedagent-sav-52-vector-ranking-investigation
export POSTGRES_USER=savely POSTGRES_PASSWORD=sav52-synthetic POSTGRES_DB=savely \
  POSTGRES_PORT=55452 REDIS_PORT=56452 API_PORT=58452 LOG_LEVEL=INFO EMBEDDING_DIMENSION=8 \
  META_APP_SECRET=synthetic META_WEBHOOK_VERIFY_TOKEN=synthetic \
  COLLECTION_HINT_WINDOW_SECONDS=30 INGESTION_STATE_TTL_SECONDS=3600
docker compose --env-file /dev/null -p "$COMPOSE_PROJECT" up --build --detach --wait db redis
export TEST_DATABASE_ADMIN_URL=postgresql+asyncpg://savely:sav52-synthetic@localhost:55452/postgres
export TEST_REDIS_URL=redis://localhost:56452/0
export DB_CONTAINER="$COMPOSE_PROJECT-db-1"
export OUT=docs/investigations/sav-52-evidence/round-1
mkdir -p "$OUT"
```

Standalone experiment (every scenario, including `scale-live-many-users` with 600 target saves among 20,000 neighbours), then the 40-later-neighbours variant:

```bash
.venv/bin/python -m scripts.investigations.sav52_vector_recall \
  --json "$OUT/experiment-2000-neighbours-100-later.json" \
  > "$OUT/experiment-2000-neighbours-100-later.md"
.venv/bin/python -m scripts.investigations.sav52_vector_recall \
  --scenario vacuumed-in-use-then-more-dead --later-neighbours 40 \
  --json "$OUT/experiment-2000-neighbours-40-later.json" \
  > "$OUT/experiment-2000-neighbours-40-later.md"
```

The ranking test alone, three times:

```bash
for run in 1 2 3; do
  .venv/bin/python -m pytest -p no:cacheprovider -p scripts.investigations.sav52_pytest_probe \
    --sav52-log "$OUT/alone-probe.jsonl" \
    tests/db/test_db_schema.py::test_items_are_ranked_by_embedding_similarity \
    > "$OUT/alone-run-$run.log" 2>&1
done
```

The preceding sequence, with autovacuum logging on for this server only. Ten runs with no extra step, then the controls:

```bash
docker exec "$DB_CONTAINER" psql -U savely -d postgres \
  -c "ALTER SYSTEM SET log_autovacuum_min_duration = 0" -c "SELECT pg_reload_conf()"
export LOG_SINCE=$(date -u +%Y-%m-%dT%H:%M:%SZ)
run_sequence() {  # $1: label, $2: --sav52-before step
  .venv/bin/python -m pytest -p no:cacheprovider -p scripts.investigations.sav52_pytest_probe \
    --sav52-log "$OUT/suite-probe.jsonl" --sav52-before "$2" \
    tests/adapters tests/agent tests/api tests/config tests/db -q \
    > "$OUT/suite-run-$1.log" 2>&1
}
for run in 01 02 03 04 05 06 07 08 09 10; do run_sequence "none-$run" none; done
run_sequence vacuum-1 vacuum
run_sequence vacuum-2 vacuum
run_sequence analyze-1 analyze
run_sequence vacuum-in-use-1 vacuum-in-use
docker logs --since "$LOG_SINCE" "$DB_CONTAINER" > "$OUT/postgres-log.txt" 2>&1
docker exec "$DB_CONTAINER" psql -U savely -d postgres \
  -c "ALTER SYSTEM RESET log_autovacuum_min_duration" -c "SELECT pg_reload_conf()"
```

The same sequence at SAV-50's head, four times, in a temporary detached worktree. The plugin is copied out because that tree has no `scripts/investigations/`:

```bash
export SAV50=/Users/muhammederbay/Documents/Work/Personal_projects/SavedAgents-worktrees/sav-52-probe-sav50-head
export MAIN=/Users/muhammederbay/Documents/Work/Personal_projects/Instgram_filter_agent
export HERE=$PWD PLUGIN_DIR=$(mktemp -d)
cp scripts/investigations/sav52_pytest_probe.py "$PLUGIN_DIR/"
git -C "$MAIN" worktree add --detach "$SAV50" ee469d92cbafeb50626056b2bb1d1594cd2a05d7
for run in 1 2 3 4; do
  (cd "$SAV50" && PYTHONPATH="$PLUGIN_DIR" "$HERE/.venv/bin/python" -m pytest -p no:cacheprovider \
    -p sav52_pytest_probe --sav52-log "$HERE/$OUT/suite-probe-sav50-head.jsonl" \
    tests/adapters tests/agent tests/api tests/config tests/db -q) \
    > "$OUT/suite-run-sav50-head-$run.log" 2>&1
done
git -C "$MAIN" worktree remove "$SAV50"
rm -r "$PLUGIN_DIR"
```

The full suite once:

```bash
.venv/bin/python -m pytest -p no:cacheprovider > "$OUT/full-suite.log" 2>&1
```

Cleanup at handoff (this ticket's project only):

```bash
docker compose --env-file /dev/null -p "$COMPOSE_PROJECT" stop
```

To also delete this project's containers and its throwaway volume: `docker compose --env-file /dev/null -p "$COMPOSE_PROJECT" down --volumes`.

### What each script records

- `scripts/investigations/sav52_pytest_probe.py` (pytest plugin, changes no test). For the ranking test only:
  - `actual`: while the test runs, it listens to every SQLAlchemy engine. When the test sends its own statement (`SELECT saved_item.id, saved_item.embedding … WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2`, after the flush), it first runs `EXPLAIN (ANALYZE, BUFFERS)` of exactly that statement and parameters on the same connection and transaction. The statement only reads.
  - `surrogate`: the round-0 view, labelled as such: statistics and the plan of a stand-in query, read before the test's transaction.
  - The git head and changes of the tree under test, the pytest arguments, the outcome and the complete failure text.
- `scripts/investigations/sav52_vector_recall.py` (standalone, one new database per scenario). It runs the test's query built as the test builds it, and the application's L0 query captured from `HybridRetriever.search`. It compares each against an exact reference (a materialized CTE of the user's rows), as planned and with the planner pushed onto the HNSW index. Every plan is `EXPLAIN (ANALYZE, BUFFERS)` of the captured statement. Every probe lists expected, returned, missing and unexpected synthetic ids; `--json` has them all.

## Round 1 results

All from [`round-1/`](sav-52-evidence/round-1/README.md), at `582d0eb`, unless stated.

### Standalone experiment (controlled)

`experiment-2000-neighbours-100-later.{md,json}` and `…-40-later.{md,json}`. Rows returned of those expected; each file lists the ids. "Test query" is the test's own SQLAlchemy statement, captured and planned with `EXPLAIN (ANALYZE, BUFFERS)`.

| Scenario | Planner's belief | Exact reference | Test query (as planned) | Test query, HNSW pushed | …with `strict_order` | Application L0 (as planned / HNSW pushed), vs exact top 20 |
|---|---|---|---|---|---|---|
| fresh | no statistics | 2 | 2 | 2 | 2 | 2 / 2 |
| dead-neighbours (2,000 rolled back) | `relpages` 0, `reltuples` −1 | 2 | 2 | **0** | 2 | 2 / 2 |
| dead-neighbours-vacuumed (truncated) | `relpages` 0, `reltuples` 0 | 2 | 2 | 2 | 2 | 2 / 2 |
| dead-neighbours-analyzed | `relpages` > 0, `reltuples` 0 | 2 | **0 (HNSW)** | **0** | 2 | 2 / 2 |
| vacuumed-then-more-dead (100 later) | `relpages` 0, `reltuples` 0 | 2 | 2 | **0** | 2 | 2 / 2 |
| vacuumed-in-use-then-more-dead (100 later) | `relpages` > 0, `reltuples` 0 | 2 | **0 (HNSW)** | **0** | 2 | 2 / 2 |
| the same, 40 later | `relpages` > 0, `reltuples` 0 | 2 | **1 (HNSW)** | **1** | 2 | 2 / 2 |
| live-many-users (2,000 live, 400 users) | `reltuples` 2000 | 2 | 2 | **0** | 2 | 2 / 2 |
| live-heavy-users (2,000 live, 3 users) | `reltuples` 2000 | 2 | 2 | **0** | 2 | 2 / 2 |
| **scale-live-many-users** (600 committed target saves, 20,000 live neighbours of 400 users, analyzed) | `reltuples` 20600 | 600 | 600 (bitmap scan of the user's rows, sort) | **0 of 600** (40 candidates, all other users') | **14 of 600** (19,995 rows removed by the filter before the scan stopped) | 20 / 20 |

In every scenario, both application probes returned exactly the expected ids, in order, and no id of another user.

**Timings in the scale scenario** (instrumented `EXPLAIN (ANALYZE, BUFFERS)` of each captured statement, in this run on this Mac at the load above; not a performance guarantee):
- the application's L0 query planned as a bitmap scan of the user's 600 rows plus a top-N heapsort, execution **0.152 ms**;
- the test query as planned took 0.191 ms;
- `strict_order`, pushed onto the index, took 32.3 ms and still returned only 14 rows;
- the application's query with the index pushed kept its Sort, at 43.6 ms.

Round 0's hand-run figures (0.198 ms, 0 and 12 of 600) are superseded by these.

### The ranking test in the suite (instrumented)

`alone-*`, `suite-run-*.log`, `suite-probe.jsonl`, `postgres-log.txt`. The plan column is the probe's **actual** plan of the test's own statement.

| Runs | Outcome | Actual plan (rows returned) | Autovacuum before the run |
|---|---|---|---|
| Alone ×3 | 3 passed | Sort (2) | — |
| Sequence `none-01` | passed | **HNSW (2)** | `0 removed, 100 remain` |
| Sequence `none-02` … `none-06`, `none-08`, `none-09` (7 runs) | 7 passed | Sort (2) | all pages removed |
| Sequence `none-07` | **failed** | **HNSW (1)** | `0 removed, 27 remain` |
| Sequence `none-10` | **failed** | **HNSW (1)** | `0 removed, 11 remain` |
| `vacuum-1`, `vacuum-2` (VACUUM with nothing holding the table, just before the test) | 2 passed | Sort (2) | then truncated by the control's VACUUM |
| `analyze-1` | passed | HNSW (2) | then ANALYZE: `relpages` 17, `reltuples` 0 |
| `vacuum-in-use-1` (VACUUM while another transaction holds the table) | passed | HNSW (2) | then VACUUM kept 103 pages and left no dead tuples |

The autovacuum column pairs the 14 vacuums in `postgres-log.txt` with the 14 runs in time order; each vacuum came before its run's probe record. The surrogate plan agreed with the actual plan in all 14 runs.

The complete failure output is in `suite-run-none-07.log` and `suite-run-none-10.log`, and in the records' `failure` field. `none-07`, verbatim from `>` to the location line (the `...` and "Use -v" are pytest's own `-q` abbreviation; trailing spaces removed):

```
>       assert ranked.all() == [(similar.id, unit_vector(0)), (different.id, unit_vector(1))]
E       AssertionError: assert [(UUID('b72d7...0, 0.0, 0.0])] == [(UUID('b72d7...0, 0.0, ...])]
E
E         Right contains one more item: (UUID('52e6b161-b348-400c-8828-fc7da2ec4a24'), [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, ...])
E         Use -v to get more diff

tests/db/test_db_schema.py:344: AssertionError
```

Reading:
- Every failure ran the HNSW scan and lost `different`.
- Every Sort run passed.
- The HNSW scan was necessary but not sufficient: `none-01`, `analyze-1` and `vacuum-in-use-1` used it and still found both rows, because no nearer foreign entry was among the 40 candidates at that moment.
- The autovacuum log ties the HNSW plan to vacuums that kept pages, which is the controlled mechanism above.

### SAV-50 head (4 runs) and the full suite

- **SAV-50 head `ee469d92`:** 4 of 4 passed. Actual plans: Sort, HNSW (2 rows), Sort, Sort.
  - Runs 2–4 recorded this worktree as their tree, a probe identity bug explained and checked in `round-1/README.md` and `sav50-rootdir-check.txt`. They exercised SAV-50 code: `app` imported from the SAV-50 tree, with identical pytest configuration.
  - Round 0 saw 3 of 4 fail at the same head. Taken together, the test fails at both heads, at a rate that varies with autovacuum timing.
- **Full suite once at `582d0eb`, without the probe:** **2 failed, 1,897 passed, 48 skipped, 1 warning** (106.55 s).
  - Failed: `tests/db/test_db_schema.py::test_items_are_ranked_by_embedding_similarity` and `tests/pipeline/test_worker_deadline.py::test_a_job_arq_gave_up_on_is_requeued_by_a_later_sweep_and_resumes` (SAV-51's area).
  - The warning is a `PytestUnraisableExceptionWarning` in `tests/agent/test_collection_routing.py::test_a_question_right_after_a_share_is_answered`.
  - This is not a green gate.

## Round 0 results (historical)

### Suite runs

From [`round-0-historical`](sav-52-evidence/round-0-historical/README.md). The plan column is the **surrogate** plan.

| Runs | Result | Surrogate plan | Planner's belief at the surrogate read |
|---|---|---|---|
| Alone, 3 runs at base (console output lost) | 3 passed | — | — |
| Sequence at base, 10 runs, no extra step | **4 failed**, 6 passed | failed: HNSW index scan; passed: Sort | failed: `relpages` 10–62, `reltuples` 0; passed: `relpages` 0 |
| Sequence at SAV-50 head, 4 runs | **3 failed**, 1 passed | the same split | the same split |
| `--sav52-before vacuum`, 2 runs | 2 passed | Sort | `relpages` 0 |
| `--sav52-before analyze`, 1 run | passed | HNSW | `relpages` 17, `reltuples` 0 |
| `--sav52-before vacuum-in-use`, 1 run | target passed; another test failed, its name lost | HNSW | `relpages` 104, `reltuples` 0, no dead tuples |

The failure text of every failing run is in the probe records' `failure` field. For example, line 1 of `suite-probe-base.jsonl` (observed 16:10:36), from `>` on:

```
>       assert ranked.all() == [(similar.id, unit_vector(0)), (different.id, unit_vector(1))]
E       AssertionError: assert [(UUID('b3d86...0, 0.0, 0.0])] == [(UUID('b3d86...0, 0.0, ...])]
E
E         Right contains one more item: (UUID('1a653305-72da-4dd7-8140-2217960e6418'), [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, ...])
E         Use -v to get more diff

tests/db/test_db_schema.py:344: AssertionError
```

The `...` and "Use -v" are pytest's own abbreviation in `-q` mode; round 1 keeps the complete console logs.

Qualified reading:

- The failure needs no overload. At SAV-50's head it failed in 3 of 4 runs at a load average of 2.2–2.9.
- The test fails often enough in the sequence that the failures can't be dismissed as rare noise.
- The surrogate plan and the outcome agreed in 14 of 14 runs, and the autovacuum log lines up with them. That is consistent with the controlled mechanism, but the surrogate is a different statement read at a different moment, so it does not show which plan the test itself ran.
- The `analyze` and `vacuum-in-use` controls show the HNSW plan alone is not enough: the graph also has to hold near entries that are not the user's.

### Standalone experiment

From `experiment-2000-neighbours-100-later.md` and `…-40-later.md`. Rows returned of the expected 2. Round 0's "test query" was a hand-written `SELECT id`, and its plans were plain `EXPLAIN`.

| Scenario | Planner's belief | Exact reference | Test-shaped query (as planned) | Same, HNSW pushed | …with `strict_order` | Application L0 (as planned / HNSW pushed) |
|---|---|---|---|---|---|---|
| fresh | no statistics | 2 | 2 (btree, sort) | 2 | 2 | 2 / 2 |
| dead-neighbours | `relpages` 0, `reltuples` −1 | 2 | 2 (bitmap, sort) | **0** | 2 | 2 / 2 |
| dead-neighbours-vacuumed (truncated) | `relpages` 0, `reltuples` 0 | 2 | 2 (seq, sort) | 2 | 2 | 2 / 2 |
| dead-neighbours-analyzed | `relpages` 55, `reltuples` 0 | 2 | **0 (HNSW)** | **0** | 2 | 2 / 2 |
| vacuumed-then-more-dead | `relpages` 0, `reltuples` 0 | 2 | 2 | **0** | 2 | 2 / 2 |
| vacuumed-in-use-then-more-dead, 100 later | `relpages` 55, `reltuples` 0 | 2 | **0 (HNSW)** | **0** | 2 | 2 / 2 |
| the same, 40 later | `relpages` 55, `reltuples` 0 | 2 | **1 (HNSW)** | **1** | 2 | 2 / 2 |
| live-many-users (2,000 live saves of 400 users) | `reltuples` 2000 | 2 | 2 (bitmap, sort) | **0** | 2 | 2 / 2 |
| live-heavy-users (2,000 live saves of 3 users) | `reltuples` 2000 | 2 | 2 (btree, sort) | **0** | 2 | 2 / 2 |

What these controlled runs show:

- **Candidate selection before the user filter is real**, for dead rows and for other users' live rows alike. Whenever the HNSW scan ran, other users' near entries filled the 40 candidates.
- **Leftover test data alone does not drop rows.** With a plan that filters first, dead neighbours did no harm.
- **It is not a broken graph.** The scan finds the nearest entries correctly; they just belong to other users or to dead rows. This is how pgvector documents filtered approximate search.

### Not reproducible from committed files (round 0; superseded by round 1's scale scenario)

The scale figures were measured in a hand-run `psql` session whose output was lost:
- 0 of 600 rows with the planner pushed onto the index, and 12 of 600 with `strict_order`;
- 0.198 ms execution for the application's L0 query.

They are not evidence until round 1's `scale-live-many-users` scenario regenerates them. That scenario has 600 committed target saves among 20,000 neighbours of 400 users, analyzed, and records `EXPLAIN (ANALYZE, BUFFERS)` with ids. Any timing from it describes that run, on that Mac and load; it is not a performance guarantee.

## The application's query

`HybridRetriever._find` orders by `(embedding <=> :query_embedding) ASC NULLS LAST, saved_at DESC, id ASC` with a `LIMIT` (`app/agent/search/retrieval.py:368`, ranking from `_ranking` at `:538`). In both rounds, the planner never put the HNSW index under this order on Postgres 16.16, even with sequential scans, bitmap scans and sorts disabled. It kept a disabled Sort over the user's rows (round 0, two saves, cost 10000000008.28; round 1's scale scenario is the same shape at 43.6 ms):

```
Limit
  ->  Sort
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item
              Index Cond: (user_id = '…'::uuid)
              Filter: (status = 'done'::text)
```

This fits Postgres using an index's ordering operator only when the index provides every sort key. That reading of the planner was observed, not checked against its source. L1 ranks by `ts_rank` and L2 reuses the same ranking. The vocabulary queries in `app/agent/search/saved_values.py` and `app/pipeline/vocabulary/store.py` rank `vocabulary.embedding`, which has no vector index. In the scenarios tried, **no application query used `ix_saved_item_embedding`**, and user isolation held: the user filter was always applied, so no other user's row was returned.

## Relationship to SAV-49

Nothing found here connects to SAV-49's missed Kadıköy save:

- SAV-49's Developer showed, on synthetic data, a cause in area-filter normalization: the first stored spelling won and the filter compared that spelling exactly. That was reviewed at `3aefb74`. An area-only search has no text, so `_ranking` orders newest first and computes no vector distance.
- Even with a text, the application's L0 query did not use the HNSW index on Postgres 16.16, the version the local app stack runs.

The real retest's saves were not inspected (out of scope). So the claim is limited: the evidence shows no link and points away from one; the relationship is not proven either way.

## Fix (approved 30 Nov 2026)

Muhammed approved steps 1–3 below and decided to **keep `ix_saved_item_embedding`** with no migration. Steps 1–3 are implemented on this branch: `tests/db/test_db_schema.py` (`ranked_by_similarity`, `test_ranking_keeps_the_users_saves_among_nearer_saves_of_other_users`), `tests/agent/search/test_retrieval.py` (`test_vector_ranking_is_exact_and_never_returns_another_users_saves`, as planned and pushed towards the index) and ADR 0014 (decision 2 and an update under consequences). Their targeted validation ran on 30 Nov 2026 (`sav-52-evidence/fix-validation/`). The four targeted cases pass. With the base distance-only query the regression fails, returning 0 of 2 through the HNSW index. With search's tie-breakers removed, the pushed guard fails, returning 0 of 20, while the as-planned guard passes. The full-suite result of the delivered commit is reported on SAV-52, not in the repository. The text below is the proposal as approved:

1. **Schema test ranks exactly, as the application does** (`tests/db/test_db_schema.py`, query only, assertion unchanged). Add `SavedItem.id` as a second sort key, mirroring `_ranking`'s tie-breakers. Add a regression test next to it: other users' neighbouring saves in the same transaction, the planner pushed onto the index with `SET LOCAL enable_seqscan/enable_bitmapscan/enable_sort = off`, and the two-row assertion.
   - **Its evidence is fail-before, pass-after.** By hand in round 0 (raw output lost), with 200 live neighbouring saves of 50 other users in one transaction and the planner pushed onto the index, the current distance-only query returned 0 of the 2 rows and `ORDER BY distance, id` returned both, through a Sort over the user's rows. The regression test must fail at base and pass with the change. It needs no VACUUM, timing or fixture change.
2. **A guard for production recall and isolation** (`tests/agent/search/test_retrieval.py`). A user's done saves among many other users' neighbouring vectors, with the planner pushed onto the index. `HybridRetriever.search` must return all of the user's matching saves in the exact reference order, at L0, and none of another user's ids.
   - **Its evidence is pass-at-baseline, fail-under-mutation.** It guards ADR 0014's claim and fixes no bug, so it passes at base. It is verified by an isolated mutation check: in a throwaway copy, remove `saved_at DESC, id` from `_ranking`'s vector order. The guard must then fail, and pass again when the mutation is reverted. The mutation is never committed.
3. **Docs.** One sentence in ADR 0014's consequences (and the matching line in ARCHITECTURE §3.5 if Jarvis agrees): Phase 1 ranking is exact because every query over `saved_item.embedding` filters by user before ranking; a query ordered by distance alone would use the HNSW index, which picks its candidates before the user filter.

Verification for the fix, when it is authorized:
- the schema regression fails at base and passes with step 1;
- the production guard passes at base, fails under the tie-breaker mutation, and passes again once that is reverted;
- the full sequence with the probe plugin, run at least 10 times, shows no ranking failure, and each record's `actual` plan for the test is not an HNSW scan;
- `EXPLAIN` of L0 never names `ix_saved_item_embedding`.

**Owner decision, separate from the fix (decided 30 Nov 2026: keep it):** keep or drop `ix_saved_item_embedding`. No application query used it in the scenarios tried, and it adds work on every insert. Dropping it is a migration and a change to ADR 0007, so it needs Muhammed's approval. If per-user sizes later need approximate search, `hnsw.iterative_scan` alone may not be enough (round 1: 14 of 600 with `strict_order`). That would need its own ADR, with recall measured on the eval set.

Rejected:

- **VACUUM or ANALYZE between tests in `tests/conftest.py`**: hides the plan hazard instead of fixing the query, and SAV-53 owns that file.
- **Raising `hnsw.ef_search` or turning on `hnsw.iterative_scan`**: still approximate, capped by `hnsw.max_scan_tuples`, and a new setting for a path no application query uses.
- **Retries or skips**: forbidden, and they would hide a real planner hazard.

## Round 1 execution

Ran as planned and granted, 17:36–17:52 UTC, each step once:
1. experiment, every scenario plus the 40-later variant;
2. the test alone ×3;
3. the sequence ×10 plus `vacuum` ×2, `analyze` ×1 and `vacuum-in-use` ×1, with autovacuum logging on this ticket's server only (reset afterwards);
4. SAV-50 head ×4 in a temporary worktree, removed afterwards;
5. the full suite once;
6. this ticket's Compose project stopped and the slot released to Jarvis at 17:52:19 UTC.

No run was repeated. Every failure is kept. The proposed fix's tests and the mutation check were not run: they belong to an authorized fix.

## Uncertainties

- Only Postgres 16.16 with pgvector 0.8.7 was tested, the version `docker/postgres` pins. Whether a later Postgres lets the HNSW index serve a prefix of the application's order is not verified; step 2's guard would catch it.
- Vectors are 8-dimensional and synthetic, as in the suite. Graph behaviour at 1,024 dimensions differs. The planner's choice and the filter-after-candidates scan are not expected to differ, but that is not tested.
- Round 0 never recorded the ranking test's own plan; round 1 does, instrumented with one extra read-only execution.
- SAV-50 runs 2–4 of round 1 carry the wrong tree identity in their probe records (explained in `round-1/README.md`).
- The full-suite run had no probe, so its ranking failure has no plan record.

## Observations for other tickets (relayed through Jarvis)

- **SAV-51 (retrieval speed).** `test_a_typical_filtered_vector_search_takes_under_200_ms[entities]` failed in 3 suite runs in round 0 (a median of 229 ms at a load average of 4.2; two outputs lost). In round 1 it failed in `none-07`, `none-10` and `vacuum-in-use-1` with medians of 0.240, 0.246 and 0.250 s, at 1-minute loads of 3.9–5.4. Their complete output is in those logs. The probe's listener is only registered during the ranking test, which runs later, so these timings are not instrumented. In every experiment scenario the application's L0 query planned as a scan of the user's rows plus a Sort, never the HNSW index, so this investigation does not explain those timings.
