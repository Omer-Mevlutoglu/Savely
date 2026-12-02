# Savely: codebase and repository context

A briefing on `muhammederbay10/Savely`, written 2 Dec 2026 from `main` at `1bcf115` (the merge of muhammederbay10/Savely#40). The design source of truth is `docs/ARCHITECTURE.md`. This file summarizes it and the code. It does not replace it.

---

## 1. What it is, in one minute

**Savely is an Instagram DM chat agent for the posts you save.** Instagram collections can't be searched or filtered. Savely fixes that:

1. **Capture.** You save a reel into a *collaborative collection* that includes the bot (`@savedagent`), or share a post to it by DM. Meta sends a `messages` webhook.
2. **Index once.** A background pipeline works out what the post is (place, movie, study tip, anything). It transcribes speech when there is a video file, extracts details with a text model, normalizes open values against a shared vocabulary, embeds the result and DMs a confirmation ("Saved as café · in Food").
3. **Ask anytime.** You ask in plain language, in any language: "restaurants in Beşiktaş I saved", "horror movies on Netflix". A response agent calls search tools (SQL/PostGIS filters + pgvector similarity) and replies. Each result is a DM that *replies to the original share*, so Instagram shows the saved reel again.

Hard product rules:
- Official APIs only. No scraping, no logging in as users.
- No closed lists of categories, cities or languages.
- "Analyze once, search many."
- "Delete my data" always works.

**Owner:** Muhammed Erbay, the sole committer (190 commits from 16 Nov to 2 Dec 2026). **License:** AGPL-3.0-only (relicensed from MIT on 1 Dec), with a commercial license available. **Status:** Phase 1 (Instagram DM MVP), running in Meta development mode for test accounts only.

---

## 2. How work happens here (read before changing anything)

Rules are in `AGENTS.md` (which `CLAUDE.md` imports). The key ones:

- **Approval gates.** You need the owner's explicit approval to: push, open/merge/close a PR, deploy, add a dependency or paid service, change the architecture, delete data, or touch secrets/CI. Never force-push, commit to `main` or commit secrets.
- **Tickets.** Tickets are `SAV-N` in the Multica workspace "SavedAgent". **SAV-22** is the shared contract and may hold decisions newer than the repo docs. Branches are named `sav-<n>-<topic>`, one ticket per branch per PR. Commits use Conventional Commits.
- **Multi-agent loop.** Jarvis orchestrates, the Developer builds and the Reviewer reviews by SHA in a detached worktree. Then the owner approves the push. Worktrees live in `../SavedAgents-worktrees/`.
- **Done means all of these pass:** `ruff format --check . && ruff check . && mypy app && pytest` (equivalently `make check`). Tests come with every change. Model or prompt changes are scored on evals.
- **Code rules.** Strict typing (mypy strict, ruff `ANN`), Google docstrings everywhere, async I/O only, structured logging that never logs content, IDs or secrets, and no magic values (everything is in `app/config/`).
- **Architectural boundaries, enforced by tests** (`tests/models/test_model_boundary.py`, `tests/agent/test_agent_boundary.py`):
  - Model SDK calls happen only in `app/models/`.
  - Platform code stays in `app/adapters/`. After the adapter, everything uses `CaptureEvent`.
  - Type-specific logic lives in `app/types/`. There is no `if type == "movie"` elsewhere.
  - The response agent reaches the DB only through `app/agent/tools.py`.
- **Docs move with code.** Update `ARCHITECTURE.md` for design changes, add a decision record in `docs/decisions/` for significant choices, and update `docs/development.md` + `.env.example` for new settings.
- **Writing style.** Docs, comments and even log events use plain, precise English. Expect long, exact prose about edge cases (locks, retries, ordering). That precision is intentional.

---

## 3. Runtime architecture

Three processes, plus Postgres and Redis (see `docker-compose.yml`):

| Process | Entry point | Role |
|---|---|---|
| **API** | `uvicorn app.main:create_app --factory` | `GET /health`; `GET/POST /webhooks/instagram`. Verifies `X-Hub-Signature-256`, dedupes, stores a `pending` item or a text receipt, queues an arq job and returns 200. **It never calls a model.** |
| **Indexing worker** | `python -m app.pipeline.worker` | Runs `index_saved_item` on the `arq:queue:indexing` queue, plus a cron "stuck-item sweeper". Needs ffmpeg/ffprobe. |
| **Chat worker** | `python -m app.agent.worker` | Runs `answer_chat_message` on the `arq:queue:chat` queue. It routes the text (collection name or chat), then runs the response agent, sends the reply and stores memory. |

| Store | What's in it |
|---|---|
| **Postgres 16 + PostGIS + pgvector** (`docker/postgres/`) | Users, items, entities, enrichment runs, vocabulary, conversation |
| **Redis** | arq queues, per-user ingestion state (payloads, receipts, recent shares; TTL 36 h), short-term memory (TTL 24 h), pending deletion requests |
| **Media** (`MEDIA_STORAGE_DIR`, a local folder behind the `MediaStore` interface) | 360p MP4 + still per item, per user |

Jobs carry only IDs. Content lives in Redis ingestion state so "delete my data" can erase it.

### Flow A: a save
```
Meta webhook → adapters/instagram.py (parse → CaptureEvent)
  → ingestion/service.py (upsert SAVED_ITEM pending, dedupe, queue job)
  → pipeline/worker.py → pipeline/indexer.py runs resumable steps, each recorded in ENRICHMENT_RUN:
     fetch → classify → transcribe → extract (→ escalate to video model) → normalize → embed → confirm
```
- **fetch:** download the media now, because signed links expire.
- **classify:** Gemini Decision 1 picks the built-in type and decides whether the post is a list.
- **transcribe:** runs only if the file has an audio track. MAI Transcribe 2 is the default and GPT Transcribe the fallback. A near-empty transcript counts as no speech.
- **extract:** DeepSeek V4.1 Flash with the type's schema. It returns an open category, tags, entities and a summary.
- **escalate:** Gemini 2.5 Flash watches the video when no entity was found.
- **normalize:** matches values against the vocabulary, behind a privacy gate.
- **embed:** OpenAI `text-embedding-3-large` at 1024 dimensions.
- **confirm:** the DM, quoting the reel.

Items move through `pending → enriching → needs_user → done | failed`. Each run has a deadline (`INDEXING_RUN_DEADLINE_SECONDS`) and each item has a hard try cap (`INDEXING_MAX_TRIES`). An HTTP 402 out-of-credits response fails the item immediately, with no retry. The sweeper requeues or fails stuck items, using Postgres as the source of truth.

Reels shared **by DM** arrive without the video (decision records 0002/0013), so they are indexed from the caption only. Reels saved into the **collaborative collection** come with a signed video link and go through every step (decision record 0003). This is why the README pushes the collaborative-collection flow.

### Flow B: a question
```
text webhook → receipt + chat job
  → agent/worker.py → agent/chat.py:
     1. settle route (ingestion/text_routing.py: "Food" right after a share = collection hint, decided by the decision model, ≥ 0.8)
     2. load profile + short-term memory (memory/session.py, memory/conversation.py)
     3. agent/agent.py loop (≤ AGENT_MAX_STEPS) → tools in agent/tools.py
          search_items · near · get_item · update_item · set_status · set_profile
          request_data_deletion · confirm_data_deletion
        search → agent/search/{query,normalization,conditions,retrieval,fallback}.py
     4. JSON answer validated (only returned items, notices, fits one DM) → agent/send.py / replies/
     5. store exchange (advisory lock per sender; FOR KEY SHARE on the user row vs. deletion)
```
- **Search ladder:**
  - L0: hybrid search (filters + vector ranking).
  - L1: keyword search, used when embeddings or vector search fail.
  - L2: relaxed filters, which also include items that aren't fully indexed.
  - L3 and L4 (decision-model scans) are planned.
- **Filter normalization.** "netflx" becomes Netflix by matching the wording against *this user's own* saved values. An exact hit needs no model call. Otherwise Gemini Decision 1 picks one value or none.
- **Chat wording.** Every word of a chat answer is written by the model in the user's language (decision record 0020). The only fixed text is the English emergency error. Save-flow confirmations use fixed templates (`agent/replies/templates.py`).
- **"Delete my data" safety:**
  - The model writes the question as structured parts, and code checks them.
  - The decision model verifies that the question says the deletion can't be undone and how many minutes are left.
  - Only a tap on the "Yes, delete" button confirms, and only as the user's *very next* message, within `DATA_DELETION_CONFIRM_SECONDS`.
  - `db/deletion.UserDataEraser` erases Redis, memory and media first, then the Postgres rows.

---

## 4. Models (all through OpenRouter, one key)

| Role | Model | Client |
|---|---|---|
| Typed decisions: type, is-list, vocabulary privacy/match, filter normalization, routing, deletion wording check | `google/gemini-decision-1` via `/api/alpha/decisions` | `models/clients/decision.py` |
| Extraction + response agent | `deepseek/deepseek-v4.1-flash`, **pinned to one non-China provider** (`TEXT_MODEL_PROVIDER=coreweave/fp8`); replies not provably from it are discarded | `chat_completions.py`, `deepseek.py` |
| Speech-to-text | `microsoft/mai-transcribe-2` → fallback `openai/gpt-transcribe` | `transcriber.py` |
| Video escalation | `google/gemini-2.5-flash` | `multimodal.py` |
| Embeddings | `openai/text-embedding-3-large` @ 1024 | `embeddings.py` |

Interfaces (`Generator`, `Classifier`, `Transcriber`, `Embedder`) are in `models/base.py`, built by `models/factory.py`, and faked in `models/fakes.py` for tests. The shared HTTP transport (retries, error mapping, provider-routing checks, dated model IDs) is in `models/openrouter/`. Prompts are versioned objects (`pipeline/prompts.py`, `agent/prompts.py`, `agent/search/prompts.py`, `ingestion/prompts.py`), and the version is stored with each step's result.

---

## 5. Data model (`app/db/models.py`, migrations in `app/db/migrations/versions/`)

- **`user`** holds the profile (`home_area`, `country`, `language`). **`platform_account`** maps an IG user to a user.
- **`saved_item`** is the core row:
  - Content: `caption`, `transcript`, `summary`.
  - Classification: `type` (built-in or empty), open `category`, `subtype`, `tags`, `collection`.
  - Extracted data: `fields` (jsonb), `raw_values` (pre-normalization wording), `attributes`.
  - State: `status` and `user_status`. Search: `embedding`.
  - Bookkeeping: `source_message_id` (for quoting the reel), `indexing_attempts`, `indexing_updated_at`.
  - Dedupe keys: `(user, platform, platform_post_id)` and `(user, source_message_id)`.
- **`entity`, `item_entity`, `user_entity`, `entity_availability`** hold resolved real-world things, shared across users. These tables exist, but nothing fills them yet (resolvers are Phase 2).
- **`enrichment_run`** has one row per pipeline step. It makes runs resumable and records provenance.
- **`vocabulary` / `vocabulary_alias`** form the shared canonical values (English, lower case) and aliases with status `candidate`/`verified`/`rejected`. Only generic, privacy-gated wording can enter them.
- **`conversation_msg`** holds the chat history.

Migrations: `rev_0001_initial_schema`, `rev_0002_indexing_recovery`, `rev_0003_item_user_status`. Apply them with `make migrate`.

---

## 6. Content types (`app/types/`)

Types are declared, not coded into the pipeline (decision record 0006). Each type gives a schema, filters with a `FilterSource` and vocabulary marks. They're registered in `registry.py`. Phase 1 has three:

| Type | Filters |
|---|---|
| `place` | `area`, `near`, `open_now`, `cuisine`, `price` |
| `movie` | `genre`, `year`, `streaming`, `watched` |
| `study` | `subject`, `topic`, `format`, `exam` |

Anything else gets an open category and tags only. Until resolvers exist, filters read what the post said, such as a place's `area_hint` (decision record 0017). `docs/development.md` has a "How to add a new type" section.

---

## 7. Built vs. planned

**Built (on `main`):**
- Instagram webhook ingestion (reel/post/collection-save/text).
- The full indexing pipeline with recovery and the sweeper.
- Media storage.
- The vocabulary with privacy gate, corrections and renormalization.
- Hybrid retrieval L0–L2 with filter normalization.
- The response agent with 8 tools.
- Short-term memory and profile.
- Collection-hint routing.
- Quoted replies.
- Model-authored chat wording with a reasoning budget.
- "Delete my data".
- CI with coverage and mutation testing.

**Described in ARCHITECTURE.md but not in the code yet** (don't assume they exist):

| Planned | Missing code |
|---|---|
| Resolvers: Google Places / TMDB / Open Library (SAV-15) | `app/resolvers/` and `pipeline/steps/resolve.py`; no Maps links, `near`, `open_now`, streaming or "which one?" |
| Bulk import endpoint | `app/api/imports.py` |
| Browser extension | `extension/` |
| Deep look | `agent/deep_look.py` |
| Long-term memory | `memory/longterm.py`; the `MEMORY` table is Phase 2 |
| `list_memories` / `forget_memory` and `resolve_choice` tools | not registered |
| Search fallback L3–L4 and the per-user snapshot | not built |
| Labeled eval set | `evals/labeled_saves.jsonl`; only `evals/normalization_cases.jsonl` exists |

The README's own status says the same thing: the next steps are resolvers and further work on the chat agent.

---

## 8. Repository map

```
app/            ~22k lines of Python
  main.py         API factory
  config/         pydantic-settings, one module per group (base, models, messenger, pipeline, retrieval, agent, chat)
  adapters/       CaptureEvent/ChatMessage + Instagram parsing & signature check
  api/            webhooks router
  ingestion/      store captures, text receipts, routing, Redis state, job queue, erasure
  models/         model interfaces, OpenRouter transport, clients, fakes
  pipeline/       indexer, worker, steps/, media/, vocabulary/, recovery/, prompts, costs
  types/          content-type registry: place, movie, study
  agent/          response agent loop, tools, chat orchestration, worker, search/, replies/
  memory/         short-term session (Redis), conversation + profile (Postgres)
  db/             SQLAlchemy models, session, pgvector/PostGIS types, deletion, Alembic
tests/          ~31k lines across 108 test files, mirroring app/
  fixtures/       anonymized real webhooks, OpenRouter + Send API responses
  live/           opt-in tests that call real models (marker `live`; they cost money)
docs/
  ARCHITECTURE.md       design source of truth (~600 lines)
  development.md        setup, run, test, every subsystem and setting in detail
  decisions/0001–0020   decision records (why things are as they are)
  investigations/       evidence for SAV-51 (media timeout tests) and SAV-52 (vector ranking)
scripts/
  ci/                   mutation-testing and PR-head helpers for GitHub Actions
  spikes/model_choices/ reproducible model benchmark behind decision record 0008
  run_normalization_evals.py
evals/normalization_cases.jsonl
.github/workflows/      ci.yml (format, lint, mypy, pytest + coverage ≥ 93.8%), mutation.yml, pr-title.yml
docker/postgres/  Dockerfile  docker-compose.yml  Makefile  alembic.ini  .env.example
```

### Decision records at a glance
| # | Topic |
|---|---|
| 0001 | Project scaffold |
| 0002 | What IG webhooks really contain |
| 0003 | Collaborative collections do reach the bot |
| 0004 | Answers reply to the saved reels |
| 0005 | Open categories, global locations, any language |
| 0006 | Content-type registry |
| 0007 | DB schema |
| 0008 | Model choices |
| 0009 | Webhook ingestion |
| 0010 | Model clients + DeepSeek provider pin |
| 0011 | DM replies |
| 0012 | Indexing pipeline |
| 0013 | No video for DM-shared reels |
| 0014 | Hybrid retrieval + L1–L2 |
| 0015 | Response agent + tools |
| 0016 | Short-term memory + chat worker |
| 0017 | Filters from extracted values |
| 0018 | Decision model decides collection hints |
| 0019 | CI checks |
| 0020 | Model-authored chat wording + reasoning budget |

---

## 9. Local development quick reference

Requirements: Python 3.12 (exactly; `<3.13`), Docker, and ffmpeg for the indexing worker.

```bash
cp .env.example .env              # dummy values; real keys never committed
python -m venv .venv && . .venv/bin/activate
make install                      # pip install -e ".[dev]"
make up                           # Postgres (PostGIS+pgvector), Redis, API in Docker
make migrate                      # alembic upgrade head
make run                          # API with reload, outside Docker
python -m app.pipeline.worker     # indexing worker
python -m app.agent.worker        # chat worker
make check                        # format check, lint, mypy, pytest
make coverage                     # as CI does (fails under 93.8%)
```

Database and Redis tests need those services running. Without them they are skipped and listed (`-ra`); see `tests/skip_guard.py`. Live tests need `OPENROUTER_API_KEY` and an explicit opt-in (see `docs/development.md`, "Live smoke tests"). Meta needs a public HTTPS webhook URL, so local testing uses an ngrok or cloudflared tunnel.

---

## 10. Recent history (last ~2 weeks)

- **16 Nov:** scaffold, architecture and agent rules (SAV-3/4/22).
- **~17–26 Nov:**
  - Schema, model clients, webhook ingestion, pipeline, vocabulary, retrieval.
  - Response agent on the real model (SAV-38).
  - Collection-hint routing by the decision model (SAV-39).
- **28 Nov–2 Dec:**
  - Save notes quote their reel (SAV-41).
  - Area spelling groups and unnamed venues (SAV-49).
  - Out-of-credits hard stop; failed speech-to-text no longer fails the save (SAV-47).
  - Dated model-ID pin (SAV-50).
  - CI + mutation testing (SAV-53/54).
  - Investigations into media timeouts (SAV-51) and vector ranking (SAV-52).
  - AGPL relicense, README showcase, SECURITY.md (SAV-56/57/58).
  - Model-authored chat wording + reasoning budget (SAV-55, the latest merge, muhammederbay10/Savely#40).

---

## 11. Things that trip people up

- **DM-shared reels have no video.** Only collaborative-collection saves get transcription and escalation.
- **Gemini Decision 1 only answers typed questions** (yes/no, choice, score). It can't write names or text. It also isn't trusted on "has speech": audio-track presence plus the transcript decide that.
- **The vocabulary is shared across users,** so anything entering it must pass the privacy gate. Rejected wording stays only on that user's item.
- **A user correction changes one item only.** It never creates a synonym.
- **Every new store of user data must join `UserDataEraser`** (built in `app.agent.worker.build_toolbox`).
- **Concurrency is subtle on purpose:** per-sender advisory locks, `FOR KEY SHARE` vs. `FOR UPDATE` on the user row, idempotent job IDs, and receipts by message ID. Read decision records 0009, 0012 and 0016 before touching ingestion, the indexer or the chat worker.
- **Instagram limits:** replies only within 24 h of the user's last message, so there are no proactive alerts.
- **New settings** need `app/config/*`, `.env.example` and `docs/development.md`. Some are required at startup (e.g. the chat worker fails without `COLLECTION_HINT_MIN_PROBABILITY`).
