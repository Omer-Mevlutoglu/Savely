# SAV-51: media timeout-clean-up cancellation test, worker-deadline and retrieval-speed tests

Findings only. No app code, test, assertion, timeout or shared file was changed. The
proposed fix is in [`sav-51/proposed-test-fix.diff`](sav-51/proposed-test-fix.diff)
and is **not applied**.

## What was investigated, and where

| | |
|---|---|
| Base (`origin/main`) | `2b3e84c7575072b6c0f1d573167d231b85d40efd` |
| SAV-50 equivalent | `ee469d92cbafeb50626056b2bb1d1594cd2a05d7`. Its diff from base touches only `app/models/`, ADR 0010 and model-client tests and fixtures. `app/pipeline`, `app/agent`, `tests/pipeline`, `tests/agent`, `tests/conftest.py` and `pyproject.toml` are byte-identical to base. |
| Investigated code | `app/pipeline/media/tools.py` and `tests/pipeline/media/test_media.py` at base, unchanged |
| Machine | Apple M3, 8 cores, 24 GB, macOS 27.0.1 (26A434), arm64 |
| Tools | CPython 3.12.15 (uv), uv 0.13.1, Docker 29.8.2, Compose v5.5.1. `/bin/sh` runs bash 3.2.57. ffmpeg and ffprobe aren't installed, so their two tests are skipped. |
| Compose | Own project `savedagent-sav-51-media-timeout-investigation`, Postgres `127.0.0.1:45510`, Redis `127.0.0.1:46510`, dummy local credentials, no `.env` |


## 1. Media: `test_a_cancellation_during_timeout_cleanup_still_kills_and_reaps_the_tool`

### Cause (established)

The test's stand-in tool starts with SIGTERM allowed, and this test only works if the tool refuses SIGTERM. It refuses it only after its shell has run `trap '' TERM`. On this Mac, a newly written executable script needs about **200 ms** before its shell runs its first line, and the test writes a new wrapper in `tmp_path` on every run. The tool timeout sends SIGTERM at **0.30 s**, so on a normal run `trap` wins by about 100 ms. When the child is late by more than that, the sequence goes like this:

1. SIGTERM reaches the shell before `trap`, and it dies at once (return code −15).
2. `_stop` sees it exit and reaps it in a few milliseconds, at about 0.31 s.
3. The test's 0.5 s deadline has not fired yet, so no cancellation arrives during clean-up.
4. `_run` correctly raises `MediaToolError: slow_tool took longer than 0.3 s`, which is exactly the reported failure.

The test comment *"no signal can arrive before Python is ready"* is true for the Python child after `exec`, but not for the shell before it reaches `trap`.

This is a **scheduling assumption in the test**, not a production defect. In every failing run the production code did what ARCHITECTURE §3.3 and decision 0012 (Steps and resuming, point 4) require:

- it signalled only the exact child;
- it reaped it, with no zombie (`waitpid` reports no such child);
- it raised the tool's error, because the run's own deadline had not expired.

### Evidence

`sav-51/media_timeout_timeline.py` runs the test's scenario with the unchanged `FfmpegMediaTools`, the test's numbers (tool timeout 0.3 s, stop timeout 0.8 s, deadline 0.5 s) and a synthetic stand-in. Each run records:

- the spawn;
- when the shell finished `trap` (a builtin `: > file` right after it, so no process is added before `trap`);
- when Python started;
- SIGTERM and SIGKILL to the exact pid, by wrapping the returned `Process` in the harness process only;
- the return code and the exception;
- whether the deadline's cancellation came during the timeout clean-up (the deadline's `CancelledError` has the tool's `TimeoutError` as its context);
- whether the pid is still alive or unreaped afterwards.

One JSON line per run is kept in `sav-51/evidence/`.

**Unchanged scenario, natural runs (100 each):**

| Batch (UTC, 29 Nov) | Conditions | Failures | Shell done with `trap` after spawn (median / max) | SIGTERM after spawn |
|---|---|---|---|---|
| 15:29 | load 9.9 → 5.2, swap 10.5 of 11.3 GB; SAV-53's mutmut had just ended | 0 / 100 | 199 ms / 293 ms (closest pass 10 ms before SIGTERM) | 303–314 ms |
| 15:33 (`test-x100-1533Z`) | SAV-53's containerized pytest running at the same time; load 5.5 | **19 / 100** | 254 ms / 303 ms | 300–302 ms after spawn |
| 15:37 (`test-x100-1537Z`) | SAV-53's containerized pytest started 1 s after this batch; load 4.1, swap 8.1 of 9.2 GB | **8 / 100** | 215 ms / 304 ms | 300–302 ms after spawn |
| 15:47 (`test-x100-1547Z`) | No other test process at the start, two seen at the end (15:49:32); load 3.2 → 5.6, swap 8.0 of 9.2 GB | 0 / 100 | 188 ms / 220 ms | 300–302 ms after spawn |

The 15:29 batch's detail files were overwritten when the harness was extended; its numbers above are from its printed summary. Its test-mode code path was unchanged.

**Every failing run** (27 of 27):

- return code −15;
- no `trap` marker;
- no SIGKILL;
- no cancellation during clean-up;
- elapsed at most 0.317 s;
- the exact pid was reaped and not alive.

**Every passing run:** `trap` finished before SIGTERM (by as little as 2 ms), then SIGKILL at about 1.10 s, return code −9, and the deadline's cancellation arrived during clean-up. Outcome and readiness separate perfectly.

**Where the 200 ms goes** (Popen, 15 runs each). The time is spent before the shell's first line, not in the shell or in Python:

| Script | `Popen` returns | Shell's first line |
|---|---|---|
| Newly written each run | 4 ms | 198 ms median, 214 ms max |
| The same script reused | 1 ms | 6 ms median; its first run 189 ms |

`/bin/sh -c :` alone takes 3 ms. A new file carries `com.apple.provenance`, and `syspolicyd`, `xprotectd` and `amfid` run on this Mac. A macOS first-execution check of new executables is the likely mechanism, but which component does it is **not established**.

**Bounded reproduction**: the same harness stops the exact child with SIGSTOP right after spawn and continues it later, which is what a child that is not scheduled in time looks like:

| Mode | Runs | Result |
|---|---|---|
| `paused` 0.35 s and 0.45 s (unchanged test setup) | 40 | **40 × `MediaToolError: slow_tool took longer than 0.3 s`**: return code −15 at 0.30–0.32 s, no SIGKILL, reaped, no cleanup cancellation. This deterministically reproduces the reported failure. |
| `late-start` 0.4 s (control: the shell sleeps *after* `trap`) | 20 | 20 × `TimeoutError`, SIGKILL at 1.10 s, reaped. A late child that already refuses SIGTERM is fine. |
| `inherited` 0.45 s and 1.5 s (proposed fix, paused the same way) | 30 | 30 × `TimeoutError`, the cancellation arrived during clean-up every time, SIGKILL at 1.10–1.11 s, return code −9, reaped. With a 1.5 s pause, the child is killed while still stopped. |

A first injection that ran `sleep` before `trap` was dropped. Bash 3.2 did not die on SIGTERM until its foreground `sleep` ended (elapsed ≈ 0.6 s), which is not what a descheduled shell does.

### Base vs SAV-50

All the code this test runs is byte-identical at base `2b3e84c` and SAV-50's `ee469d9`. The failure mechanism is a timing race between the child's start and a fixed 0.3 s timeout, and the branch does not touch it. Results from the same test under comparable conditions, run alternately in the same session with the same Compose services and no other test process at the start of any run:

| SHA | Runs | Failures |
|---|---|---|
| base `2b3e84c` | 20 (15:45 and 15:56) | 1 |
| `ee469d9` | 18 (15:46 and 15:55) | 4 |

Every failure with captured output (3 of 3) was `MediaToolError: slow_tool took longer than 0.3 s` at `tools.py:289`. Every pass took 4.13–4.25 s. No branch regression is shown or implied.

### Production risk, separately

- **None found in this path.** In 390 recorded synthetic runs, no child was left alive or unreaped. In both orders (deadline during clean-up, or child gone before it), the exception follows the documented contract. The shield in `_stop_even_if_cancelled` behaved as designed whenever the scenario was really exercised.
- **Not tested here:** a cancellation that arrives *during* `asyncio.create_subprocess_exec`. CPython 3.12 closes the transport, which kills the child, and waits for it. This is outside this ticket's scenario, and no evidence points to it.
- Real `ffmpeg`/`ffprobe` are signed, reused binaries and don't refuse SIGTERM, so the test's readiness race has no production counterpart.

### The same gap in two sibling tests (not observed failing)

`slow_tool(ignore_terminate=True)` is also used by:

- `test_a_run_past_the_tool_timeout_stops_the_tool`: SIGTERM at 0.5 s. If the shell is not ready by then, the shell dies before Python writes the pid, and `wait_for_pid` raises "the tool never recorded its pid" after 3 s.
- `test_a_run_cancelled_by_its_deadline_leaves_no_live_tool[needs-kill]`: if the shell is not ready, the test still passes, but the SIGKILL path is not exercised.

## Proposed smallest fix (not applied; owner review first)

Test-only, in `tests/pipeline/media/test_media.py`, 30 lines added and 6 changed: [`sav-51/proposed-test-fix.diff`](sav-51/proposed-test-fix.diff). No app code, timeout, retry, skip or `conftest.py` change, and every existing assertion is kept.

1. **Refuse SIGTERM from the child's first instruction.** A `refusing_sigterm()` context manager blocks SIGTERM (`signal.pthread_sigmask`) in the test's thread while the tool is started and run, and restores the mask afterwards.
   - A forked child inherits that mask, so an early SIGTERM stays pending instead of killing the shell, and `trap '' TERM` then discards it.
   - SIGKILL can't be blocked, so the stop-then-kill-then-reap path is exercised every time, however late the child is scheduled.
   - It is used in the three `ignore_terminate=True` tests.
   - The test process itself only has SIGTERM delayed in that thread, for about 1.1 s at most.
2. **Prove the scenario happened.** The failing test also asserts that the deadline's `TimeoutError` comes from a `CancelledError` raised inside the tool-timeout handler. Without this, a scheduling surprise could make the test pass without a cancellation ever arriving during clean-up.

**Remaining assumption after the fix:** the parent's event loop must start the tool and fire the 0.3 s tool timeout before the 0.5 s deadline. Measured spawn: 4–17 ms. If that ever fails, the new assertion fails loudly instead of passing for the wrong reason.

**Verification once approved:**

- the patched test passes repeatedly: done ahead of approval, from a scratch copy, without editing the repository file. The five slow-tool tests passed 10 of 10 times (15:49–15:51);
- the harness's `inherited` mode passes with the child paused 0.45 s and 1.5 s, where the unchanged setup fails 40 of 40;
- mutation checks, run serially in the pytest slot: removing the shield loop in `_stop_even_if_cancelled`, or the SIGKILL step in `_stop`, must make the patched test fail.

Alternatives not proposed:

- A longer tool timeout or a reused script only shrinks the window. That is a timing relaxation, not determinism.
- Retries or skips are excluded by the ticket.
- Changing `FfmpegMediaTools` is not justified, because it is not at fault.

## 2. `tests/pipeline/test_worker_deadline.py`

**Quiet-machine results: no failure.**

| SHA | File runs | Result |
|---|---|---|
| base | 6 | 24 of 24 tests passed (12.9–13.3 s per run) |
| `ee469d9` | 3 | 12 of 12 tests passed |

The file also passed inside the base full suite (§4). No other test process was running at the start of any of these runs.

**History** (other tickets' records, not reproduced here):

- the `…requeued_by_a_later_sweep_and_resumes` failure at `:379` (the resumed run went past its 0.4 s deadline, and arq then gave up);
- the `…stalled_by_the_owners_lock…` failure at `:184`;
- `…last_try…` on SAV-41, while the reported load average was 33–57;
- 1 of 4 runs failing on a clean `origin/main` checkout during SAV-41.

**Cause, as far as the evidence goes.** These tests give a whole indexing run a fixed wall-clock budget: a 0.4 s run deadline, 0.3 s to record a failure, and a 1.0 s arq job timeout. That budget has to cover real Postgres and Redis round trips, lock waits and arq polling in the Docker VM. When the host or the VM is CPU-saturated or swapping, those calls take longer and the budgets run out. That matches the failures recorded under load and the clean results here.

**What is not shown:**

- No per-step timings under load exist, so the exact step that overruns is not identified.
- Nothing connects these tests to the media failure. They start no subprocess, and their media tools are fakes. The media failure has its own established mechanism (§1).

**Proposed next step (Muhammed to choose, no ticket created).** Make these tests independent of machine speed without loosening the limits:

- drive the "too slow" moments with events the test controls (the owner lock is already held from another connection), instead of racing a 0.4 s budget against real I/O;
- first record per-step durations of one failing run, to confirm which wait overruns.

It is the same class of problem as §1, but a separate cause and a separate change.

## 3. `tests/agent/search/test_retrieval_speed.py` (200 ms median, unchanged)

**Quiet-machine results: no failure, about 8× headroom.** The medians were read without touching the test: a pytest plugin loaded with `-p` records every `statistics.median` the test computes.

| SHA | Runs | `entities` median | `area-hints` median |
|---|---|---|---|
| base | 3 | 22.3–23.5 ms | 8.1–12.1 ms |
| `ee469d9` | 3 | 22.5–23.1 ms | 8.1–10.4 ms |

Each test seeds 600 places and measures 5 searches after one warm-up. The base full suite also passed this file. The 200 ms requirement is unchanged.

**Recorded failures elsewhere:**

- 223 ms on SAV-50 at `074870f` (four suites that also failed the HNSW ranking test);
- 1.263 s on SAV-41, under a reported load average of 33–160, with swap almost full and a third-party OpenSearch container using 211–353 % CPU in the shared Docker VM.

**Cause, as far as the evidence goes.** The limit is a wall-clock median against Postgres in the shared Docker VM. On a quiet machine the query takes about 23 ms; under heavy contention it took 10× to 55× longer. That is consistent with load, but not proven: no profile or `EXPLAIN (ANALYZE)` was captured during a slow run.

Nothing links it to the media failure; it starts no subprocess. Its relation to the HNSW ranking failure (`tests/db/test_db_schema.py:344`, which also failed in this session's base full suite) is unknown. That one belongs to SAV-52.

**Proposed next step (Muhammed to choose).** The requirement is a performance criterion, so whether a single noisy wall-clock sample can enforce it is a policy decision, not a test bug. Options, none of which loosens the 200 ms:

- run it as a performance check whose precondition is a quiet machine, checked and reported;
- record `EXPLAIN (ANALYZE, BUFFERS)` for the measured query, so a slow run shows whether the plan or the machine changed.

I suggest coordinating with SAV-52, through Jarvis, before deciding, because it is looking at the same query path.

## 4. Full suite at base

Base `2b3e84c`, 15:41:50–15:43:32 UTC: **1 failed, 1898 passed, 48 skipped** (98.8 s). The failure was `tests/db/test_db_schema.py::test_items_are_ranked_by_embedding_similarity` (`:344`, 1 of 2 rows returned, the same HNSW symptom as on SAV-50; for SAV-52). The media, worker-deadline and retrieval-speed tests passed in this run.

**Not a quiet run:** SAV-53's containerized pytest started 7 s after this run began, and the two overlapped. No full suite was run at `ee469d9`; its comparison above is limited to the three files.

## Commands

```sh
# worktree, venv, Compose (dummy local credentials, no .env)
git -C <main repo> fetch origin
git -C <main repo> worktree add <worktrees>/sav-51-media-timeout-investigation -b sav-51-media-timeout-investigation origin/main
uv venv --python 3.12 && uv pip install -e ".[dev]"
docker compose -p savedagent-sav-51-media-timeout-investigation up --detach --wait db redis   # 127.0.0.1:45510 / 46510

# timeline harness (no pytest; checked with pgrep first)
PYTHONPATH=. .venv/bin/python docs/investigations/sav-51/media_timeout_timeline.py --mode test --runs 100 --details <file>.jsonl
PYTHONPATH=. .venv/bin/python docs/investigations/sav-51/media_timeout_timeline.py --mode paused --delay 0.45 --runs 20
PYTHONPATH=. .venv/bin/python docs/investigations/sav-51/media_timeout_timeline.py --mode inherited --delay 1.5 --runs 10

# pytest, one process at a time, after `pgrep -fl pytest` showed none
TEST_DATABASE_ADMIN_URL=postgresql+asyncpg://savely:<local>@127.0.0.1:45510/postgres \
TEST_REDIS_URL=redis://127.0.0.1:46510/0 .venv/bin/pytest -p no:cacheprovider [<target>]
```

The SAV-50 comparison ran in a detached worktree, `SavedAgents-worktrees/sav-51-compare-ee469d9`, with its own venv and the same Compose services. It was removed afterwards.
