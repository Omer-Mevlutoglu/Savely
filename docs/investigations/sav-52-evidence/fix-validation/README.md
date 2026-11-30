# SAV-52 fix validation

Validation of the approved fix (Muhammed, 30 Nov 2026): the schema ranking query with search's tie-breakers and its regression test, search's exact-order and user-isolation guard, and the ADR 0014 clarification.

**Status: steps 1–3 done** on 30 Nov 2026, 15:01–15:05 UTC, in the slot Jarvis granted after SAV-51's release, at fix head `2a09b99a374af040d7424a851f73c2f537b88c25` (base `2b3e84c7575072b6c0f1d573167d231b85d40efd`). The results are below.

**Step 4 runs after this directory is committed**, on that exact commit, as Jarvis asked: the full suite must test the delivered SHA. Its log is kept outside the repository and its result is reported on SAV-52, so committing it cannot create an untested head.

## Results

Each step ran once. The outputs are complete. `commands.log` has every command with its time, SHA and exit code. `occupancy.log` has the runner checks before each step, with load, swap and memory; the 1-minute load was 3.0–5.0, coming down from a 15-minute average of 28.9 at the start. `environment.txt` has the versions. Plans are the probe's **instrumented** `EXPLAIN (ANALYZE, BUFFERS)` of each test's own statement, run once more just before the test runs it; their times describe that extra execution only.

| Step | Tree | Tests | Outcome | Actual plan |
|---|---|---|---|---|
| 1 | `2a09b99` (this worktree) | schema test, regression, guard as planned, guard pushed | **4 passed** (`head-run.log`) | guard: Sort over the user's rows (pushed: a disabled Sort, never the index). The two schema tests recorded **no plan** (see 1b) |
| 1b | `2a09b99` plus the probe fix (now committed) | the same four, **instrumentation-only re-run** | **4 passed** (`head-run-rerun.log`, `head-probe-rerun.jsonl`) | all four: Sort over the user's rows; pushed variants: disabled Sort. Never `ix_saved_item_embedding` |
| 2 | scratch worktree at `2a09b99` + `base-schema-query-distance-only.patch` (`base-query-applied.diff`) | schema test, regression | schema test **passed**; regression **failed as expected** (`base-query-run.log`) | regression: `Index Scan using ix_saved_item_embedding`, `Rows Removed by Filter: 40`, **0 rows** |
| 3 | the same scratch worktree + `mutation-search-ranking-without-tie-breakers.patch` (`mutation-applied.diff`), then removed | guard, both variants | as planned **passed**; pushed **failed as expected** (`mutation-run.log`) | as planned: Sort; pushed: `Index Scan using ix_saved_item_embedding`, `Rows Removed by Filter: 40`, **0 rows** |

Expected and returned ids:

- **Step 2, regression with the base query:** expected `[(f295f728-d13a-439d-a58e-2480451ff590, unit axis 0), (41f83bc6-1d00-4680-a609-d80f395ecb3e, unit axis 1)]`, returned `[]`. The full `-vv` diff is in `base-query-run.log`.
- **Step 3, pushed guard under the mutation:** expected the user's 20 nearest saves (the 20 ids are listed in `mutation-run.log`, first `627b9a5c-b4e0-49ef-9ae1-0f6ff3b44566`), returned `[]`.
- With the fix, steps 1 and 1b passed their assertions: the expected ids in order, at L0, and none of the 100 neighbouring saves.

Disclosures:

- **Step 1b is an extra run** of the four targeted tests, outside the granted counts. It was made only to record the missing plans, and its outcomes match step 1's. In step 1 the probe captured no statement for the two schema tests. The fixed query compiles to `ORDER BY (saved_item.embedding <=> $2) ASC NULLS LAST, …`, with parentheses that the probe's pattern `ORDER BY saved_item.embedding <=>` did not allow. The pattern is now `saved_item.embedding <=>`, matching both forms. Step 1's log and records are kept unchanged.
- In steps 2 and 3 the scratch worktree ran the probe as committed in `2a09b99` (the old pattern). It still captured both base-query and search statements, because neither has the parentheses.
- Every record's tree identity is right: steps 1 and 1b show this worktree at `2a09b99`; steps 2 and 3 show `sav-52-fix-check` at `2a09b99` with the patch listed in `git_changes`. `--sav52-log=PATH` was passed as one argument.
- The mutation was never committed; the production query is unchanged. The scratch worktree was removed after its evidence was saved.


## Inputs (never applied to the branch)

- `base-schema-query-distance-only.patch` turns `ranked_by_similarity` in `tests/db/test_db_schema.py` back into the base's distance-only order (`.order_by(distance)`, the base's `SavedItem.embedding.op("<=>")(question)`). It shows that the new regression test fails with the base query.
- `mutation-search-ranking-without-tie-breakers.patch` removes `saved_at DESC, id` from search's vector ranking in `app/agent/search/retrieval.py`. It shows that the guard detects the loss of the tie-breakers. It is a temporary mutation in a throwaway worktree; the production query is never changed.

## Bounded plan for the granted slot

Each step runs once. A failure is kept and reported, never retried. Before each step, check host and container runners. If one is active, wait and coordinate through Jarvis; never stop another stack.

```bash
pgrep -fl -- '(^|[ /])pytest( |$)|-m pytest|(^|[ /])mutmut( |$)'
docker ps --format '{{.Names}} {{.Command}}' | grep -iE 'pytest|mutmut'
```

Setup (this ticket's own Compose project, dummy values, no `.env`):

```bash
cd /Users/muhammederbay/Documents/Work/Personal_projects/SavedAgents-worktrees/sav-52-vector-ranking-investigation
export COMPOSE_PROJECT=savedagent-sav-52-vector-ranking-investigation
export POSTGRES_USER=savely POSTGRES_PASSWORD=sav52-synthetic POSTGRES_DB=savely \
  POSTGRES_PORT=55452 REDIS_PORT=56452 API_PORT=58452 LOG_LEVEL=INFO EMBEDDING_DIMENSION=8 \
  META_APP_SECRET=synthetic META_WEBHOOK_VERIFY_TOKEN=synthetic \
  COLLECTION_HINT_WINDOW_SECONDS=30 INGESTION_STATE_TTL_SECONDS=3600
docker compose --env-file /dev/null -p "$COMPOSE_PROJECT" up --build --detach --wait db redis
export TEST_DATABASE_ADMIN_URL=postgresql+asyncpg://savely:sav52-synthetic@localhost:55452/postgres
export TEST_REDIS_URL=redis://localhost:56452/0
export OUT=$PWD/docs/investigations/sav-52-evidence/fix-validation
export HEAD_SHA=$(git rev-parse HEAD)
export PROBE="-p scripts.investigations.sav52_pytest_probe --sav52-test=test_items_are_ranked_by_embedding_similarity --sav52-test=test_ranking_keeps_the_users_saves_among_nearer_saves_of_other_users --sav52-test=test_vector_ranking_is_exact_and_never_returns_another_users_saves"
export TESTS="tests/db/test_db_schema.py::test_items_are_ranked_by_embedding_similarity tests/db/test_db_schema.py::test_ranking_keeps_the_users_saves_among_nearer_saves_of_other_users tests/agent/search/test_retrieval.py::test_vector_ranking_is_exact_and_never_returns_another_users_saves"
```

`--sav52-log=PATH` is passed as one argument. As a separate argument, an existing log file would count as a path when pytest picks its root (see `../round-1/README.md`).

1. **The fix at its head.** The schema ranking test, the regression and both guard variants, expected to pass, each with its actual instrumented plan:

   ```bash
   .venv/bin/python -m pytest -p no:cacheprovider $PROBE --sav52-log=$OUT/head-probe.jsonl -vv $TESTS > $OUT/head-run.log 2>&1
   ```

2. **The regression with the base query.** In a throwaway detached worktree at the same head, with `base-schema-query-distance-only.patch` applied. The regression is expected to fail; the full `-vv` diff shows the expected and returned ids:

   ```bash
   export CHECK=/Users/muhammederbay/Documents/Work/Personal_projects/SavedAgents-worktrees/sav-52-fix-check
   git -C /Users/muhammederbay/Documents/Work/Personal_projects/Instgram_filter_agent worktree add --detach "$CHECK" "$HEAD_SHA"
   git -C "$CHECK" apply "$OUT/base-schema-query-distance-only.patch"
   git -C "$CHECK" diff > "$OUT/base-query-applied.diff"
   (cd "$CHECK" && "$OLDPWD/.venv/bin/python" -m pytest -p no:cacheprovider $PROBE --sav52-log=$OUT/base-query-probe.jsonl -vv \
     tests/db/test_db_schema.py::test_items_are_ranked_by_embedding_similarity \
     tests/db/test_db_schema.py::test_ranking_keeps_the_users_saves_among_nearer_saves_of_other_users) > $OUT/base-query-run.log 2>&1
   git -C "$CHECK" checkout -- .
   ```

3. **The guard under the mutation.** The same throwaway worktree, with `mutation-search-ranking-without-tie-breakers.patch` applied. The guard's pushed variant is expected to fail; the as-planned variant may pass, because a planner left alone may still filter first:

   ```bash
   git -C "$CHECK" apply "$OUT/mutation-search-ranking-without-tie-breakers.patch"
   git -C "$CHECK" diff > "$OUT/mutation-applied.diff"
   (cd "$CHECK" && "$OLDPWD/.venv/bin/python" -m pytest -p no:cacheprovider $PROBE --sav52-log=$OUT/mutation-probe.jsonl -vv \
     tests/agent/search/test_retrieval.py::test_vector_ranking_is_exact_and_never_returns_another_users_saves) > $OUT/mutation-run.log 2>&1
   git -C /Users/muhammederbay/Documents/Work/Personal_projects/Instgram_filter_agent worktree remove --force "$CHECK"
   ```

4. **The full offline suite, once, with the media tools.** The host has no `ffmpeg`, so the suite runs in a throwaway `python:3.12-bookworm` container on this ticket's Compose network. Like SAV-53's runner, it installs `ffmpeg` with apt and the project's existing dependencies with pip, from `git archive` of the head. No new dependency, live call or `.env` is involved:

   Run it on the commit that adds these results (the delivered head), with its log outside the repository (for example in the run folder), and report the result on SAV-52:

   ```bash
   git archive --format=tar "$HEAD_SHA" | docker run --rm -i --network "${COMPOSE_PROJECT}_default" \
     -e TEST_DATABASE_ADMIN_URL=postgresql+asyncpg://savely:sav52-synthetic@db:5432/postgres \
     -e TEST_REDIS_URL=redis://redis:6379/0 \
     python:3.12-bookworm bash -c 'set -euo pipefail
       mkdir /src && tar -xf - -C /src
       apt-get update -qq && apt-get install -y -qq --no-install-recommends ffmpeg >/dev/null
       useradd --create-home tester && chown -R tester /src && cd /src
       runuser -u tester -- python -m venv /home/tester/venv
       runuser -u tester -- /home/tester/venv/bin/pip install -q --editable ".[dev]"
       python --version; ffmpeg -version | head -1
       runuser -u tester -- env PATH=/home/tester/venv/bin:$PATH TEST_DATABASE_ADMIN_URL="$TEST_DATABASE_ADMIN_URL" TEST_REDIS_URL="$TEST_REDIS_URL" pytest -p no:cacheprovider' \
     > /path/outside/the/repository/full-suite.log 2>&1
   ```

5. **Cleanup and release.** Stop this ticket's Compose project only, then release the slot to Jarvis:

   ```bash
   docker compose --env-file /dev/null -p "$COMPOSE_PROJECT" stop
   ```

Every command, with its time, SHA and exit code, goes to `commands.log`, and every runner check to `occupancy.log`.
