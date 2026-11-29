#!/usr/bin/env bash
# SAV-51 reproduction recipe. Runs from a fresh worktree, without `.env`.
#
#   docs/investigations/sav-51/reproduce.sh <step> [arguments]
#
# Every value below is a dummy for a local, throwaway Compose project on
# loopback ports; none is a real credential. Override a port with the
# environment variable of the same name if it is taken. Postgres keeps the
# password a volume was first created with: if this project's volume already
# exists with another one, remove it (`docker compose -p <project> down --volumes`).
#
# Steps (run from the worktree root):
#   setup                     venv + Postgres and Redis of this Compose project
#   harness MODE DELAY RUNS   timeline harness (no pytest), one JSON line per run
#   media RUNS                the unchanged media test alone, RUNS times
#   deadline RUNS             tests/pipeline/test_worker_deadline.py, RUNS times
#   speed RUNS                tests/agent/search/test_retrieval_speed.py with the median probe
#   full                      the whole suite
#   unpatched DELAY           the five slow-tool tests as they are, children started DELAY s late
#   patched DELAY RUNS        the same five tests with proposed-test-fix.diff applied to a
#                             scratch copy (.sav51-scratch/, not tracked), children DELAY s late
#   mutant NAME               the patched tests against a mutant (no-shield | no-kill)
#   clean                     remove .sav51-scratch/
#   stop                      stop this Compose project (other projects are not touched)
#
# Each pytest run writes its complete output to $SAV51_OUT (default
# docs/investigations/sav-51/outputs/latest/) and prints its last line; the
# harness writes its per-run JSONL and its summary there. The folder is
# created before anything runs.
# Before every run the guard refuses to start while another pytest or mutmut
# runs, on the host or in a container.
set -euo pipefail

export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-savedagent-sav-51-media-timeout-investigation}"
export POSTGRES_USER=savely POSTGRES_PASSWORD=sav51-local POSTGRES_DB=savely
export POSTGRES_PORT="${POSTGRES_PORT:-45510}" REDIS_PORT="${REDIS_PORT:-46510}" API_PORT="${API_PORT:-47510}"
# Required by docker-compose.yml for services this recipe never starts.
export LOG_LEVEL=INFO EMBEDDING_DIMENSION=1024
export META_APP_SECRET=dummy-not-a-secret META_WEBHOOK_VERIFY_TOKEN=dummy-not-a-token
export COLLECTION_HINT_WINDOW_SECONDS=60 INGESTION_STATE_TTL_SECONDS=600
export TEST_DATABASE_ADMIN_URL="postgresql+asyncpg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@127.0.0.1:${POSTGRES_PORT}/postgres"
export TEST_REDIS_URL="redis://127.0.0.1:${REDIS_PORT}/0"

HERE=docs/investigations/sav-51
PLUGINS="$HERE/plugins"
OUT="${SAV51_OUT:-$HERE/outputs/latest}"
SCRATCH=.sav51-scratch
MEDIA_FILE=tests/pipeline/media/test_media.py
MEDIA_TEST="$MEDIA_FILE::test_a_cancellation_during_timeout_cleanup_still_kills_and_reaps_the_tool"
SLOW_TOOL_TESTS="deadline_leaves_no_live_tool or cancelled_task_stops or past_the_tool_timeout or cancellation_during_timeout"
PYTEST=(.venv/bin/pytest -p no:cacheprovider)

guard() {
  local host container
  host=$(pgrep -fl '[p]ytest|[m]utmut' | grep -v -e "$$" || true)
  container=$(docker ps -q | xargs -r docker inspect --format '{{.Name}} {{.Path}} {{join .Args " "}}' \
    | grep -E 'pytest|mutmut' || true)
  if [[ -n "$host$container" ]]; then
    echo "BUSY $(date -u +%T): another test run is active, not starting $1" >&2
    exit 3
  fi
}

conditions() {
  echo "== $1 $(date -u +%FT%TZ) $(uptime | sed 's/.*load/load/') swap: $(sysctl -n vm.swapusage)"
}

run_pytest() {  # name, then pytest arguments
  local name=$1
  shift
  guard "$name"
  conditions "$name"
  mkdir -p "$OUT"
  local status=0
  "${PYTEST[@]}" "$@" > "$OUT/$name.log" 2>&1 || status=$?
  echo "$name exit=$status: $(tail -1 "$OUT/$name.log")"
}

scratch_copy() {
  rm -rf "$SCRATCH"
  mkdir -p "$SCRATCH/tests/pipeline/media"
  cp "$MEDIA_FILE" "$SCRATCH/$MEDIA_FILE"
  patch --quiet -p1 -d "$SCRATCH" < "$HERE/proposed-test-fix.diff"
}

step=${1:?step}
shift
case $step in
  setup)
    [[ -d .venv ]] || uv venv --python 3.12
    uv pip install -e ".[dev]"
    docker compose -p "$COMPOSE_PROJECT_NAME" up --detach --wait db redis ;;
  harness)
    guard harness
    # Created before the experiment starts, so the collected runs can always be written.
    mkdir -p "$OUT"
    conditions "harness $*"
    PYTHONPATH=. .venv/bin/python "$HERE/media_timeout_timeline.py" \
      --mode "$1" --delay "$2" --runs "$3" --details "$OUT/harness-$1-$2-x$3.jsonl" \
      | tee "$OUT/harness-$1-$2-x$3.json" ;;
  media)
    for i in $(seq "$1"); do run_pytest "media-$i" -q "$MEDIA_TEST"; done ;;
  deadline)
    for i in $(seq "$1"); do run_pytest "deadline-$i" -q --durations=0 tests/pipeline/test_worker_deadline.py; done ;;
  speed)
    for i in $(seq "$1"); do
      PYTHONPATH="$PLUGINS" run_pytest "speed-$i" -q -p sav51_median_probe tests/agent/search/test_retrieval_speed.py
    done ;;
  full)
    run_pytest full ;;
  unpatched)
    SAV51_CHILD_START_DELAY="$1" PYTHONPATH="$PLUGINS" run_pytest "unpatched-delay-$1" \
      -v -p sav51_startup_delay "$MEDIA_FILE" -k "$SLOW_TOOL_TESTS" ;;
  patched)
    scratch_copy
    for i in $(seq "$2"); do
      SAV51_CHILD_START_DELAY="$1" PYTHONPATH="$PLUGINS" run_pytest "patched-delay-$1-$i" \
        -v --rootdir . -c pyproject.toml -p sav51_startup_delay "$SCRATCH/$MEDIA_FILE" -k "$SLOW_TOOL_TESTS"
    done ;;
  mutant)
    scratch_copy
    SAV51_MUTANT="$1" PYTHONPATH="$PLUGINS" run_pytest "patched-mutant-$1" \
      -v --rootdir . -c pyproject.toml -p sav51_mutants "$SCRATCH/$MEDIA_FILE" -k "$SLOW_TOOL_TESTS" ;;
  clean)
    rm -rf "$SCRATCH" ;;
  stop)
    docker compose -p "$COMPOSE_PROJECT_NAME" stop ;;
  *)
    echo "unknown step: $step" >&2
    exit 2 ;;
esac
