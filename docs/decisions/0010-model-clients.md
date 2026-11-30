# 0010: Model clients, and the provider that serves DeepSeek

- Status: proposed. Three points need Muhammed's answer before the pull request: see [Needs the owner's decision](#needs-the-owners-decision). The model choices themselves were approved in SAV-7 (decision record 0008).
- Date: 2026-11-17. Updated 2026-11-28 for dated model ids (SAV-50): see [Dated model ids](#dated-model-ids-sav-50). Updated 2026-11-30 for out-of-credits errors in speech-to-text and the pipeline (SAV-47).
- Ticket: SAV-10 (0008 is SAV-7's record on the model choices; 0009 is SAV-11's on webhook ingestion, which arrives with its own pull request)

## Context

Every model call goes through OpenRouter with one key, and every model sits behind a small interface so it can be swapped in config (`docs/ARCHITECTURE.md` §3.9, record 0008). SAV-10 builds those interfaces and their clients. Record 0008 left three things to this ticket:

1. **Which provider serves `deepseek/deepseek-v4.1-flash`.** Muhammed approved pinning it to a provider hosted outside China, as a setting, with no fallback to an unapproved host and a clear error when no route is available. The serving region must be backed by evidence; where a company is registered is not enough.
2. **How the speech-to-text result tells an empty transcript from a failure**, so SAV-14 can route on the transcript.
3. **The exact endpoint contracts.** SAV-7's live checks did not keep their scripts or raw responses.

## Decision

### The clients

1. **Four interfaces in `app/models/base.py`:** `Classifier.decide`, `Transcriber.transcribe`, `Generator.generate` and `Embedder.embed`, with plain value types. The rest of the code imports only `base`, `errors` and `factory` from `app/models/`; a test (`tests/models/test_model_boundary.py`) fails on any other import from the package, and on any model SDK import outside it.
2. **One HTTP transport, no model SDK.** `app/models/openrouter/transport.py` adds the key, applies each call's timeout, retries, and maps failures to error types. The clients build and read JSON themselves. An SDK would not cover the decisions endpoint or OpenRouter's JSON transcription format, and would be a second new dependency.
3. **Retries:** timeouts, connection failures and HTTP 408, 429, 500, 502, 503, 504, 524 and 529 are tried again, up to `OPENROUTER_MAX_ATTEMPTS` in total. The wait starts at `OPENROUTER_RETRY_BASE_DELAY_SECONDS`, doubles each time, follows a longer `Retry-After` header, and never passes `OPENROUTER_RETRY_MAX_DELAY_SECONDS`. Every other failure is raised at once. An `error` object inside an HTTP 200 is treated as the error it describes. That includes HTTP 402, out of credits (`ModelCreditsError`): one attempt, and since SAV-47 nothing above the transport retries it either (see the speech-to-text table and record 0012).
4. **Errors and logs carry no content.** An error names the operation, the model, the HTTP status and the provider's short error label (for example `rate_limit_exceeded`). It never quotes a request, a response or the provider's own message, because a provider can quote its input back. Logs hold the same fields plus the attempt number and the elapsed time. Captions, transcripts, messages and media are also left out of the `repr` of every value type.
5. **Model settings are their own class, `ModelSettings`,** read with `get_model_settings()`. The health endpoint and the migrations call no model, so they don't need an API key to start. Like `Settings`, no field has a default. Both endpoint URLs must be `https`, because the key travels in a header.
6. **Decisions use their own endpoint and contract** (`OPENROUTER_DECISIONS_URL`, not chat completions). A question the model refused, left out or answered unusably comes back as `Unanswered` for that question only; the other answers of the call stay valid.
7. **Embeddings:** the client sends `dimensions=EMBEDDING_DIMENSION` and raises `EmbeddingDimensionError` if any returned vector has another size.

### Speech-to-text: an empty transcript is a result, a failure is an error

`FallbackTranscriber` asks the default model, then the fallback model when the default fails or returns no words. The transcript's `attempts` lists every model that was asked, with `text`, `empty` or `error`.

**Out of credits comes first** (SAV-47). An HTTP 402 from either model is raised as **`ModelCreditsError`** itself, before any row below applies: the account is empty for every model, so asking another one can't help.

| Default model | Fallback model | What `transcribe` does |
|---|---|---|
| 402 | not asked | raises **`ModelCreditsError`** (one call in all) |
| error or no words | 402 | raises **`ModelCreditsError`**; it is never wrapped in `TranscriptionFailedError` and never turned into the default's empty transcript |
| words | not asked | returns the default's transcript, with its language and timestamps |
| other error or no words | words | returns the fallback's transcript |
| no words | no words | returns an **empty transcript** (both attempts `empty`) |
| no words | other error | returns the default's **empty transcript**; the second attempt is `error` |
| other error | other error | raises **`TranscriptionFailedError`** with both attempts |

"Other error" is any `ModelError` except `ModelCreditsError`.

- Language, duration, word timestamps and segment timestamps are `None` when the answering model did not return them. That is the case for the fallback model. `None` means "not available"; nothing is filled in.
- "No words, then an error" returns the empty transcript instead of failing. Reels with only music are common, and a fallback outage should not fail every one of them. The failed second attempt is visible in `attempts`, so the pipeline can tell it from silence. The pipeline (record 0012, as changed by SAV-47) treats it, like `TranscriptionFailedError`, as a **failed transcription**: the `transcribe` step is recorded as `failed` and the item is saved without a transcript. Only a successful empty or near-empty answer counts as no speech.
- What counts as "nearly empty" stays SAV-14's setting. The client only knows "no words at all".

### The provider that serves DeepSeek

**Chosen: `coreweave/fp8`** (`TEXT_MODEL_PROVIDER=coreweave/fp8`, `TEXT_MODEL_PROVIDER_NAME=CoreWeave`). It is a setting; no provider is named in code.

**Evidence, read on 17 Nov 2026:**

1. OpenRouter's provider list (`GET https://openrouter.ai/api/v1/providers`) gives CoreWeave `headquarters: "US"` and `datacenters: ["US"]`.
2. CoreWeave's own page "All Availability Zones" (`docs.coreweave.com/platform/regions/all-availability-zones`) lists 60 zones. All are in the United States, Canada, Sweden, Norway, Denmark, Spain or the United Kingdom. None is in mainland China, Hong Kong, Macau or anywhere else in Asia.
3. CoreWeave's Serverless Inference model list includes DeepSeek V4.1 Flash.
4. OpenRouter's endpoint list for the model (`GET /api/v1/models/deepseek/deepseek-v4.1-flash/endpoints`) shows `coreweave/fp8` with `response_format`, `structured_outputs`, `tools` and all four `tool_choice` modes, fp8 quantization, and $0.13 per million input tokens and $0.65 per million output tokens.

**What this does not prove.** No page says which zone serves this endpoint. The claim is the weaker one the rule needs: every location CoreWeave publishes is outside China. When this record was written for SAV-10 (17 Nov), it was also **not confirmed by a live call**: no request had been sent through the pin, because live calls need Muhammed's approval (SAV-22 §8). The opt-in smoke test `test_text_model_returns_schema_json_from_the_pinned_provider` checks it. Since then, real calls have reached the pin: on 24 Nov a real save's extraction was refused for the dated model id (the SAV-50 bug), and in the owner-run live check at `b72c3716a959aae3167a097511de6e47ca159739` (28 Nov 2026, SAV-50) one pinned extraction was served by `CoreWeave` through `coreweave/fp8` and accepted. That confirms the route the pin allows is the one used. It still does not show which zone serves it.

**Other endpoints that were looked at:**

| Endpoint | Evidence of the serving region | Input / output, $ per M tokens | Why not |
|---|---|---|---|
| `fireworks/us` | Fireworks' docs: its US-only Serverless "serves inference exclusively from the US", and lists this model. No page ties OpenRouter's `fireworks/us` to that product | 0.45 / 1.80 | The strongest provider statement, at about 3.5 times the input price. The best alternative if a stated US-only route is wanted |
| `gmicloud/fp8` | OpenRouter lists `datacenters: ["US"]` | 0.18 / 0.72 | No `structured_outputs`; `tool_choice` `required` not supported |
| `venice/fp8` | OpenRouter lists `datacenters: ["US"]` | 0.30 / 1.20 | Dearer; not checked against the provider's own pages |
| `baseten/us`, `inference-net/us`, `wafer/us` | Only the `/us` in the slug. OpenRouter's docs don't say the suffix fixes where a request is processed, and Baseten says residency "depend[s] on the endpoint and agreement" | 0.30 / 1.20, 0.10 / 0.60, 0.05 / 0.57 | A slug is not evidence |
| `deepinfra/fp8` | Headquarters only (US). No statement on where inference runs | 0.14 / 0.42 | The price SAV-7 measured, but no serving-region evidence |
| `together`, `crusoe/fp8`, `parasail/fp8`, others | Headquarters only | 0.29–0.30 / 1.20 | No serving-region evidence |
| `baidu/fp8`, `streamlake/fp8`, `alibaba` | Headquarters in China, or data centres that include China | | Not eligible |

OpenRouter's own US routing (`us.openrouter.ai`) is not an option: this model is not in its in-region list, and it needs a Business or Enterprise plan.

**How the pin is enforced, twice:**

- **In the request.** Every text-model request carries `provider: {"only": [slug], "order": [slug], "allow_fallbacks": false}`. OpenRouter may use that one endpoint and nothing else.
- **In the response.** Every request sends `X-OpenRouter-Metadata: enabled`, so the reply carries `openrouter_metadata` (OpenRouter's "Router metadata" guide, read 18 Nov 2026). `app/models/openrouter/routing.py` accepts the reply only if all of these hold, and otherwise discards it with `ProviderPinViolationError`:
  - the metadata is there and well formed;
  - exactly one endpoint in `endpoints.available` has `selected: true` (a JSON boolean), and it names `TEXT_MODEL_PROVIDER_NAME` (any letter case) and `TEXT_MODEL` or the dated id its model record links to it (see [Dated model ids](#dated-model-ids-sav-50));
  - `attempt`, the number of the attempt that succeeded, is a JSON integer of 1 or more;
  - every entry in `attempts` is the pinned provider and `TEXT_MODEL` or that linked dated id. A failed attempt elsewhere still means the request was sent elsewhere;
  - after more than one attempt, `attempts` is complete: one entry per attempt, the last with status 200. If it is missing, empty or shorter, the earlier attempts are unidentified and the reply is refused. With a single attempt the list may be missing (OpenRouter only promises it when the router retried), because the selected endpoint is then the only one called;
  - a top-level `provider` field, if a response has one, names the same provider.
- **Candidates are not calls.** `endpoints.available` lists what the router considered. Another provider listed there with `selected: false` was not sent the request, so it does not fail the reply; the selected endpoint and the attempt history decide.
- **Only documented fields count as proof.** OpenRouter's chat completion reference does not promise a top-level `provider` field, so it is never accepted as evidence. It can only make a reply fail, when it contradicts the metadata.
- **Cache replays are refused.** OpenRouter strips the metadata from them ("Cache hits never include `openrouter_metadata`"), so there is no proof of who served the original. They fail with the same error.
- `DeepSeekGenerator` cannot be built without a pin.

### Dated model ids (SAV-50)

On 24 Nov 2026 every extraction failed with `ProviderPinViolationError`: the request asked for `deepseek/deepseek-v4.1-flash`, and the routing metadata named the served model `deepseek/deepseek-v4.1-flash-20260910`. The check compared the two exactly.

**What OpenRouter documents and answers** (read 28 Nov 2026):

- "List available models" gives every model record an `id`, "the routable slug used in API requests", and a `canonical_slug`, "the permanent canonical reference for the underlying model checkpoint". `GET /api/v1/model/{author}/{slug}` returns one record: "Detailed record for a single model, resolving aliases and variants automatically".
- For our model it answers `{"data": {"id": "deepseek/deepseek-v4.1-flash", "canonical_slug": "deepseek/deepseek-v4.1-flash-20260910", ...}}` (recorded keyless, `tests/fixtures/openrouter/dated_model/model_record.json`). The dated id itself has no record: HTTP 404.
- The router-metadata guide defines `requested` as "the model slug (or alias) the client sent. May differ from the provider/model that actually served the request". Nothing in a chat completion links the dated id to the undated one.

**The rule.** A model id in the selected endpoint or in any attempt names the configured model only when it is:

- exactly `TEXT_MODEL`; or
- if `TEXT_MODEL` is not itself dated, the `canonical_slug` of `TEXT_MODEL`'s own model record: the record's `id` must be `TEXT_MODEL` and its `canonical_slug` must differ from it.

No spelling rule decides what is accepted: a fabricated date (`-20000101`), another snapshot the record does not name, a suffix (`-pro`), another letter case or a sibling model is refused.

**A dated `TEXT_MODEL` is always exact.** A configured id whose last `-`-separated part is eight ASCII digits (`...-20260910`, the form of every `canonical_slug` in OpenRouter's docs and records) is a pinned snapshot. Its model record is never read, so nothing the catalog answers, whether a record linking a newer snapshot, a 404 (today's answer for the dated id), an outage or a timeout, can widen it: only the exact id passes, on the selected endpoint and every attempt (`is_dated_model_id` in `app/models/openrouter/catalog.py`). This test only narrows: it never makes a served id acceptable, and it has no calendar check, so it errs toward treating an id as dated.

A linked dated id is accepted only if every other rule above also holds: the provider of the selected endpoint and of every attempt, the attempt number and history, and the top-level `provider` field are checked exactly as before, and a reply that fails any of them is refused whatever the record says. The record may be read before an earlier attempt's provider is inspected (the selected endpoint is checked first), but that read never accepts a reply on its own. An attempt history that mixes the configured id and its linked dated id is accepted: both name the same model.

**How the record is read** (`app/models/openrouter/catalog.py`, `ModelCatalog`):

- **Only when needed.** Never for a dated `TEXT_MODEL`. A reply that names exactly `TEXT_MODEL`, or whose selected endpoint is another provider or whose routing metadata is missing or malformed, never triggers a read. A reply whose selected endpoint names another model triggers one, even if a later check (such as an earlier attempt at another provider) refuses it anyway.
- **Transport.** One `GET {OPENROUTER_BASE_URL}/model/{TEXT_MODEL}` on the shared HTTP client, with the OpenRouter key it already carries. The endpoint is public; no new service, setting or dependency.
- **Timeout:** `TEXT_TIMEOUT_SECONDS`, the text model's own limit. **No retries of its own:** the shared transport only posts, and is not changed here. A failed read fails the reply, and the pipeline's job retry (`ModelError` is retryable) reads it again on the next try.
- **Caching.** The link is kept in memory for the life of the process, per model id, behind a lock, so concurrent replies cause one read. If a reply names a dated id that the kept link does not match, the record is read once more before the reply is refused, so a move to a newer snapshot is picked up without a restart. A refused reply can therefore cost one extra read; a passing one costs none after the first.
- **Failure is closed.** A network failure or timeout, any status other than 200 or 404, a body that is not JSON, or a record without a string `id` and `canonical_slug` discards the reply with `ProviderPinViolationError`, whose problem says the model record is unavailable and why (the failure's type or HTTP status, never a body). A 404, a record for another id, or a `canonical_slug` equal to the id means "no link": only the exact id passes.

**The error names what it saw.** `ProviderPinViolationError` carries `actual_model` next to `actual_provider`, and its message labels them: `... the selected endpoint serves another model (model 'deepseek/deepseek-v4.1-flash-pro')`, or `... another provider served the reply (provider 'DeepInfra')`. Before, a model mismatch printed the provider's name where the model belonged. Only ids from the routing metadata appear, never reply content.

**Confirmed live** (owner-run check `tests/live/test_dated_model_pin_live.py` at `b72c371`, 28 Nov 2026, evidence posted on SAV-50): a request for `deepseek/deepseek-v4.1-flash` pinned to `coreweave/fp8` came back with the top-level `model` and `requested` undated, one selected endpoint `CoreWeave` naming `deepseek/deepseek-v4.1-flash-20260910`, `attempt: 1` and no `attempts` list. The record read returned that id as `canonical_slug`, and the reply was accepted. `tests/fixtures/openrouter/dated_model/chat_completion_dated_model.json` holds those routing fields.

**Configuration.** `.env.example` keeps the undated id, so a new checkout follows OpenRouter's current snapshot. A local `.env` that was switched to the dated id as a workaround goes back to the undated id after this change is merged.

**When no route is available.** If the pinned endpoint cannot serve a call, OpenRouter answers 404 or 503 (its docs name both). A 503 is retried like any outage. After that `generate` raises `ProviderRouteUnavailableError`, which names the provider and says that no fallback is allowed. The request is never sent anywhere else.

**The escalation model** sends the same header but is not pinned. Its result reports the selected provider when the metadata names exactly one, and `None` otherwise; nothing is refused for that.

### Replies with the wrong shape

A chat completion whose choice has no `message` object, whose `content` is neither text nor null, whose `tool_calls` is not a list, or whose tool call is not a function call raises `ModelResponseError`. Null `content` is valid only next to at least one tool call: that is a tool-only reply. An empty string is valid text. A reply is never turned into an empty success.

Embeddings are matched to their texts by `index`, and only a JSON integer from 0 to the number of texts minus one counts. `1.9`, `1.0`, `true`, `"1"` and `-1` are refused, never rounded or converted, and a repeated index is refused.

### Test fixtures

For SAV-10, `tests/fixtures/openrouter/` held only responses **written by hand** from OpenRouter's public documentation of 17 and 18 Nov 2026, with invented content. They were not recordings: SAV-7 kept none. The router-metadata guide's own examples are Responses API replies; the fixtures put the same object next to `choices`, as the guide says it is placed.

**The recorded exception (SAV-50).** `tests/fixtures/openrouter/dated_model/` holds recorded data: two model records fetched keyless on 28 Nov 2026, and a chat completion whose `model`, `object` and `openrouter_metadata` are copied unchanged from the anonymized evidence of the owner-run live check at `b72c3716a959aae3167a097511de6e47ca159739` (28 Nov 2026, SAV-50); its content, usage and ids are invented. That run confirmed, for one pinned chat completion, that `openrouter_metadata` sits at the top level next to `choices` and names the provider `CoreWeave`. Its folder's README gives the provenance. Every other file in `tests/fixtures/openrouter/` is still hand-written and has not been compared with a recorded real response.

## Needs the owner's decision

1. **`httpx` becomes a runtime dependency.** It was already in the project, but only as a development tool (for tests). The clients need an async HTTP client when the app runs, so `pyproject.toml` now lists it under `dependencies`. No new package is installed. AGENTS.md §1 asks for approval of a new dependency; this is the request. To undo it: move the line back and replace the transport in `app/models/openrouter/transport.py`.
2. **The provider.** Is `coreweave/fp8` on the evidence above acceptable, or should the pin be `fireworks/us` (a stated US-only route, about 3.5 times the input price)? Changing it is two lines in `.env`.
3. **A live smoke run** of `tests/live/` (six calls, a fraction of a cent) to confirm the pin, the routing metadata on a real chat completion and the hand-written fixtures. (SAV-10's request. Since then the owner-run live check at `b72c3716a959aae3167a097511de6e47ca159739` (28 Nov 2026, SAV-50) covered one pinned chat completion and its routing metadata; no run of the six smoke calls is recorded here.)

## Alternatives considered

- **The `openai` SDK pointed at OpenRouter.** A new dependency that still would not cover the decisions endpoint, and whose typed responses drop the `openrouter_metadata` object the pin check needs.
- **The standard library's `urllib` in threads.** No dependency at all, but blocking calls in a thread pool under an async pipeline, with timeouts and connection reuse written by hand.
- **Trusting the top-level `provider` field.** The first version of this change did. OpenRouter does not document it on chat completions, so the Reviewer asked for the documented routing metadata instead.
- **Accepting the pinned provider when it is merely among the candidates.** Proves nothing about who served the reply; only the `selected` endpoint does.
- **Refusing any other provider among the candidates.** The first fix round did. The Reviewer showed it refuses replies that were routed only to the pinned provider, because an unselected candidate was never called.
- **Trusting the selected endpoint alone after a fallback.** With `attempt` above 1 and no complete history, an earlier attempt could have gone anywhere, so the reply is refused instead.
- **A spelling rule for dated ids** (SAV-50's first version: the configured id plus `-YYYYMMDD` with a real date). It proves spelling, not the model: the Reviewer showed `deepseek/deepseek-v4.1-flash-20000101` passed. OpenRouter publishes the actual link, so the pin uses that. Any suffix or a prefix match would be weaker still (`-pro`).
- **Configuring the dated id** (the local workaround of 24 Nov). Breaks again whenever OpenRouter moves the model to a newer snapshot, and a new checkout from `.env.example` hits the error first.
- **Trusting the request alone for the pin.** Rejected: a routing change or a misread option on OpenRouter's side would then send user data elsewhere without anyone noticing.
- **Deriving the provider's name from its slug.** `google-vertex` answers as "Google" and `mancer` as "Mancer 2", so the name is its own setting.
- **Failing when the default model hears nothing and the fallback fails.** Rejected for music-only reels, see above.
- **Model settings inside `Settings`.** Migrations and the health endpoint would then need an OpenRouter key.
- **A lint rule instead of a test for the import boundary.** The test also checks itself against every import form, and needs no new tool.

## Consequences

- **SAV-14 (pipeline)** takes `ModelClients` from `build_model_clients()`, or the fakes in `app/models/fakes.py` in its tests. It reads `Transcript.is_empty` and `attempts` for speech routing, catches `TranscriptionFailedError` for failures, and owns the "nearly empty" rule and the audio-track check. Since SAV-47 a failed transcription is recorded on its step and the save continues without a transcript, while `ModelCreditsError` from any model fails the item on the run it happens in, with no item retry (record 0012).
- **SAV-17 (response agent)** uses `text_generator` with tools. A reply's `tool_calls` carry parsed arguments; tool results go back as `tool` messages.
- **The Compose `api` service does not receive the model variables yet,** because the API calls no model. The ticket that starts a worker or wires a model into the API adds them to `docker-compose.yml`.
- **Changing the pinned provider** means changing both `TEXT_MODEL_PROVIDER` and `TEXT_MODEL_PROVIDER_NAME`, and recording the new provider's serving-region evidence here. Where a provider serves from can change; re-check it when the pin or the model changes.
- **Response caching** on OpenRouter would make every cached text reply fail, because a replay carries no routing metadata. Leave it off for the text model.
- **`docs/ARCHITECTURE.md` §3.9** says the provider "is verified with the model clients (SAV-10)". This record is that verification so far. When it was written, the live run was missing; the owner-run live check at `b72c3716a959aae3167a097511de6e47ca159739` (28 Nov 2026, SAV-50) has since confirmed the pinned route for one chat completion. The serving zone is still unproven (see "What this does not prove").

## Still open

1. **Most contracts here are not checked against a recorded real response.** When this record was written for SAV-10, nothing had run against the real API: the contracts came from OpenRouter's documentation and SAV-7's reports, and the router-metadata guide shows its examples on the Responses API and names providers by display name ("OpenAI") without listing CoreWeave's. Since then the owner-run live check at `b72c3716a959aae3167a097511de6e47ca159739` (28 Nov 2026, SAV-50) recorded one pinned chat completion: `openrouter_metadata` at the top level, the provider named `CoreWeave`, the selected endpoint naming the dated id while `model` and `requested` stay undated, and no `attempts` list after one attempt; and the model record's `id` and `canonical_slug`. Still not compared with a recorded real response: the decisions, speech-to-text and embeddings contracts, error bodies, and the routing metadata after a fallback or retry (an `attempts` list). If a real response places or names things differently, a pinned text call fails with `ProviderPinViolationError` instead of going through unchecked.
2. **Video input** is sent as a base64 data URL in a `video_url` part. OpenRouter documents that form for the Responses API and says Gemini on Vertex needs base64; SAV-7 sent MP4 files successfully, but its request shape was not kept.
3. **No retry jitter.** Parallel workers that hit a rate limit together wait the same time. Add it if SAV-14's bulk imports show bursts.
4. **An account-wide allowed-provider list** on OpenRouter would be a third guard for the pin. It is an account setting, so it is Muhammed's to set.
