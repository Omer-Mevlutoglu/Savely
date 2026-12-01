# 0022: The video model for the escalation

- Status: proposed. **Pending the live run and Muhammed's choice.** The spike is built and reviewed first; Claude and Muhammed then run it locally with spending approved on SAV-61, and this record gets the results table and the chosen model before the pull request.
- Date: 2026-12-01
- Ticket: SAV-61

## Context

On 1 Dec 2026 OpenRouter removed `google/gemini-2.5-flash`, the `ESCALATION_MODEL` chosen in [record 0008](0008-model-choices.md). From then on every save that needed the video model failed after its retries with HTTP 404. As a stopgap, Muhammed set his own `.env` to `google/gemini-3.5-flash-lite`. This record picks the long-term model with evidence.

Round 3 of record 0008 compared five models on three reels and three muted copies, with a schema of its own. `z-ai/glm-5.3-flash` rejected video with HTTP 400 on the route it reached (it needed reasoning on), `qwen/qwen3.8-flash` was slow (28 s median), and every working model claimed speech in muted videos. Nobody had labelled the reels, so names were not scored.

## Candidates (OpenRouter's public catalog, 1 Dec 2026, no paid call)

`GET /api/v1/models` and `GET /api/v1/models/{id}/endpoints` were read without a key. All six ids exist; `google/gemini-2.5-flash` does not. The candidates are not pinned to a provider, so any listed endpoint may serve a request, and prices differ by endpoint.

| Model | Input modalities | Endpoints | $ per M tokens, input / output: model price; range over endpoints | Sent |
|---|---|---|---|---|
| `google/gemini-3.5-flash-lite` (stopgap, baseline) | text, image, video, file, audio | 6 (Google, Google AI Studio) | 0.30 / 2.50; 0.15–0.54 / 1.25–4.50 | the MP4 |
| `google/gemini-2.5-flash-lite` | text, image, file, audio, video | 3 (Google AI Studio) | 0.10 / 0.40, audio 0.30; 0.05–0.18 / 0.20–0.72 | the MP4 |
| `meta/muse-ember` | text, image, video, file, audio | 2 (Google, Meta) | 0.10 / 0.50 on both | the MP4 |
| `qwen/qwen3.8-flash` | text, image, video | 3 (Alibaba, Featherless) | 0.15 / 0.47; up to 0.15 / 0.50 | the MP4 |
| `z-ai/glm-5.3-flash` | text, image, video | 39 | 0.0356 / 0.0815; up to 0.225 / 0.75 | the MP4 |
| `deepseek/deepseek-v4.1-flash-1017` | text, image | 55 | 0.02 / 0.20; up to 0.60 / 2.40. DeepSeek's own endpoint is the ticket's 0.15 / 0.60, which doubles at peak hours | one 4 × 2 grid of 8 frames |

The catalog lists modalities per model, not per endpoint, so it cannot show which routes accept video; SAV-7 found one GLM route that did not. The live run records each request's serving provider, and a route that rejects video shows as errors for that model. The spike's estimates use each model's most expensive endpoint.

## How the comparison works

`scripts/spikes/video_models` ([README](../../scripts/spikes/README.md#video_models-which-video-model-for-the-escalation-sav-61)) runs production's own extract step, unchanged. A stand-in text model names nothing, so every case escalates. The candidate is the escalation model, built by `app.models.factory` with production's settings from `.env.example`, and a wrapper keeps its own reply. Every model therefore gets the same wording, the type's schema, the caption, transcript and collection, temperature 0, the 2,000-token limit and the 60 s time limit. Each case goes to each model 3 times, with no retry. Models without audio still get the speech through the transcript.

Scores per model: the named thing correct, hallucinated names (automatic for mentions; by hand for free text, otherwise reported as pending), the category correct, the area correct, invalid or empty output, the error rate, median and 90th-percentile latency, the charge per save (answered and invalid replies, with requests kept at their estimates counted next to it), the cases that ended the same way in all 3 runs, and the providers that served it. The type is an input (the decision model's job), so it is not scored.

The cases are 15 to 20 of Muhammed's own saves, labelled by Claude and corrected by Muhammed. The videos, labels and reports stay outside the repository.

### What production's interfaces don't allow, so the spike doesn't do

The spike changes no production code: SAV-45 is open on the same extract step. Within that, two parts of the ticket can't be done as written:

1. **Only `place` and `movie` posts can be cases.** Production calls the video model only for a type with a resolver whose text named nothing. Sport (a team or a player), music and other posts without a built-in type never reach it, so the spike refuses them. Measuring those needs the escalation to run for other types, which is the later pipeline-tool ticket.
2. **DeepSeek gets one picture, not separate frames.** The escalation sends exactly one media part. The 8 frames therefore travel as one JPEG grid, taken at the middle of 8 equal stretches, the same in every run. Separate frames would need the extract step to accept several media parts.

### What the measurement can't see yet

1. **Hallucinated names in free-text answers need a person.** A place's or movie's answer lists its names in mentions, so an invented one is caught automatically. A post without a type gets free text only. There, a team or player named in any sentence can only be told by a person reading it, so those checks stay **pending**: reported as unscored, never as clean, until a judgment file is applied with `--rescore`. No model judges them. Today this only matters once such posts can be sent (gap 1 above).
2. **The charge of a reply that is not JSON is lost inside the provider client.** `ChatCompletionsGenerator.generate` raises `SchemaOutputError` for a reply whose content is not a JSON object, and `ModelError` carries no usage. The spike therefore keeps that request at its estimate, marked `unavailable`. It is never dropped, but it isn't the real charge either. A reply that is valid JSON but breaks the schema keeps its charge. The smallest change that would close this: an optional `cost_usd` on `ModelResponseError`, which `ChatCompletionsGenerator` fills from `usage.cost` whenever it rejects a reply whose body it read (`SchemaOutputError`, a missing message, a provider error in the reply). The spike would then read it from the error. That is about 15 lines in `app/models/errors.py` and `app/models/clients/chat_completions.py`, plus a test. It isn't made here: it changes the provider interface, and `app/models/errors.py` is also changed by SAV-45.

## Results

Pending the live run.

## Decision

Pending Muhammed's choice. Once made, `.env.example`'s `ESCALATION_MODEL` and the architecture and development docs that name the model change with it, coordinated with the other open work.

## Alternatives

- **Keep the stopgap without measuring.** It works today, but nothing shows it finds names better than models that cost a third as much, or that it doesn't invent them.
- **A request of the spike's own,** as round 3 had. Simpler, and it could send several frames and any type. But it measures a request production never sends, and it would copy the prompt.
- **A public escalation method on `Extractor`.** It would make every type and several frames possible without a stand-in, but it changes production code that SAV-45 is changing too. It can come with the pipeline-tool ticket.
- **Retry failed requests,** as production does. It would hide how often a model fails and inflate its latency.

## Consequences

- No production code changes for the comparison. Two measurement gaps (above) wait for decisions: free-text name checks need a person, and the charge of a reply that is not JSON needs the provider-interface change described.
- The live run costs money and needs Muhammed's approval of an amount on SAV-61. The spike refuses to run without `--spend-cap`, and refuses in CI.
- The comparison covers what production escalates today. Sport, music and other untyped posts wait for the pipeline-tool ticket.
