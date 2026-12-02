# 0022: The video model for the escalation

- Status: proposed. **Pending the live run and Muhammed's choice.** The spike is built and reviewed first; Claude and Muhammed then run it locally with spending approved on SAV-61, and this record gets the results table and the chosen model before the pull request.
- Date: 2026-12-01; comparison redesigned on 2026-12-02 under Muhammed's decisions, then cut to version A for the budget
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
| `deepseek/deepseek-v4.1-flash-1017` | text, image | 55 | 0.02 / 0.20; up to 0.60 / 2.40. DeepSeek's own endpoint is the ticket's 0.15 / 0.60, which doubles at peak hours | dropped in version A (decision 5); it would get 8 separate JPEG frames |

The catalog lists modalities per model, not per endpoint, so it cannot show which routes accept video; SAV-7 found one GLM route that did not. The live run records each request's serving provider, and a route that rejects video shows as errors for that model. The spike's estimates use each model's most expensive endpoint.

## Muhammed's decisions of 2 Dec 2026

1. **Costs: accept estimates.** No change to shared model code. When a reply isn't JSON, its measured charge is lost and its estimate is kept. The report says which costs are estimates, and OpenRouter's dashboard gives the real total.
2. **Coverage: no restrictions.** The comparison covers every kind of reel: sport, music, scenery, untyped and anything else, not only places and movies. The model works out the type itself, from the post and its media, and type accuracy is scored.
3. **DeepSeek: frames are its only route** (OpenRouter offers it no video input). The frame count and layout are the Developer's choice, recorded here.
4. **Shared code:** minimal, tested changes that don't alter the live bot are approved.
5. **Budget, version A** (later on 2 Dec): at most **$1.50 in total**. Each case runs **once**, and `deepseek/deepseek-v4.1-flash-1017` is dropped: it sees only 8 still frames with no sound, and it was the second most expensive in the estimate. Five candidates remain. The run uses a ten-reel subset of the 30 labelled cases; the dry-run estimate is about $0.93 worst case for at most 100 requests. **One run per case means no consistency measurement.**

## How the comparison works

`scripts/spikes/video_models` ([README](../../scripts/spikes/README.md#video_models-which-video-model-for-the-escalation-sav-61)) asks each candidate to do what production's classify and extract steps do together. Each attempt is two calls to the same model:

1. **The type step.** Production's type question (`classify_type_question`), with the post's collection, caption and transcript and its media. The model answers with one of production's options: every registered type with its description, or "none of these". A test checks the options against `PostClassifier`'s.
2. **The extraction step.** Production's escalation request (the same wording, schema and settings as `extract`) for the type the model picked, through the new `Extractor.ask_escalation_model`.

The label is never sent, and the requests are the same whatever it says; it is read only after both calls, to score. Each case goes to each model once (decision 5), with no retry. The settings are production's, from `.env.example`. Models without audio still get the speech through the transcript. A model that takes images only would get 8 separate JPEG frames, each the first frame at or after the middle of one of 8 equal stretches of the video, at most 720 px tall; a real-ffmpeg regression checks this (a 16-second clip gives 1, 3, …, 15 s). With DeepSeek dropped no candidate takes frames, so the run samples none.

**Scores per model:**
- type correct, credited only to answered attempts;
- named thing correct;
- hallucinated names: automatic for answers with mentions; for free text, judged by hand offline and reported as pending until then;
- category correct;
- area correct;
- invalid or empty output;
- error rate;
- median and 90th-percentile latency of both calls;
- cost per save, from fully measured attempts, with unknown and estimated attempts counted next to it;
- cases stable over repeated runs: **not measured** in version A, since each case runs once. The reports say so instead of showing a rate;
- serving providers.

Name and area are read through the schema of the type the model picked. A failed or invalid attempt counts as wrong.

The cases are ten of Muhammed's own saves of several kinds (scenery, sport, restaurants and religious speech), chosen from 30 labelled by Claude and corrected by Muhammed. The videos, labels and reports stay outside the repository.

### The one shared-code change

`Extractor.ask_escalation_model(type_name, post, media)` sends only the escalation request, for any type and with the media given directly. It is added at the end of the class; `extract` is unchanged, and the live pipeline never calls it. A test checks that its request equals the one `extract` sends for the same type, post and media. SAV-45 also edits `app/pipeline/steps/extract.py` and already conflicts with `main` there; the new method falls inside one of those existing conflicts. SAV-45 changes `_input_text` to take a note language, so whichever lands second passes it through the method; mypy and the equality test would catch a mismatch.

### What the measurement can't see

1. **The charge of a reply that is not JSON.** `ChatCompletionsGenerator` rejects it inside `app/models` before its `usage.cost` is read, so that call keeps its estimate, marked `estimate`. Muhammed accepted this (decision 1). Reconcile with the run's generations on OpenRouter's activity page.
2. **Hallucinated names in free text need a person.** A team or player named in any sentence can't be told from other words without a judge, and no model judges it, so those checks stay pending until a judgment file is applied with `--rescore`.
3. **Consistency.** Each case runs once (decision 5), so the results don't show whether a model gives the same answer every time. A right answer may be luck, and a wrong one a bad draw.
4. **The type step is not production's decision call.** Production asks Gemini Decision 1 through the decisions endpoint, before speech-to-text. Here the candidate answers the same question and options through chat completions, with the transcript too. It measures whether the video model could take on the type decision, not how Decision 1 does.

## Results

Pending the live run.

## Decision

Pending Muhammed's choice. Once made, `.env.example`'s `ESCALATION_MODEL` and the architecture and development docs that name the model change with it, coordinated with the other open work.

## Alternatives

- **Keep the stopgap without measuring.** It works today, but nothing shows it finds names better than models that cost a third as much, or that it doesn't invent them.
- **One call that returns the type and every type's fields at once.** It is cheaper, but it needs a combined schema production never sends, and strict schemas with nested alternatives are where models differ most. Two calls keep the extraction request exactly production's.
- **Give the model the labelled type** (the first design). Simpler, but it measures less than Muhammed asked for and limits the cases to types production escalates.
- **Propagate the charge of rejected replies through `ModelResponseError`.** It would close gap 1, but it changes the shared provider interface; Muhammed declined it.
- **Three runs per case on all six candidates and all 30 labelled cases** (the plan before decision 5). It would measure consistency and DeepSeek's frames, but its dry run planned 1,080 requests at up to $18.55, well over the $1.50 Muhammed set.
- **Retry failed requests,** as production does. It would hide how often a model fails and inflate its latency.

## Consequences

- One additive shared-code change, `Extractor.ask_escalation_model`; the live bot's requests, routing and outputs are unchanged.
- The live run sends up to two calls per attempt: in version A, at most 100 requests (10 cases × 5 models × 1 run × 2 steps), estimated at about $0.93 worst case under Muhammed's $1.50 total cap. The spike refuses to run without `--spend-cap`, refuses a plan whose worst case doesn't fit under it, and refuses in CI.
- Turning the video model into a pipeline tool that is called whenever the text isn't enough is a later ticket.
