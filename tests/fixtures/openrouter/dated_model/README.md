# Dated model id fixtures (SAV-50)

On 24 Nov 2026 a real extraction on `TEXT_MODEL=deepseek/deepseek-v4.1-flash`
was refused with `ProviderPinViolationError`: OpenRouter's routing metadata named
the served model `deepseek/deepseek-v4.1-flash-20260910`. OpenRouter's model
record links the two ids (`canonical_slug`), and the pin now checks that link.

| File | Provenance | What it shows |
|---|---|---|
| `model_record.json` | **Recorded** on 28 Nov 2026 from the public, keyless `GET https://openrouter.ai/api/v1/model/deepseek/deepseek-v4.1-flash` (HTTP 200). Trimmed to `id`, `canonical_slug`, `hugging_face_id`, `name`, `created`, `context_length`, `links` and `endpoints`; values unchanged | The routable id and the dated `canonical_slug` it stands for |
| `model_record_not_found.json` | **Recorded** on 28 Nov 2026 from `GET https://openrouter.ai/api/v1/model/deepseek/deepseek-v4.1-flash-20260910` (HTTP 404), unchanged | A dated id has no record of its own, so a dated configured id has no link and is matched exactly |
| `chat_completion_dated_model.json` | **Recorded routing fields.** `model`, `object` and `openrouter_metadata` are copied unchanged from the anonymized evidence of the owner-run live check (captured 2026-11-28T08:00:07Z at `b72c3716a959aae3167a097511de6e47ca159739`; case "extract a place from an invented caption, no media"; language `en`; posted on SAV-50 in comment `01a2212b-5925-79a7-8b73-71c4a7b0d874`, run by Claude for Muhammed outside the agent worktrees; an earlier run from a `git archive` export recorded no commit and is not the source). `id`, `created`, `choices` and `usage` are invented: the evidence never keeps them | A real reply to a request for the undated id: the top-level `model` and `requested` are undated, and only the selected endpoint names the dated id. One attempt, so there is no `attempts` list |

The model records are public catalog data: no key, account or user data. The
chat completion's content, usage and generation id are invented.

**Recorded versus synthetic.** Only the fields named "recorded" above come from
OpenRouter. Every other case in `tests/models/clients/test_dated_model_pin.py`
is a synthetic edit of these files made inside the test, never stored here:
another served model or provider, a fabricated date, an earlier failed attempt
or an attempt history (the recorded reply has none), missing or contradictory
routing metadata, and every other model-record answer (another `canonical_slug`,
404 for the configured id, 5xx, timeouts, malformed bodies).

## Refreshing the chat completion from new evidence

The opt-in live check `tests/live/test_dated_model_pin_live.py`, run by the
owner with `LIVE_EVIDENCE_PATH` set, writes a JSON file with the run's
provenance and, for the real chat completion, only its `model`, `object` and
routing metadata (`requested`, `strategy`, `summary`, `attempt`, endpoints and
attempts). To derive the fixture from it:

1. Take `exchanges[]` entry with `"path": "/api/v1/chat/completions"`.
2. Copy its `model`, `object` and `openrouter_metadata` fields into
   `chat_completion_dated_model.json` unchanged, and nothing else: a field the
   evidence does not hold (such as `attempts` after a single attempt) is not
   added.
3. Keep the fixture's invented `id`, `created`, `choices` and `usage`: the
   evidence never holds the real ones.
4. Update the "Provenance" cell above with the evidence's `captured_at`,
   `tested_commit`, case and language.
5. Run `pytest tests/models/clients/test_dated_model_pin.py
   tests/live/test_dated_model_pin_live_gate.py`: the positive and negative cases
   all start from this file, and the gate tests check that projecting it changes
   nothing.
