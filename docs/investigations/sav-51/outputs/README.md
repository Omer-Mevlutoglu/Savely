# SAV-51 captured pytest outputs

Every file is the complete output of one pytest run as captured (`pytest … > file 2>&1`), with one exception noted below. Only local path prefixes were replaced:

| Original prefix | Replaced with |
|---|---|
| the worktrees folder | `<worktrees>/` |
| the uv Python install | `<uv-python>/` |
| the macOS temporary folder | `<tmp>/` |
| the local user name | `<user>` |

Times are UTC on 29 Nov 2026. "Start" is when the run started. A run's SHA is the code it tested.

## Round 0 (first report, `866ee04`)

| Files | SHA | Start | Result |
|---|---|---|---|
| `round-0/base-full.log` | base `2b3e84c` | 15:41:50 | 1 failed (`tests/db/test_db_schema.py::test_items_are_ranked_by_embedding_similarity`), 1898 passed, 48 skipped. SAV-53's containerized pytest started 7 s later and overlapped. |
| `round-0/base-deadline-{1,2,3}.log` | base | 15:46:08, 15:46:22, 15:46:35 | 4 passed each |
| `round-0/base-speed-{1,2,3}.log` | base | 15:46:49, 15:46:52, 15:46:54 | 2 passed each (no median probe in this batch) |
| `round-0/compare-media-{1..10}.log` | `ee469d9` | 15:55:24 to 15:55:55 | **runs 1, 5 and 8 failed**, each `MediaToolError: slow_tool took longer than 0.3 s` at `app/pipeline/media/tools.py:289`; 7 passed |
| `round-0/compare-deadline-{1,2,3}.log` | `ee469d9` | 15:56:00 to 15:56:28 | 4 passed each |
| `round-0/compare-speed-{1,2,3}.log` | `ee469d9` | 15:56:41 to 15:56:46 | 2 passed each, with `SAV51-MEDIAN` lines |
| `round-0/base2-media-{1..10}.log` | base | 15:56:49 to 15:57:31 | 10 passed |
| `round-0/base2-deadline-{1,2,3}.log` | base | 15:57:36 to 15:58:04 | 4 passed each |
| `round-0/base2-speed-{1,2,3}.log` | base | 15:58:17 to 15:58:22 | 2 passed each, with `SAV51-MEDIAN` lines |

### Round 0 outputs not retained

For these, only each run's last line was kept; the complete output was never written:

- **Base media batch, 15:45:25 to 15:46:04, 10 runs of the media test at `2b3e84c`.** Run 1 **failed** (`1 failed in 0.36s`); its exception was not captured. Runs 2 to 10 passed.
- **First `ee469d9` media batch, 15:46:56 to 15:47:28, 8 runs.** Run 4 **failed** (`1 failed in 0.39s`); its exception was not captured. The batch stopped before run 9 because another test run started.
- **The patched-test runs of the first proposal, 15:49:34 to 15:51:33, 10 runs.** Each ended `5 passed, 7 deselected`. That proposal is superseded.
- **The 15:29 harness batch.** Its JSONL was overwritten, as the report says. The other harness batches are in `../evidence/`.

### Historical outputs from other tickets, not copied here

They are referenced, not reconstructed:

- **SAV-50 Reviewer, full suite at `074870f6ab42717cede16602f7a4f93ab3007d20`** (1 failed, the media test): complete output in SAV-50 comment `01a22142-ff67-7858-9032-fe29455e4719`.
- **SAV-50 Developer, "Run A" at `a82f92dbfb7ff9b893a64ee50c2c0809f780887d`** (ranking and media failures): failure output in SAV-50 comment `01a22140-060b-70ca-9a56-8145e4ae44a4`.
- **SAV-50 worker-deadline failures and the 223 ms retrieval-speed failure:** summaries and excerpts in SAV-50 comments `01a220fd-16dd-7dc6-a0b5-ce99f4c34d61`, `01a2211f-68a0-7b2a-b344-f93194f05648`, `01a22128-e221-7044-9037-9bf60c4b82bc` and `01a2213b-2ec2-7635-8949-625905481a30`. Whether complete outputs exist there was not checked for SAV-51.
- **SAV-41 retrieval-speed (1.263 s) and worker-deadline failures:** summaries in SAV-41 comments `01a223d8-ef20-784b-b69c-2b91c9568f18`, `01a22746-c352-7047-bded-93ff385fa704` and `01a2276b-0125-7bd1-ad3d-bd34a46ba0f2`. No complete output is retained in SAV-51.

## Round 1 (correction round, new evidence)

All round-1 runs tested worktree head `866ee04` with the round-1 files present. Every test and app file there is identical to base `2b3e84c`.

| Files | Start | What ran | Result |
|---|---|---|---|
| `round-1/media-1-guard-check-before-reservation.log` | 16:40:15 | media test alone, run by mistake before the slot reservation (see the report's test-slot record) | 1 passed |
| `round-1/unpatched-delay-0.45.log` | 16:44:01 | five slow-tool tests, unchanged file, children started 0.45 s late | `[terminates]` and `…cancellation_during_timeout_cleanup…` failed; 3 passed |
| `round-1/unpatched-delay-1.5.log` | 16:44:11 | same, 1.5 s late | 4 failed (`[terminates]`, `[needs-kill]`, `…past_the_tool_timeout…`, `…cancellation_during_timeout_cleanup…`); `…cancelled_task…` passed |
| `round-1/patched-delay-0-{1,2,3}.log` | 16:44:24 to 16:44:51 | revised patch on `.sav51-scratch/`, delay 0 | 5 passed each |
| `round-1/patched-delay-0.45-{1,2,3}.log` | 16:45:04 to 16:45:31 | revised patch, 0.45 s late | 5 passed each |
| `round-1/patched-delay-1.5-{1,2,3}.log` | 16:45:45 to 16:46:14 | revised patch, 1.5 s late | 5 passed each |
| `round-1/patched-mutant-no-shield.log` | 16:46:28 | revised patch against the `no-shield` mutant | `…cancellation_during_timeout_cleanup…` failed (`assert None == -SIGKILL`); 4 passed |
| `round-1/patched-mutant-no-kill.log` | 16:50:27 | revised patch against the `no-kill` mutant | 3 failed; 2 passed |
| `round-1/full-attempt-1-invalid-password-mismatch.log` | 16:55:24 | full suite | **Invalid run:** 1 failed, 1456 passed, 48 skipped, **442 errors**, all `password authentication failed`. The recipe's dummy password differed from the one this Compose volume was created with. **Excerpt only:** the complete output was 6.9 MB of the same error; the first 60 and last 25 lines are kept. |
| `round-1/full-attempt-2.log` | 17:06:14 | full suite, recipe password fixed, no other runner at start or end | **2 failed**, 1897 passed, 48 skipped (100.8 s): `tests/db/test_db_schema.py::test_items_are_ranked_by_embedding_similarity` (HNSW, SAV-52), and `tests/pipeline/media/test_media.py::test_a_run_cancelled_by_its_deadline_leaves_no_live_tool[terminates]` with `TimeoutError: the tool never recorded its pid`. That is a natural, undelayed occurrence of the start-up dependence the revised proposal removes. |

## Round 2 (recipe output-folder check, new evidence)

This is a bounded check that `reproduce.sh` creates its output folder before the harness collects anything. It is harness only: no pytest ran.

| | |
|---|---|
| Tested SHA | `c4bed7ce289e163942664789b58f0ca070cbde79` |
| Where | A fresh detached worktree, `SavedAgents-worktrees/sav-51-recipe-check`, with no `.venv` and no `outputs/latest`, removed afterwards |
| Compose | Its own project, `savedagent-sav-51-recipe-check`, on 45511/46511, removed with its volume afterwards |
| When | 29 Nov, 17:33:11–17:33:22 UTC |
| Occupancy | No host or container pytest/mutmut runner at 17:33:01 |

The exact commands, outputs and exit statuses are in `round-2/transcript.txt` (`<worktrees>` replaces the local path):

| Command | Exit | Saved |
|---|---|---|
| `reproduce.sh setup` | 0 | — |
| `reproduce.sh harness paused 0.45 1` (default folder `outputs/latest/`, absent before) | 0 | `round-2/default-latest/harness-paused-0.45-x1.{jsonl,json}` |
| `SAV51_OUT=docs/investigations/sav-51/outputs/override-check reproduce.sh harness paused 0.45 1` (absent before) | 0 | `round-2/override-check/harness-paused-0.45-x1.{jsonl,json}` |

Both one-run experiments recorded `MediaToolError: slow_tool took longer than 0.3 s`, return code −15, no SIGKILL, and the child reaped and gone. That is the same outcome as round 0's `paused` mode.
