# SAV-52 fix validation

Validation of the approved fix (Muhammed, 30 Nov 2026): the schema ranking query with search's tie-breakers and its regression test, search's exact-order and user-isolation guard, and the ADR 0014 clarification. **Status: pending.** Validation runs only in a test slot Jarvis grants, after SAV-51's release. Until then this directory holds only the inputs below; nothing here has been run.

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
     > $OUT/full-suite.log 2>&1
   ```

5. **Cleanup and release.** Stop this ticket's Compose project only, then release the slot to Jarvis:

   ```bash
   docker compose --env-file /dev/null -p "$COMPOSE_PROJECT" stop
   ```

Every command, with its time, SHA and exit code, goes to `commands.log`, and every runner check to `occupancy.log`.
