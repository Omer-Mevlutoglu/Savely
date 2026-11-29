# SAV-52: missing rows in user-filtered vector ranking

Status: findings and a proposed fix, for the owner's review. No production code, query, index, migration, shared test, fixture, assertion, ADR or architecture text is changed by this investigation.

All data is synthetic. No real save, caption, transcript or user was read.

**Evidence rounds.** Round 0 (29 Nov 2026, scripts as in `ab6d479`) is the first investigation. Its surviving outputs are in [`sav-52-evidence/round-0-historical/`](sav-52-evidence/round-0-historical/README.md), with what produced each file and what was lost. Round 1 regenerates the evidence with corrected scripts: the suite probe captures the test's actual statement and plan, and the experiment runs the test's own query, prints ids and covers the scale claim. Round 1 runs only in a test slot Jarvis schedules; until its outputs are committed under `sav-52-evidence/round-1/`, every number below is from round 0 and labelled as such.

## Summary

- **Mechanism (controlled evidence, round 0).** In throwaway databases, a query ordered by `embedding <=> question` alone, filtered by user, ran as an HNSW index scan whenever the planner believed `saved_item` had pages but no rows (`relpages > 0`, `reltuples = 0`). That scan takes the `hnsw.ef_search` (40) nearest graph entries first and applies `user_id = …` afterwards. When dead entries of rolled-back rows, or other users' rows, were nearer to the question than the user's own rows, the user's rows were not returned: 0 or 1 of 2, matching the test's symptom. With a plan that filters by user first, the same data returned both rows. Round 0's version of this query selected only `id`. Round 1 runs the test's own `SELECT id, embedding`.
- **What the suite showed (observations, round 0).** In the sequence `tests/adapters tests/agent tests/api tests/config tests/db`, the test failed in 4 of 10 runs at base and 3 of 4 at SAV-50's head. A *surrogate* plan, read before the test's transaction for a stand-in `SELECT id` query, was an HNSW scan in every failing run and a Sort in every passing run (14 of 14). With autovacuum logging on, the failing run's autovacuum kept its empty pages (`pages: 0 removed, 25 remain`) and the passing runs' removed them. That matches the controlled mechanism. But the surrogate plan is not the plan the test itself ran, so these runs show correlation, not the test's own plan. Round 1's probe records the test's actual statement and `EXPLAIN (ANALYZE, BUFFERS)` plan.
- **Production search: no bug found.** The application's L0 query orders by `distance, saved_at DESC, id`. On Postgres 16.16 the planner never used the HNSW index for it, even when pushed towards it, and it returned the exact expected rows in every scenario (round 0). **No production search/recall bug was found.** The risk is latent: a user-filtered query ordered by distance alone would lose a user's saves, and ADR 0014's "exact at Phase 1" claim is not enforced by anything.
- **SAV-49:** no evidence connects them (see [Relationship to SAV-49](#relationship-to-sav-49)).

## Investigated code

| | SHA |
|---|---|
| Base (`origin/main`) | `2b3e84c7575072b6c0f1d573167d231b85d40efd` |
| SAV-50 head | `ee469d92cbafeb50626056b2bb1d1594cd2a05d7` (base is its ancestor) |

`git diff --stat 2b3e84c ee469d92` touches only `app/models/`, `docs/decisions/0010-model-clients.md`, `tests/fixtures/openrouter/`, `tests/live/` and `tests/models/`. No database, search or schema-test file differs, and nothing that runs in the sequence above differs. This branch adds only `docs/investigations/` and `scripts/investigations/`, so the application and tests at its head are the base's.

## Environment (round 0)

- Mac: Apple M3, 8 cores, 24 GB RAM, macOS 27.0.1. Docker 29.8.2.
- Postgres 16.16 (Debian 16.16-1.pgdg12+1) from `docker/postgres`, the same image and version the local app stack runs. pgvector 0.8.7, PostGIS 3.7.0.
- pgvector defaults: `hnsw.ef_search = 40`, `hnsw.iterative_scan = off`, `hnsw.max_scan_tuples = 20000`. Index `USING hnsw (embedding vector_cosine_ops)` with default `m = 16`, `ef_construction = 64`. Planner: `random_page_cost = 4`, `work_mem = 4MB`; `autovacuum = on`, `autovacuum_naptime = 1min`.
- Python 3.12.15, pytest 9.2.0, pytest-asyncio 1.5.0, SQLAlchemy 2.1.9, asyncpg 0.32.0.
- During suite runs: 1-minute load average 2.2–5.3, `memory_pressure` 41–43 % free, swap 8.2–8.8 GB used of 9–10 GB. One pytest process at a time; no other process stopped.

## How to reproduce (complete commands, no `.env`)

Run from the worktree. Every value below is a dummy for this ticket's own throwaway Compose project. `--env-file /dev/null` makes Compose ignore any `.env`; the worktree has none.

**Before running any pytest, mutation or database batch on the shared Mac:** the slot must be scheduled by Jarvis, and both checks must be empty. An empty list does not cancel someone else's reservation.

```bash
pgrep -fl pytest
docker ps --format '{{.Names}} {{.Command}}' | grep -i pytest
```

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

### Not reproducible from committed files (round 0)

The scale figures were measured in a hand-run `psql` session whose output was lost:
- 0 of 600 rows with the planner pushed onto the index, and 12 of 600 with `strict_order`;
- 0.198 ms execution for the application's L0 query.

They are not evidence until round 1's `scale-live-many-users` scenario regenerates them. That scenario has 600 committed target saves among 20,000 neighbours of 400 users, analyzed, and records `EXPLAIN (ANALYZE, BUFFERS)` with ids. Any timing from it describes that run, on that Mac and load; it is not a performance guarantee.

## The application's query

`HybridRetriever._find` orders by `(embedding <=> :query_embedding) ASC NULLS LAST, saved_at DESC, id ASC` with a `LIMIT` (`app/agent/search/retrieval.py:368`, ranking from `_ranking` at `:538`). In round 0, the planner never put the HNSW index under this order on Postgres 16.16, even with sequential scans, bitmap scans and sorts disabled. It kept a disabled Sort (cost 10000000008.28) over the user's rows:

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

## Proposed fix (not implemented)

No production code, migration, threshold, shared test, ADR or architecture change is made in this round. For the owner and Jarvis to decide:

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

**Owner decision, separate from the fix:** keep or drop `ix_saved_item_embedding`. No application query used it in the scenarios tried, and it adds work on every insert. Dropping it is a migration and a change to ADR 0007, so it needs Muhammed's approval. If per-user sizes later need approximate search, `hnsw.iterative_scan` alone may not be enough (round 0's unregenerated 12 of 600 suggests so). That would need its own ADR, with recall measured on the eval set.

Rejected:

- **VACUUM or ANALYZE between tests in `tests/conftest.py`**: hides the plan hazard instead of fixing the query, and SAV-53 owns that file.
- **Raising `hnsw.ef_search` or turning on `hnsw.iterative_scan`**: still approximate, capped by `hnsw.max_scan_tuples`, and a new setting for a path no application query uses.
- **Retries or skips**: forbidden, and they would hide a real planner hazard.

## Round 1 execution plan (pending a scheduled slot)

Bounded to the commands above, in this order, in one slot, about 20 minutes on this Mac:

1. The standalone experiment, every scenario including the scale one, then the 40-later variant (about 3 minutes).
2. The ranking test alone, 3 runs (under a minute).
3. The sequence with autovacuum logging: 10 runs with no extra step, then `vacuum` ×2, `analyze` ×1, `vacuum-in-use` ×1 (about 8 minutes).
4. The sequence at SAV-50's head, 4 runs, in a temporary detached worktree, removed afterwards (about 2 minutes).
5. The full suite once (about 2 minutes).
6. Stop this ticket's Compose project and release the slot through Jarvis.

Every output goes to `docs/investigations/sav-52-evidence/round-1/` with the SHA it ran at, and every failure is kept. No run is repeated to get a better result. The proposed fix's tests and the mutation check are not part of this plan: they belong to an authorized fix.

## Uncertainties

- Only Postgres 16.16 with pgvector 0.8.7 was tested, the version `docker/postgres` pins. Whether a later Postgres lets the HNSW index serve a prefix of the application's order is not verified; step 2's guard would catch it.
- Vectors are 8-dimensional and synthetic, as in the suite. Graph behaviour at 1,024 dimensions differs. The planner's choice and the filter-after-candidates scan are not expected to differ, but that is not tested.
- Round 0 never recorded the ranking test's own plan (see above).

## Observations for other tickets (relayed through Jarvis)

- **SAV-51 (retrieval speed).** `test_a_typical_filtered_vector_search_takes_under_200_ms[entities]` failed in 3 suite runs in round 0: a median of 229 ms at a load average of 4.2 (16:09 UTC), and two runs at 16:24 and 16:30 whose output was lost. In every experiment scenario the application's L0 query planned as a scan of the user's rows plus a Sort, never the HNSW index, so this investigation does not explain those timings.
