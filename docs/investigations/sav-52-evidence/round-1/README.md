# SAV-52 round 1: regenerated evidence (29 Nov 2026, 17:36–17:52 UTC)

Produced in the single test slot Jarvis granted, with the scripts as committed in **`582d0ebbc4aeb97749891d00369eb566edc25835`** (base `2b3e84c7575072b6c0f1d573167d231b85d40efd`). The worktree's only change during the runs was this directory being written. Every command, with its start and end time, exit code and SHA, is in `commands.log`. The host and container runner checks before each step, with load, swap and memory, are in `occupancy.log`. Each step ran once at the granted count, with no retries and nothing skipped. All data is synthetic.

## Files

| File | Step | What it is |
|---|---|---|
| `environment.txt` | setup | OS, CPU, Docker, Python and library versions, Postgres/pgvector/PostGIS, Compose project and ports, other containers |
| `occupancy.log` | every step | host (`pgrep`) and container (`docker ps`) runner checks, load, swap, memory. The 17:36:26 host entry was a false positive: another agent's `grep` over a file named `pr32-pytest.log`. Its command line is redacted in the file, and the pattern was tightened before step 1 |
| `commands.log` | every step | exact commands, SHAs, timestamps, exit codes |
| `experiment-2000-neighbours-100-later.{md,json}` (+ empty `.stderr.txt`) | 1a | every scenario of `sav52_vector_recall.py`, including `scale-live-many-users`. The `.json` lists every expected, returned, missing and unexpected id |
| `experiment-2000-neighbours-40-later.{md,json}` (+ empty `.stderr.txt`) | 1b | `vacuumed-in-use-then-more-dead` with 40 later neighbours |
| `alone-run-{1,2,3}.log`, `alone-probe.jsonl` | 2 | the ranking test alone: complete console output and one probe record per run |
| `suite-run-none-{01..10}.log`, `suite-run-{vacuum-1,vacuum-2,analyze-1,vacuum-in-use-1}.log`, `suite-probe.jsonl` | 3 | the sequence `tests/adapters tests/agent tests/api tests/config tests/db`: complete console output, and one probe record per run in run order (lines 1–10 `none`, 11–12 `vacuum`, 13 `analyze`, 14 `vacuum-in-use`) |
| `log-since.txt`, `postgres-log.txt` | 3 | the time autovacuum logging was switched on, and `docker logs --since` that time for this ticket's Postgres. It holds 14 automatic vacuums of `saved_item`, one per step-3 run, in run order |
| `suite-run-sav50-head-{1..4}.log`, `suite-probe-sav50-head.jsonl` | 4 | the same sequence at SAV-50 head `ee469d92cbafeb50626056b2bb1d1594cd2a05d7`, in a temporary detached worktree removed afterwards |
| `sav50-rootdir-check.txt` | after 4 | the static check of the identity problem below |
| `full-suite.log` | 5 | the complete output of the full suite, run once without the probe |
| `.gitattributes` | — | turns off git's whitespace checks here, so raw outputs stay byte for byte as written |

## How to read the probe records

- **`actual` is instrumented.** When the ranking test sends its own statement, the plugin first runs `EXPLAIN (ANALYZE, BUFFERS)` of that exact statement and parameters, on the test's connection and in its transaction. So the statement runs once more, read-only, right before the test runs it. The plan is the one Postgres chose at that moment for that statement. Its timings describe an instrumented two-row query and say nothing about the retrieval-speed test, which runs earlier in the sequence while the plugin's listener is not registered.
- **`surrogate`** is the round-0 view, kept for comparison: statistics and the plan of a stand-in `SELECT id` for a random user, read on a separate connection before the test's transaction.

## Disclosures

- **SAV-50 runs 2–4 recorded the wrong tree identity.** Their probe records show `rootpath` = this worktree and `git_head` = `582d0eb`, although every command ran with the working directory set to the SAV-50 worktree (see `commands.log`).
  - Cause, checked statically in `sav50-rootdir-check.txt` with pytest's own `determine_setup`: pytest treats an option's separate value as a path when the file exists. Once run 1 had created the probe log under this worktree, pytest picked this worktree's `pyproject.toml` as rootdir and inifile.
  - In the same check, `app` imports from the SAV-50 tree. Test paths were relative to the SAV-50 working directory, the two `pyproject.toml` files are identical between base and SAV-50, and all 830 tests, including the database tests that need `tests/conftest.py`, passed. So these runs exercised SAV-50 code; only the recorded identity is wrong.
  - Run 1's record is correct (`ee469d9`, the SAV-50 worktree).
- The full suite ran without the probe, as planned, so its ranking failure has no plan record.
- Round 0's lost outputs stay lost; see `../round-0-historical/README.md`.
