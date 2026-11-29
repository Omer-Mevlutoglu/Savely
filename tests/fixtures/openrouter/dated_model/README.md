# Dated model id fixtures (SAV-50)

On 24 Nov 2026 a real extraction on `TEXT_MODEL=deepseek/deepseek-v4.1-flash`
was refused with `ProviderPinViolationError`: OpenRouter's routing metadata named
the served model `deepseek/deepseek-v4.1-flash-20260910`. OpenRouter's model
record links the two ids (`canonical_slug`), and the pin now checks that link.

| File | Provenance | What it shows |
|---|---|---|
| `model_record.json` | **Recorded** on 28 Nov 2026 from the public, keyless `GET https://openrouter.ai/api/v1/model/deepseek/deepseek-v4.1-flash` (HTTP 200). Trimmed to `id`, `canonical_slug`, `hugging_face_id`, `name`, `created`, `context_length`, `links` and `endpoints`; values unchanged | The routable id and the dated `canonical_slug` it stands for |
| `model_record_not_found.json` | **Recorded** on 28 Nov 2026 from `GET https://openrouter.ai/api/v1/model/deepseek/deepseek-v4.1-flash-20260910` (HTTP 404), unchanged | A dated id has no record of its own, so a dated configured id has no link and is matched exactly |
| `chat_completion_dated_model.json` | **Reconstructed, not recorded.** The 24 Nov response was not kept. Written by hand from that error, the model and provider it named, and the shape of the other chat completion fixtures in `tests/fixtures/openrouter/` | A reply to a request for the undated id, served by the pinned provider under the dated id |

The model records are public catalog data: no key, account or user data. The
chat completion's content, usage and generation id are invented.

## Replacing the reconstructed chat completion with recorded evidence

The opt-in live check `tests/live/test_dated_model_pin_live.py`, run by the
owner with `LIVE_EVIDENCE_PATH` set, writes a JSON file with the run's
provenance and, for the real chat completion, only its `model`, `object` and
routing metadata (`requested`, `strategy`, `summary`, `attempt`, endpoints and
attempts). To derive the fixture from it:

1. Take `exchanges[]` entry with `"path": "/api/v1/chat/completions"`.
2. Copy its `model`, `object` and `openrouter_metadata` fields into
   `chat_completion_dated_model.json` unchanged. Fields the evidence does not
   keep (`region`, `is_byok`, `endpoints.total`) are dropped from the fixture.
3. Keep the fixture's invented `id`, `created`, `choices` and `usage`: the
   evidence never holds the real ones.
4. Change the "Provenance" cell above to "Recorded routing fields" with the
   evidence's `captured_at`, `tested_commit`, case and language.
5. Run `pytest tests/models/clients/test_dated_model_pin.py`: the positive and
   negative cases all start from this file.
