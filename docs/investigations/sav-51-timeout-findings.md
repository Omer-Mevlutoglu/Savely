# SAV-51: media timeout-clean-up cancellation test, worker-deadline and retrieval-speed tests

The investigation changed no app code, test, assertion, timeout or shared file. The
fix it proposed, [`sav-51/proposed-test-fix.diff`](sav-51/proposed-test-fix.diff),
was reviewed (APPROVE at `8e0863b`). Muhammed approved applying it on 30 Nov 2026,
and it is **applied** to `tests/pipeline/media/test_media.py` in the SAV-51
implementation commit that follows `8e0863b`, unchanged from the diff. The sections
below describe the investigation as it stood before that commit.

Evidence comes in two kinds, and this report keeps them apart:

- **Harness results** come from `sav-51/media_timeout_timeline.py`. It reproduces the test's scenario and checks the child through the parent's own process handle; it is not the pytest test.
- **Full-test results** are pytest runs of the real tests, or of the proposed patch applied to an untracked scratch copy.

Round 0 is the first report at `866ee04`. Round 1 is the correction round requested in review; its new evidence is labelled "round 1".

To reproduce from a fresh worktree without `.env`, use [`sav-51/reproduce.sh`](sav-51/reproduce.sh). Every captured pytest output, and what was not retained, is listed in [`sav-51/outputs/README.md`](sav-51/outputs/README.md).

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
| `inherited` 0.45 s and 1.5 s (the proposed SIGTERM block, paused the same way) | 30 | **Harness only:** 30 × `TimeoutError`, the cancellation arrived during clean-up every time, SIGKILL at 1.10–1.11 s, return code −9, reaped. With a 1.5 s pause, all 10 records have no `child_ready`: the child was killed while still stopped, before its Python could write a pid. The harness checks that pid through the parent's handle, so it passes. The test as first proposed (`866ee04`) still read the pid from the file and would have failed. See "Remaining startup bound" below. |

A first injection that ran `sleep` before `trap` was dropped. Bash 3.2 did not die on SIGTERM until its foreground `sleep` ended (elapsed ≈ 0.6 s), which is not what a descheduled shell does.

### Cross-ticket observation: SAV-49 full rerun (added in round 2)

This was reported by the Developer on SAV-51, in comment `01a2285b-509d-71cf-ab25-1cb82d19a559`. It is not re-run or independently verified here.

- **Code and command:** SAV-49's full offline rerun at `b52c7d743f3937dfc33c85ec35abf3805fb9adc2` (no change to `app/pipeline/media/` or `tests/pipeline/media/`), `pytest -p no:cacheprovider -rA --durations=25`, 29 Nov 17:27:22–17:29:03 UTC.
- **Load:** 5.39 / 5.98 / 5.37 before the run.
- **Result:** 1954 passed, 57 skipped, **2 failed**. Both failures are in `tests/pipeline/media/test_media.py`:
  - the investigated test, with `MediaToolError: slow_tool took longer than 0.3 s` at `tools.py:289`;
  - `test_a_run_cancelled_by_its_deadline_leaves_no_live_tool[terminates]`, with `TimeoutError: the tool never recorded its pid` at `test_media.py:196`. `[needs-kill]` passed.
- **After the run:** no `slow_tool` process was left.

These are the same two signatures this report explains (§1 and "The same start-up dependence in sibling tests"). They are kept as observations: the run had no timeline instrumentation, so it doesn't show which child was late, and it doesn't establish load as the explanation.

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

### The same start-up dependence in sibling tests

These tests read the child's pid from the file its Python writes (`wait_for_pid`). A child that dies before its Python starts never writes it, so each of these **fails** with `TimeoutError: the tool never recorded its pid` after 3 s:

- `test_a_run_past_the_tool_timeout_stops_the_tool`;
- `test_a_run_cancelled_by_its_deadline_leaves_no_live_tool[needs-kill]`. Correction: the round-0 report said this one would pass without exercising SIGKILL. It fails instead, because its pid-file assertion runs first.
- `test_a_run_cancelled_by_its_deadline_leaves_no_live_tool[terminates]`, newly found in round 1. Its child doesn't refuse SIGTERM, so a child that isn't running Python by the 0.5 s deadline dies without a pid file.

Until round 1 none of them had failed in a recorded natural run. In round 1, `[terminates]` failed once without any injected delay, in the full suite at 17:06 (§4). They were also made to fail by starting the child late through the read-only `sav51_startup_delay` plugin (full-test results, unpatched files, `outputs/round-1/unpatched-delay-*.log`):

| Child started | `[terminates]` | `[needs-kill]` | `…cancelled_task…` | `…past_the_tool_timeout…` | `…cancellation_during_timeout_cleanup…` |
|---|---|---|---|---|---|
| 0.45 s late | FAILED (never recorded its pid) | passed | passed | passed | FAILED (`MediaToolError: slow_tool took longer than 0.3 s`) |
| 1.5 s late | FAILED (pid) | FAILED (pid) | passed | FAILED (pid) | FAILED (`MediaToolError`) |

## Proposed smallest fix (applied after owner approval, 30 Nov 2026)

Test-only, in `tests/pipeline/media/test_media.py`, 69 lines added and 14 changed: [`sav-51/proposed-test-fix.diff`](sav-51/proposed-test-fix.diff), revised in round 1. No app code, timeout, retry, skip or `conftest.py` change.

1. **Refuse SIGTERM from the child's first instruction.** `refusing_sigterm()` blocks SIGTERM (`signal.pthread_sigmask`) in the test's thread while the tool is started and run, and restores the mask afterwards.
   - A forked child inherits that mask, so an early SIGTERM stays pending instead of killing the shell, and `trap '' TERM` then discards it.
   - SIGKILL can't be blocked, so the stop-then-kill-then-reap path runs however late the child is scheduled.
   - It is used in the three tests whose tool must refuse SIGTERM.
   - The test process only has SIGTERM delayed in that one thread, for about 1.1 s at most.
2. **Check the exact child through the parent's handle, not through the child (new in round 1).** `started_tools(monkeypatch)` keeps the `Process` handle of every child the tools start. It wraps `asyncio.create_subprocess_exec` for that test only, so the child is the one the code under test started and signals. `assert_stopped_and_reaped()` then requires:
   - exactly one child;
   - its return code is minus the expected signal (SIGKILL for a tool that refuses SIGTERM, SIGTERM for one that doesn't), which proves how it ended;
   - it no longer exists (`os.kill(pid, 0)`);
   - it is reaped (`os.waitpid(pid, WNOHANG)` raises `ChildProcessError`, so no zombie is left);
   - if the child got as far as writing its pid, that pid is the handle's.

   This replaces the pid-file read in the three tests above and in the two `[…by_its_deadline…]` cases. The old check, "the pid the child wrote is not running", becomes "the parent's own child was killed by the expected signal, is gone and is reaped". That is stronger, and it holds when the child never ran. Owner question: is the pid file now being optional acceptable? It can't exist when the kill lands before the child's Python starts.

   `test_a_cancelled_task_stops_the_tool_and_stays_cancelled` keeps `wait_for_pid` unchanged: there it is the readiness gate before cancelling, and a late child just makes it wait longer.
3. **Prove the scenario happened.** The failing test also asserts that the deadline's `TimeoutError` comes from a `CancelledError` raised inside the tool-timeout handler. Without this, a scheduling surprise could make the test pass without a cancellation ever arriving during clean-up.

All existing assertions on the outcome, the elapsed bound (`< 0.3 + 2 × 0.8 + 0.5` s) and the never-written marker are kept, with the same numbers.

### Remaining startup bound

- **Child side: none left in the patched tests.** A child stopped until after SIGKILL is killed while still stopped and reaped. Its pid comes from the handle, so the test no longer needs it to run.
- **Parent side: unchanged.** The test's own event loop must start the tool and fire the 0.3 s tool timeout before the 0.5 s deadline (measured spawn 4–17 ms). If that fails, assertion 3 fails loudly instead of passing for the wrong reason.

### Verification

**Harness only (round 0):** `inherited` mode, child paused 0.45 s and 1.5 s, 30 of 30 runs as above. The unchanged setup fails 40 of 40 under the same pauses. This verifies the SIGTERM block, not the revised test.

**Full test, round 0, superseded:** the first proposed patch passed 10 of 10 runs of the five slow-tool tests, with no start-up delay (15:49–15:51 UTC). Only the summary lines were kept. That patch is replaced by the revised one, so these runs don't verify it.

**Full test, round 1, the revised patch.** It was applied with `patch -p1` to an untracked copy at `.sav51-scratch/tests/pipeline/media/test_media.py`; the repository file was not edited. The five slow-tool tests ran with `-k "deadline_leaves_no_live_tool or cancelled_task_stops or past_the_tool_timeout or cancellation_during_timeout"`, and every child was started late (SIGSTOP right after spawn, SIGCONT later) by `plugins/sav51_startup_delay.py`. Commands are `reproduce.sh unpatched|patched|mutant`, outputs are in `outputs/round-1/`, and runs were taken 29 Nov 16:44–16:50 UTC at worktree head `866ee04` with the round-1 files present:

| Run | Child started | Result |
|---|---|---|
| `patched-delay-0-{1,2,3}` | stopped and continued at once (delay 0) | 3 × 5 passed |
| `patched-delay-0.45-{1,2,3}` | 0.45 s late | 3 × 5 passed |
| `patched-delay-1.5-{1,2,3}` | 1.5 s late | 3 × 5 passed. In each run the plugin's summary lists three children killed while still stopped ("gone before SIGCONT"), and the cancelled-task test's child continued after 1.50 s (that test waits for its pid). The fifth test (`…past_the_tool_timeout…`, SIGKILL at about 1.3 s) ended before its SIGCONT was due, so it has no line. |
| `unpatched-delay-0.45`, `unpatched-delay-1.5` | the files as they are | 2 and 4 of 5 failed (table above) |
| `patched-mutant-no-shield` | no delay plugin; `_stop_even_if_cancelled` without the shield | `…cancellation_during_timeout_cleanup…` FAILED: `assert None == -SIGKILL` (the cancellation cut the stop short, so the child was not reaped); 4 passed |
| `patched-mutant-no-kill` | no delay plugin; `_stop` without SIGKILL | `[needs-kill]`, `…past_the_tool_timeout…` and `…cancellation_during_timeout_cleanup…` FAILED; 2 passed |

The mutants replace one method in the pytest process only (`plugins/sav51_mutants.py`); the app's files are unchanged.

**Limits:**

- 9 runs per patched case is a small sample.
- The delay plugin stops the child a few milliseconds after spawn. The ~200 ms first-line latency measured above makes it very likely, but not certain, that the stop lands before `trap`; the patched tests don't depend on that.
- These runs didn't overlap another test run at their start (checked on the host and in containers before each one). SAV-53 started a containerized full run at 16:50:37, three seconds after the last mutant run ended.

Alternatives not proposed:

- A longer tool timeout or a reused script only shrinks the window. That is a timing relaxation, not determinism.
- Retries or skips are excluded by the ticket.
- Changing `FfmpegMediaTools` is not justified, because it is not at fault.

## 2. `tests/pipeline/test_worker_deadline.py`

**Results in this session: no failure.** No other test runner was active at the start of each run. That doesn't prove exclusive use for a whole run.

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

**Cross-ticket observation (SAV-52, added in round 2).** This was reported by SAV-52's Developer and relayed by Jarvis in SAV-51 comment `01a2282c-4999-70a5-9a67-57c12561f0ce`. It is **pending independent verification**: SAV-52's exact-SHA review was still open. SAV-51 did not re-run it.

- **Where it ran:** SAV-52's findings head `ab6d47936b26e31ff06886d70f3282914077b947`, base `2b3e84c7575072b6c0f1d573167d231b85d40efd`, compared with `ee469d92cbafeb50626056b2bb1d1594cd2a05d7`. SAV-52 changes only investigation artifacts.
- **Result:** one full suite gave **1,898 passed, 48 skipped, 1 failed**. The failure was `tests/pipeline/test_worker_deadline.py::test_a_start_stalled_by_the_owners_lock_is_retried_before_arq_cancels_it`; the HNSW ranking test passed in that run.
- **Conditions:** SAV-52 reports 25 test starts between 16:09 and 16:35 UTC on 29 Nov. They were made after its Developer missed the scheduling note for the SAV-51 reservation (SAV-52 comments `01a2282a-276a-7914-9045-4ebdfad5cef5` and `01a2282a-c466-7399-b120-7cbf18b0bec7`). Each waited until no other pytest was running, but they are **not** an exclusively reserved quiet session and may have overlapped other work.
- **Not retained:** one SAV-52 control run had another failure whose output was not kept. Its identity is unknown, and it is not counted here as a deadline failure or as any diagnosed case.

So the same test that failed on SAV-50 at `:184` also failed once on another investigation branch with unchanged pipeline code. That is consistent with a timing-sensitive test. It does not establish load as the cause.

**Hypothesis, not an established cause.** These tests give a whole indexing run a fixed wall-clock budget: a 0.4 s run deadline, 0.3 s to record a failure, and a 1.0 s arq job timeout. That budget has to cover real Postgres and Redis round trips, lock waits and arq polling in the Docker VM. If the host or the VM is busy, those calls take longer and the budgets run out. This fits the failures recorded under heavy load and the clean runs here. It is still a hypothesis: no failing run has per-step timings, and the SAV-52 failure's load was not reported.

**What is not shown:**

- No per-step timings under load exist, so the exact step that overruns is not identified.
- Nothing connects these tests to the media failure. They start no subprocess, and their media tools are fakes. The media failure has its own established mechanism (§1).

**Proposed next step (Muhammed to choose, no ticket created).** Make these tests independent of machine speed without loosening the limits:

- drive the "too slow" moments with events the test controls (the owner lock is already held from another connection), instead of racing a 0.4 s budget against real I/O;
- first record per-step durations of one failing run, to confirm which wait overruns.

It is the same class of problem as §1, but a separate cause and a separate change.

## 3. `tests/agent/search/test_retrieval_speed.py` (200 ms median, unchanged)

**Results in this session: no failure, about 8× headroom.** No other test runner was active at the start of each run. The medians were read without touching the test: a pytest plugin loaded with `-p` records every `statistics.median` the test computes.

| SHA | Runs | `entities` median | `area-hints` median |
|---|---|---|---|
| base | 3 | 22.3–23.5 ms | 8.1–12.1 ms |
| `ee469d9` | 3 | 22.5–23.1 ms | 8.1–10.4 ms |

Each test seeds 600 places and measures 5 searches after one warm-up. The base full suite also passed this file. The 200 ms requirement is unchanged.

**Recorded failures elsewhere:**

- 223 ms on SAV-50 at `074870f` (four suites that also failed the HNSW ranking test);
- 1.263 s on SAV-41, under a reported load average of 33–160, with swap almost full and a third-party OpenSearch container using 211–353 % CPU in the shared Docker VM.

**Cross-ticket observation (SAV-52, added in round 2).** This was reported by SAV-52's Developer and relayed in SAV-51 comment `01a2282c-4999-70a5-9a67-57c12561f0ce`. It is **pending independent verification**, and SAV-51 did not re-run it. The head, base and comparison SHAs are the ones given in §2, and so is the scheduling caveat: 25 starts between 16:09 and 16:35 UTC, after the missed scheduling note, so not an exclusively reserved quiet session.

`test_a_typical_filtered_vector_search_takes_under_200_ms[entities]` failed in three suite runs other than the one in §2:

| Run | Reported load average | Median |
|---|---|---|
| 1 | 4.2 | 229 ms |
| 2 | about 2.4 | not retained |
| 3 | about 2.4 | not retained |

SAV-52 reports that the search's first level (L0) used a scan of the user's rows plus a Sort, not the HNSW index.

**Two questions to keep apart:**

- **Timing:** how long that scan and Sort take, which is what this test measures;
- **Recall:** which rows HNSW returns, which is what `tests/db/test_db_schema.py:344` checks.

SAV-52's plan observation does not establish the cause of the slow medians. These failures came at moderate reported load averages (2.4–4.2), not only under the heavy load SAV-41 reported. So load average alone doesn't explain them, and load sensitivity stays a hypothesis.

**Hypothesis, not an established cause.** The limit is a wall-clock median against Postgres in the shared Docker VM. In this session the query took about 23 ms; failing runs elsewhere took 229 ms to 1.263 s. That is consistent with contention for the Docker VM, but not proven: no profile or `EXPLAIN (ANALYZE)` from a slow run is retained in SAV-51.

Nothing links it to the media failure; it starts no subprocess. If SAV-52's L0 plan report holds, the timed path is a scan plus a Sort, not the HNSW index whose recall `tests/db/test_db_schema.py:344` tests. The timing question and the HNSW recall question stay separate, and the recall question belongs to SAV-52.

**Proposed next step (Muhammed to choose).** The requirement is a performance criterion, so whether a single noisy wall-clock sample can enforce it is a policy decision, not a test bug. Options, none of which loosens the 200 ms:

- run it as a performance check whose precondition is a quiet machine, checked and reported;
- record `EXPLAIN (ANALYZE, BUFFERS)` for the measured query, so a slow run shows whether the plan or the machine changed.

I suggest coordinating with SAV-52, through Jarvis, before deciding, because it is looking at the same query path.

## 4. Full suite at base

Base `2b3e84c`, 15:41:50–15:43:32 UTC: **1 failed, 1898 passed, 48 skipped** (98.8 s). The failure was `tests/db/test_db_schema.py::test_items_are_ranked_by_embedding_similarity` (`:344`, 1 of 2 rows returned, the same HNSW symptom as on SAV-50; for SAV-52). The media, worker-deadline and retrieval-speed tests passed in this run.

**Not a quiet run:** SAV-53's containerized pytest started 7 s after this run began, and the two overlapped. No full suite was run at `ee469d9`; its comparison above is limited to the three files.

**Round 1, worktree head `866ee04` with the round-1 files present** (test and app files identical to base), 17:06:14 UTC, no other runner at its start or end (not proof of exclusive use throughout): **2 failed, 1897 passed, 48 skipped** (100.8 s), in `outputs/round-1/full-attempt-2.log`. The two failures:

- `tests/db/test_db_schema.py::test_items_are_ranked_by_embedding_similarity` again (SAV-52);
- `tests/pipeline/media/test_media.py::test_a_run_cancelled_by_its_deadline_leaves_no_live_tool[terminates]`, with `TimeoutError: the tool never recorded its pid`, without any injected delay. Its child had not written its pid by the time it was killed. This is a natural case of the start-up dependence described in §1, in a sibling of the investigated test. The revised proposal covers it.

The earlier attempt at 16:55:24 is invalid (recipe password mismatch, 442 errors), as listed in the outputs index. **The full-suite gate is not green.** Both failures are on unchanged code and stay open; no waiver is implied.

## Reproducing (round 1: runnable without `.env`)

[`sav-51/reproduce.sh`](sav-51/reproduce.sh) holds the complete dummy Compose configuration:

- Postgres `127.0.0.1:45510`, Redis `127.0.0.1:46510` and API port `47510`, each overridable;
- the dummy values `docker-compose.yml` requires for services the recipe never starts;
- `TEST_DATABASE_ADMIN_URL` and `TEST_REDIS_URL` pointing at that project.

None of these is a real credential. Before every pytest run, the recipe refuses to start while another pytest or mutmut runs on the host or in a container. Each run's complete output goes to `$SAV51_OUT`.

From the worktree root:

```sh
docs/investigations/sav-51/reproduce.sh setup               # venv + this project's db and redis (round 2: verified from a fresh worktree)
docs/investigations/sav-51/reproduce.sh harness test 0 100   # timeline harness, unchanged scenario
docs/investigations/sav-51/reproduce.sh harness paused 0.45 20
docs/investigations/sav-51/reproduce.sh harness inherited 1.5 10
docs/investigations/sav-51/reproduce.sh media 10             # pytest tests/pipeline/media/test_media.py::test_a_cancellation_during_timeout_cleanup_still_kills_and_reaps_the_tool
docs/investigations/sav-51/reproduce.sh deadline 3           # pytest --durations=0 tests/pipeline/test_worker_deadline.py
docs/investigations/sav-51/reproduce.sh speed 3              # pytest -p sav51_median_probe tests/agent/search/test_retrieval_speed.py
docs/investigations/sav-51/reproduce.sh unpatched 1.5        # five slow-tool tests, children started 1.5 s late
docs/investigations/sav-51/reproduce.sh patched 1.5 3        # same, proposed patch on .sav51-scratch/
docs/investigations/sav-51/reproduce.sh mutant no-shield     # patched tests against a mutant
docs/investigations/sav-51/reproduce.sh full                 # the whole suite
docs/investigations/sav-51/reproduce.sh clean                # remove .sav51-scratch/
docs/investigations/sav-51/reproduce.sh stop                 # stop this Compose project only
```

The pytest plugins live in [`sav-51/plugins/`](sav-51/plugins/) and are loaded with `-p` from `PYTHONPATH=docs/investigations/sav-51/plugins`:

- `sav51_median_probe` prints the retrieval test's medians;
- `sav51_startup_delay` starts children late;
- `sav51_mutants` breaks one clean-up guarantee in the pytest process.

None of them edits a file.

**Round 0 differed:** it ran the same commands by hand, with an untracked environment file holding the same kind of dummy values, Postgres password `sav51-local`, and the median probe loaded from outside the repository. The recipe keeps that password, because Postgres keeps the one a volume was created with. Round 1's first full run used a different dummy password against the existing volume and errored (below).

The SAV-50 comparison in round 0 ran in a detached worktree, `SavedAgents-worktrees/sav-51-compare-ee469d9`, with its own venv and the same Compose services; it was removed afterwards. To repeat it, check out `ee469d9` in a detached worktree and run the `media`, `deadline` and `speed` steps there with this script copied in.

## Test-slot record (round 2)

- Jarvis granted the bounded recipe check after SAV-49 released its rerun.
- At 17:33:01 UTC no host or container pytest/mutmut runner was active.
- The check ran 17:33:11–17:33:22 in a fresh scratch worktree with its own Compose project (see `outputs/README.md`, round 2). Both were removed by 17:33:34, and SAV-51 released the slot then.

## Test-slot record (round 1)

- **16:40:15 UTC:** checking the recipe's guard, I ran `reproduce.sh media 1` by mistake, before the explicit SAV-51 reservation. The guard found no runner, and one single-test pytest ran (4 s, passed): `outputs/round-1/media-1-guard-check-before-reservation.log`.
- **16:40:47:** the guard refused to start while SAV-53's containerized full run was active. The batch started at 16:44:01, once nothing was running.
- **16:46:38 and 16:50:34:** the guard refused again; SAV-53 started containerized runs at 16:50:37 and 16:56:33. The round-1 full suite started in the gap at 16:55:24 and errored (recipe password). The retry at 17:06:14 found no other runner at its start or end; that does not prove exclusive use throughout the run. SAV-51 released the slot after it.
- **16:40:47** above: SAV-53's run was active at that moment; its exact start time was not recorded.
