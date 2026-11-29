# SAV-52: missing rows in user-filtered vector ranking

Status: findings and a proposed fix, for the owner's review. No production code, query, index, migration, test or assertion is changed by this investigation.

All data is synthetic. No real save, caption, transcript or user was read.

## Summary

- **Cause of the intermittent test failure.** `test_items_are_ranked_by_embedding_similarity` ranks with `ORDER BY embedding <=> question` and no other sort key. Postgres can answer that from the HNSW index `ix_saved_item_embedding`. That scan is approximate: it takes the `hnsw.ef_search` (40) nearest graph entries first and applies `user_id = …` afterwards. In the shared test database the graph is full of entries for rows that earlier tests inserted and rolled back. Those entries are dead but still in the graph, and some are nearer to the question than the user's own rows. So the user's rows fall outside the 40 candidates.
- **Why it is intermittent.** The planner only picks the HNSW scan when it believes `saved_item` has pages but no rows (`relpages > 0`, `reltuples = 0`). That happens when autovacuum runs during the suite and cannot cut the empty pages off the table, because test transactions are using it. Autovacuum's timing decides it, not CPU load alone.
- **Production search is not affected today.** The application's L0 query (`HybridRetriever._find`) orders by `distance, saved_at DESC, id`. On Postgres 16 the HNSW index cannot produce that order, so the planner filters by user first and ranks exactly. This held in every scenario, including with the planner pushed onto the index. **No production search/recall bug was found.**
- **The risk is latent.** Any user-filtered query ordered by vector distance alone would lose a user's saves next to other users' vectors. ADR 0014 says Phase 1 ranking is exact. Nothing enforces that: it holds only because of the extra sort keys and Postgres 16's planner.
- **SAV-49:** no evidence connects them (see [SAV-49](#relationship-to-sav-49)).

## What was investigated

| | SHA |
|---|---|
| Investigated (base, `origin/main`) | `2b3e84c7575072b6c0f1d573167d231b85d40efd` |
| SAV-50 head | `ee469d92cbafeb50626056b2bb1d1594cd2a05d7` (base is its ancestor) |

`git diff --stat 2b3e84c ee469d92` touches only `app/models/`, `docs/decisions/0010-model-clients.md`, `tests/fixtures/openrouter/`, `tests/live/` and `tests/models/`. No database, search or schema-test file differs. Nothing that runs in the sequence `tests/adapters tests/agent tests/api tests/config tests/db` differs either.

### Environment

- Mac: Apple M3, 8 cores, 24 GB RAM, macOS 27.0.1. Docker 29.8.2.
- Postgres 16.16 (Debian 16.16-1.pgdg12+1), from `docker/postgres` (the same image and version the local app stack runs). pgvector 0.8.7, PostGIS 3.7.0.
- pgvector settings at default: `hnsw.ef_search = 40`, `hnsw.iterative_scan = off`, `hnsw.max_scan_tuples = 20000`. Index: `USING hnsw (embedding vector_cosine_ops)`, default `m = 16`, `ef_construction = 64`. Planner: `random_page_cost = 4`, `work_mem = 4MB`; `autovacuum = on`, `autovacuum_naptime = 1min`.
- Python 3.12.15, pytest 9.2.0, pytest-asyncio 1.5.0, SQLAlchemy 2.1.9, asyncpg 0.32.0.
- Own Compose project `savedagent-sav-52-vector-ranking-investigation` (Postgres on 127.0.0.1:55452, Redis on 56452) and own `.venv`. No `.env` copied.
- Load during the suite runs: 1-minute load average 2.2–5.3, `memory_pressure` 41–43 % free, swap 8.2–8.8 GB used of 9–10 GB. Only one pytest process ran at a time (checked with `pgrep -f pytest` before each run). No other process was stopped.

## Reproduction in the real suite

Commands (worktree root):

```bash
# Alone
TEST_DATABASE_ADMIN_URL=postgresql+asyncpg://savely:<local>@localhost:55452/postgres \
TEST_REDIS_URL=redis://localhost:56452/0 \
  .venv/bin/pytest -p no:cacheprovider \
  "tests/db/test_db_schema.py::test_items_are_ranked_by_embedding_similarity"

# After the preceding tests, with the probe plugin
TEST_DATABASE_ADMIN_URL=… TEST_REDIS_URL=… .venv/bin/python -m pytest -p no:cacheprovider \
  -p scripts.investigations.sav52_pytest_probe --sav52-log probe.jsonl [--sav52-before STEP] \
  tests/adapters tests/agent tests/api tests/config tests/db
```

The plugin (`scripts/investigations/sav52_pytest_probe.py`) changes no test or fixture. Right before the target test opens its transaction, it records the shared test database's `pg_class` and `pg_stat_user_tables` figures for `saved_item` and the plan Postgres picks for the test's query. It then records the test's outcome.

| Run | Result | Plan of the test query | What the planner believed |
|---|---|---|---|
| Alone, 3 runs at base | 3 passed | (fresh database) | — |
| Sequence at base, 10 runs, no extra step | **4 failed**, 6 passed | failed: HNSW index scan; passed: Sort over the user's rows | failed: `relpages` 10–62, `reltuples` 0; passed: `relpages` 0 |
| Sequence at SAV-50 head, 4 runs | **3 failed**, 1 passed | the same split | the same split |
| `--sav52-before vacuum` (VACUUM with nothing holding the table), 2 runs | 2 passed | Sort | `relpages` 0 |
| `--sav52-before analyze`, 1 run | passed | HNSW | `relpages` 17, `reltuples` 0 |
| `--sav52-before vacuum-in-use`, 1 run | target passed (one other test failed; which one was not recorded) | HNSW | `relpages` 104, `reltuples` 0, no dead tuples |

In all 14 runs without an extra step, the plan predicted the outcome: every failure used `Index Scan using ix_saved_item_embedding`, and every pass used a Sort. In the `analyze` and `vacuum-in-use` controls the HNSW plan was chosen, but the graph had no dead entries near the question at that moment, so the test passed. The HNSW plan is necessary for the failure, not sufficient on its own.

**The failure persists without the owner's earlier overload.** At SAV-50's head it failed 3 times in 4 at a load average of 2.2–2.9.

Failure output (base, run at 16:25 UTC):

```
>       assert ranked.all() == [(similar.id, unit_vector(0)), (different.id, unit_vector(1))]
E       AssertionError: assert [(UUID('b3d86...0, 0.0, 0.0])] == [(UUID('b3d86...0, 0.0, ...])]
E         Right contains one more item: (UUID('1a653305-…'), [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, ...])
tests/db/test_db_schema.py:344: AssertionError
```

Plan Postgres picked for the test query in the failing runs:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '…'::uuid)
```

and in the passing runs:

```
Sort  (cost=24.10..24.12 rows=6 width=24)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  -> (scan of the user's rows by user_id)
```

### Autovacuum is what changes the plan

With `log_autovacuum_min_duration = 0`, set on this ticket's own server only and reset afterwards, three more runs logged autovacuum on `saved_item`:

| Run | Autovacuum log | Test |
|---|---|---|
| 1 | `pages: 94 removed, 0 remain`, `tuples: 2214 removed, 0 remain` | passed, Sort |
| 2 | `pages: 0 removed, 25 remain`, `tuples: 676 removed, 0 remain` | **failed**, HNSW |
| 3 | `pages: 22 removed, 0 remain`, `tuples: 601 removed, 0 remain` | passed, Sort |

When autovacuum cuts the empty pages off, `relpages` becomes 0 and the planner keeps estimating rows from the table's real size. When it keeps them, `relpages > 0` with `reltuples = 0` tells the planner the table holds 0 rows per page. The HNSW scan then looks almost free (`cost=4.01..8.02`). Tests that insert and roll back afterwards add new dead graph entries before the ranking test runs.

Rolled-back inserts do not count toward autoanalyze (`n_mod_since_analyze` stayed 0 after 1,200 of them), but they do trigger autovacuum (it ran within seconds on a standalone database). So the trigger is the vacuum. A concurrent ANALYZE of an empty table with pages produces the same belief.

## Synthetic experiment (separates leftover data from index recall)

`scripts/investigations/sav52_vector_recall.py` creates a new database for every scenario, migrated as the suite does (8 dimensions), and drops it afterwards. In one uncommitted transaction it adds a target user with the test's two saves: `similar` (axis 0) and `different` (axis 1). Neighbours are other users' saves within a few hundredths of the question's direction (fixed seed). For each scenario it compares, against an **exact reference** that filters the user's rows in a materialized CTE and ranks only them:

- the test's query, as the planner runs it and pushed onto the index (`enable_seqscan`, `enable_bitmapscan` and `enable_sort` off);
- the same pushed query with `hnsw.iterative_scan = strict_order`;
- the application's L0 query, captured from `HybridRetriever.search`, as planned and pushed onto the index.

```bash
TEST_DATABASE_ADMIN_URL=… .venv/bin/python -m scripts.investigations.sav52_vector_recall
TEST_DATABASE_ADMIN_URL=… .venv/bin/python -m scripts.investigations.sav52_vector_recall \
  --scenario vacuumed-in-use-then-more-dead --later-neighbours 40
```

Rows returned of the expected 2 (2,000 neighbours; 100 later rolled-back neighbours where a scenario has them):

| Scenario | Planner's belief | Exact reference | Test query (as planned) | Test query, HNSW pushed | …with `strict_order` | Application L0 (as planned / HNSW pushed) |
|---|---|---|---|---|---|---|
| fresh | no statistics | 2 | 2 (btree, sort) | 2 | 2 | 2 / 2 |
| dead-neighbours (rolled back, no maintenance) | `relpages` 0, `reltuples` −1 | 2 | 2 (bitmap, sort) | **0** | 2 | 2 / 2 |
| dead-neighbours-vacuumed (truncated) | `relpages` 0, `reltuples` 0 | 2 | 2 (seq, sort) | 2 | 2 | 2 / 2 |
| dead-neighbours-analyzed | `relpages` 55, `reltuples` 0 | 2 | **0 (HNSW)** | **0** | 2 | 2 / 2 |
| vacuumed-then-more-dead (truncated, then 100 dead) | `relpages` 0, `reltuples` 0 | 2 | 2 | **0** | 2 | 2 / 2 |
| vacuumed-in-use-then-more-dead (pages kept, then 100 dead) | `relpages` 55, `reltuples` 0 | 2 | **0 (HNSW)** | **0** | 2 | 2 / 2 |
| same, 40 later dead neighbours | `relpages` 55, `reltuples` 0 | 2 | **1 (HNSW)**, the test's exact symptom | **1** | 2 | 2 / 2 |
| live-many-users (2,000 live saves of 400 users, analyzed) | `reltuples` 2000 | 2 | 2 (bitmap, sort) | **0** | 2 | 2 / 2 |
| live-heavy-users (2,000 live saves of 3 users, analyzed) | `reltuples` 2000 | 2 | 2 (btree, sort) | **0** | 2 | 2 / 2 |

What this establishes:

- **Candidate selection before the user filter is real**, and not only for dead rows. Whenever the HNSW scan runs, it takes 40 graph entries nearest the question and only then drops the other users' rows (live or dead). Live neighbours of other users cause the same loss as leftover test data (`live-*`, pushed).
- **Leftover test data alone does not fail the test.** Dead neighbours with a plan that filters first return both rows. The failure needs both the HNSW plan and near neighbours inside the 40 candidates.
- **It is not an HNSW recall defect** in the usual sense. The graph finds the nearest entries correctly. They simply belong to other users or to dead rows. The scan works as pgvector documents for filtered queries.

### The application's query

`HybridRetriever._find` orders by `(embedding <=> :query_embedding) ASC NULLS LAST, saved_at DESC, id ASC` with a `LIMIT` (`app/agent/search/retrieval.py:368`, ranking from `_ranking` at `:538`). Postgres 16 only uses an index's ordering operator when the index provides every sort key, so the HNSW index is never a candidate path. Even with sorting disabled, the planner keeps a disabled Sort (cost 10000000008.28) over the user's rows rather than use the index:

```
Limit
  ->  Sort
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item
              Index Cond: (user_id = '…'::uuid)
              Filter: (status = 'done'::text)
```

L1 ranks by `ts_rank` and L2 reuses the same ranking, so neither uses the HNSW index. The vocabulary queries in `app/agent/search/saved_values.py` and `app/pipeline/vocabulary/store.py` rank `vocabulary.embedding`, which has no vector index, so they are exact. **No application query uses `ix_saved_item_embedding` on Postgres 16.**

If one did, the impact would be severe. With 20,000 other users' neighbours and a user with 600 saves, the pushed HNSW scan returned **0 of 600**. With `hnsw.iterative_scan = strict_order` it returned **12 of 600**, because the scan stops at `hnsw.max_scan_tuples` (20,000). The user's saves would silently go missing, with no fallback triggered as long as at least `SEARCH_MIN_RESULTS` rows came back. User isolation still holds in every case: the filter is applied, so no other user's row was returned.

### Performance of the exact path

A user with 600 done saves among 20,600 rows, analyzed. The application's L0 query uses a bitmap scan of the user's rows by `uq_saved_item_user_id_platform_platform_post_id` plus a top-N heapsort. Execution took **0.198 ms** (planning 0.197 ms, 25 shared buffers). The exact path is fast at Phase 1 sizes. The HNSW index buys no speed for any current query, but still costs time on every insert.

## Relationship to SAV-49

Nothing found here connects to SAV-49's missed Kadıköy save:

- SAV-49's Developer showed, on synthetic data, a cause in area-filter normalization: the first stored spelling won and the filter compared that one spelling exactly. That was reviewed at `3aefb74`. An area-only search has no text, so `_ranking` orders newest first and no vector distance is computed.
- Even with a text, the application's L0 query cannot use the HNSW index on Postgres 16 (above), and the local app stack runs the same Postgres 16.16 image.

The real retest's saves were not inspected (out of scope), so the claim is limited to this: the evidence shows no link, and points away from one.

## Proposed fix (not implemented)

The smallest change that fixes the flaky test and protects the contract in ADR 0014. No production code, migration or threshold changes.

1. **The schema test ranks exactly, as the application does** (`tests/db/test_db_schema.py`, query only, assertion unchanged). Add `SavedItem.id` as a second sort key, mirroring `_ranking`'s tie-breakers. Add a deterministic regression test next to it that fails at base: other users' neighbouring saves in the same transaction, the planner pushed onto the index with `SET LOCAL enable_seqscan/enable_bitmapscan/enable_sort = off`, and the two-row assertion. Checked by hand on this server: with 200 live neighbouring saves of 50 other users in one transaction and the planner pushed onto the index, the current query returned 0 of the 2 rows and `ORDER BY distance, id` returned both, through a Sort over the user's rows. This needs no VACUUM, no timing and no fixture change.
2. **A guard for production recall and isolation** (`tests/agent/search/test_retrieval.py`). A user's done saves among many other users' neighbouring vectors, with the planner pushed onto the index. `HybridRetriever.search` must return all of the user's matching saves in the exact reference order, at L0, and none of the other users' ids. This passes today. It is a guard for ADR 0014's "exact at Phase 1" claim, not a bug-fix test: it fails if someone drops the tie-breakers or a Postgres upgrade lets the index serve a prefix of the order.
3. **Docs.** One sentence in ADR 0014's consequences (and the matching line in ARCHITECTURE §3.5 if Jarvis agrees): Phase 1 ranking is exact because every query over `saved_item.embedding` filters by user before ranking. A query ordered by distance alone would use the HNSW index, which picks 40 candidates before the user filter.

Verification for the fix: the two new tests fail at base and pass after; the full suite runs at least 10 times in sequence with the probe plugin and no ranking failure; `EXPLAIN` of L0 never names `ix_saved_item_embedding`; the retrieval-speed test's plan stays a Sort over the user's rows.

**Owner decision, separate from the fix:** keep or drop `ix_saved_item_embedding`. No query uses it, and it slows every insert. Keeping it costs nothing in recall now that the guard exists. Dropping it is a migration and a change to ADR 0007, so it needs Muhammed's approval. If per-user sizes later need approximate search, `hnsw.iterative_scan` alone is not enough (12 of 600 above). That would need its own ADR with recall measured on the eval set.

Rejected:

- **VACUUM or ANALYZE between tests in `tests/conftest.py`**: hides the plan hazard instead of fixing the query, and SAV-53 owns that file.
- **Raising `hnsw.ef_search`** or **turning on `hnsw.iterative_scan`**: still approximate, capped by `hnsw.max_scan_tuples`, and it would be a new setting for a path no application query uses.
- **Retries or skips**: forbidden, and they would hide a real planner hazard.

## Uncertainties

- Only Postgres 16.16 with pgvector 0.8.7 was tested (the version `docker/postgres` pins). Whether a later Postgres lets the HNSW index serve a prefix of the application's order is not verified; the guard test in step 2 would catch it.
- Vectors are 8-dimensional and synthetic, as in the suite. Graph behaviour at 1,024 dimensions differs. The planner logic and the filter-after-candidates scan do not.
- In the `vacuum-in-use` control run another test failed; the run's output was not kept, so which one is not known.

## Observations for other tickets (relayed through Jarvis)

- **SAV-51 (retrieval speed).** `test_a_typical_filtered_vector_search_takes_under_200_ms[entities]` failed in 3 of the suite runs here: a median of 229 ms at a load average of 4.2 (16:09 UTC), and two more runs (16:24 and 16:30 UTC, load about 2.4) whose medians were not recorded. In every scenario its L0 query plans as a scan of the user's rows plus a Sort, never the HNSW index, so this investigation does not explain those timings.
