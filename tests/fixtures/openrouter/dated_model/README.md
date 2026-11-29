# Dated model id fixtures (SAV-50)

On 24 Nov 2026 a real extraction call on `TEXT_MODEL=deepseek/deepseek-v4.1-flash`
was refused with `ProviderPinViolationError`: OpenRouter's routing metadata named
the served model `deepseek/deepseek-v4.1-flash-20260910`, the configured id plus a
date. The raw response was not kept, so this file is **not a recording**. It is
written by hand from that error, the model and provider it named, and the shape of
the other chat completion fixtures in `tests/fixtures/openrouter/`.

Every value except the model id and the provider name is invented: no caption,
transcript, message or user id from a real account.

| File | What it shows |
|---|---|
| `chat_completion_dated_model.json` | A reply to a request for the undated id, served by the pinned provider under the dated id. `requested` is what was sent; the selected endpoint, the attempt and the top-level `model` carry the dated id |

When the opt-in live check `tests/live/test_dated_model_pin_live.py` logs a real
reply's routing metadata, compare it with this file and update the file if they
differ.
