# Spikes

Small, reproducible experiments that back a decision record. They are not part of the deployed app.

## `model_choices`: speech-to-text and embedding comparison (SAV-7)

This spike repeats round 2 of SAV-7: the same audio clips go to four speech-to-text models, and the same sentences go to two embedding models, all through OpenRouter. The results and the models Muhammed chose are in [`docs/decisions/0008-model-choices.md`](../../docs/decisions/0008-model-choices.md).

### Safe by default

```bash
python -m scripts.spikes.model_choices --media-dir /path/outside/the/repo/fleurs
```

Run it from the repository root, in the project's virtualenv. Without `--live`, **nothing is sent and no key is needed**. The command checks every clip against the recorded hashes, then logs the plan: how many requests a live run would send and the most they could cost.

### A live run costs money and needs Muhammed's approval

SAV-22 §8: no live API calls and no spending without the owner's approval on the issue. With that approval:

```bash
export OPENROUTER_API_KEY=...   # in your shell only; never in a file in this repo

python -m scripts.spikes.model_choices \
  --media-dir /path/outside/the/repo/fleurs \
  --output-dir /path/outside/the/repo/results \
  --live \
  --spent-so-far <total charged so far>
```

| Option | Meaning |
|---|---|
| `--media-dir` | Folder with the FLEURS `manifest.json` and the WAV clips (see below) |
| `--unreferenced-dir` | Optional folder of extra PCM WAV clips without reference transcripts, such as audio taken from private reels |
| `--output-dir` | Where `report.json` is written. Needed with `--live`. Use a new folder: a folder that already holds a `report.json` is refused, so an earlier report is never overwritten |
| `--live` | Send real, paid requests |
| `--spent-so-far` | US dollars already charged for SAV-7 in earlier runs. Needed with `--live`. It was `0.08541` after rounds 1 and 2; later rounds add to it, so use the latest total in record 0008 |
| `--spend-cap` | Cumulative limit. Defaults to the owner's $2.00; it can be lowered but not raised |

What keeps a live run inside the rules:

- **The spending cap is cumulative.** Earlier spending plus this run's whole plan must fit under the cap before the first request. Each request is checked again before it is sent, and its estimate is set aside at that moment. Only a usable charge in the response replaces the estimate, so a request that fails, is cancelled, or reports no charge still counts at its estimate. Estimates are twice the catalog price. If a response charges more than expected and the total reaches the cap, the run stops before the next request and still writes what it measured.
- **The key** is read from the `OPENROUTER_API_KEY` environment variable only. The spike never reads `.env`, and never logs or writes the key.
- **Amounts must be real numbers.** `nan`, `inf` and negative values for `--spent-so-far` and `--spend-cap` are refused before anything is sent. A response whose charge is missing, not finite or negative is also counted at its estimate.
- **The report is secured before the first request.** The output folder is created and `report.json` is claimed up front; if that fails, nothing is sent. If the run breaks or is cancelled part-way, the report is still written with what was spent (`run_finished` is then `false`), and the spending is logged as well. `unconfirmed_this_run_usd` then includes the estimate of the request that was cut off: it may have been charged, so add it to `--spent-so-far` for the next run.
- **Media and results stay outside the repository.** A `--media-dir`, `--unreferenced-dir` or `--output-dir` inside the repository is refused.
- **Private clips stay private.** Clips from `--unreferenced-dir` are labelled by position (`unreferenced-1`), and their transcripts are never written. Only success, latency, cost and metadata are kept for them.
- **Failures stay visible.** No request is retried. An error response or an empty transcript is a failed request and scores as the whole reference deleted.

### What it measures

**Speech-to-text.** Every clip goes to `x-ai/grok-stt-2.0`, `microsoft/mai-transcribe-2`, `openai/gpt-transcribe` and `meta/muse-voice-transcribe-1.0` (`POST /api/v1/audio/transcriptions`). `report.json` holds:

- a model × language table: word error rate (character error rate for Japanese), successes, median and slowest latency, returned charge, and charged dollars per audio minute;
- per model: failed requests, empty transcripts, and how many responses carried a detected language, word timestamps and segment timestamps;
- every request.

**Scoring** is the same for every model (`scoring.py`): Unicode NFKC; case folding, with Turkish dotted and dotless I handled the Turkish way; punctuation, symbols and separators become spaces; spaces are collapsed. Accents, combining marks and digits are kept. Numbers are not spelled out and nothing is transliterated. The rate is all edit errors over all reference words (or characters) of a language's clips.

**Embeddings.** The reference sentences are embedded by `openai/text-embedding-3-large` and `qwen/qwen3-embedding-8b`, once with `dimensions=1024` and once at full size (`POST /api/v1/embeddings`). The returned vectors must have the expected size and be finite and non-zero. Then, for each sentence, the spike checks whether its translation ranks first in each other language, and whether its translations fill the top places among all sentences in the other languages.

**Not repeated by this spike:** the round 1 access checks (Gemini Decision 1, DeepSeek V4.1 Flash, the Gemini 2.5 Flash escalation), the automated judging of private-reel transcripts, and round 3 (the escalation and text-model comparison). The Reviewer ran those by hand; record 0008 has the results.

### The test clips

The clips are from Google's **FLEURS** test set: the same three sentences (ids 1914, 1771 and 1669) in English, Turkish, Arabic, Spanish, Hindi and Japanese.

> FLEURS: Few-shot Learning Evaluation of Universal Representations of Speech. Conneau et al. (2022), Google. Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Source: <https://huggingface.co/datasets/google/fleurs>, revision `70bb2e84b976b7e960aa89f1c648e09c59f894dd`, test split.

The audio and the sentences are not in this repository. [`model_choices/fleurs_provenance.json`](model_choices/fleurs_provenance.json) records, for each of the 18 clips, the language, the sentence id, the dataset's file name, the clip length, and the SHA-256 of the converted audio and of the reference sentence. The spike refuses to run if a clip or a sentence doesn't match.

To rebuild the media folder:

1. For each language (`en_us`, `tr_tr`, `ar_eg`, `es_419`, `hi_in`, `ja_jp`), take `data/<language>/test.tsv` at the revision above. Find the rows with ids 1914, 1771 and 1669 whose file name matches `original_file` in the provenance file. The third column is the reference sentence.
2. Take those audio files from the same revision's test audio. Convert each to mono 16 kHz PCM16 WAV without trimming, and name it `<language>-<id>.wav`. The recorded clips were converted with macOS `afconvert`; the hash check tells you whether your conversion matches.
3. Write `manifest.json` next to the clips:

   ```json
   {
     "dataset": "google/fleurs",
     "revision": "70bb2e84b976b7e960aa89f1c648e09c59f894dd",
     "split": "test",
     "samples": [
       {"language": "en_us", "id": 1914, "reference_raw": "<the sentence>", "audio_file": "en_us-1914.wav"}
     ]
   }
   ```

Extra keys in the manifest are ignored. Only the file name of `audio_file` is used, and it is looked up in `--media-dir`.

### Tests

`tests/spikes/` covers the scoring, the spending cap, the clip checks, the request shapes and the command line. The tests use synthetic clips and a mocked HTTP transport, so `pytest` stays offline.

## `video_models`: which video model for the escalation (SAV-61)

On 1 Dec 2026 OpenRouter removed `google/gemini-2.5-flash`, the escalation model, and every save that needed it failed with HTTP 404. This spike compares the candidates for `ESCALATION_MODEL` on real saves labelled by hand. The results and the model Muhammed chooses go into [`docs/decisions/0022-video-model.md`](../../docs/decisions/0022-video-model.md).

### Safe by default

```bash
python -m scripts.spikes.video_models --cases /path/outside/the/repo/cases.jsonl
```

Run it from the repository root, in the project's virtualenv, on a machine with `ffmpeg` and `ffprobe` (the worker image has both; `--ffmpeg` and `--ffprobe` take other paths). Without `--live`, **nothing is sent and no key is needed**. The command checks every case, measures every video and builds its frame grid, then logs the plan: how many requests a live run would send (cases × 6 models × 3 runs), and the most they could cost, in total and per model.

### A live run costs money and needs Muhammed's approval

SAV-22 §8: no live API calls and no spending without the owner's approval on the issue. Claude and Muhammed run it locally, outside the agent worktrees. With that approval:

```bash
export OPENROUTER_API_KEY=...   # in your shell only; never in a file in this repo

python -m scripts.spikes.video_models \
  --cases /path/outside/the/repo/cases.jsonl \
  --output-dir /path/outside/the/repo/results \
  --live \
  --spent-so-far <total charged for SAV-61 so far> \
  --spend-cap <the amount Muhammed approved>
```

| Option | Meaning |
|---|---|
| `--cases` | The labelled cases (below), outside the repository |
| `--output-dir` | A new folder for `report.md` and `report.json`. Needed with `--live`. A folder that already holds either report is refused |
| `--live` | Send real, paid requests |
| `--spent-so-far` | US dollars already charged for SAV-61 in earlier runs. Needed with `--live` |
| `--spend-cap` | The cumulative limit Muhammed approved on SAV-61. Needed with `--live`; there is no default |

What keeps a live run inside the rules:

- **It refuses CI.** With `CI` set in the environment, `--live` stops before a report is created or a client opened.
- **The key** is read from `OPENROUTER_API_KEY` only, never from `.env`, and is never logged or written.
- **The spending cap is cumulative**, with the SAV-7 spending ledger: the whole plan must fit under it before the first request, and each request's estimate is set aside before it is sent and replaced only by a usable charge from OpenRouter. Estimates are generous: about 300 tokens per second of video, 1,600 per image or grid frame, two characters per token, the full output limit, each model's most expensive OpenRouter endpoint, then doubled.
- **Reports are secured first.** Both are claimed before the first request and written even if the run breaks (`run_finished` is then `false`).
- **Private data stays out of the repository.** Cases, media and results inside it are refused. The extract step reads media from a media store; the copies go to a temporary folder that is deleted when the run ends. Captions and transcripts are never logged or written to the reports.

### What each model gets

Production's own extract step, unchanged (`Extractor.extract`), so every model gets production's system wording (`PIPELINE_PROMPTS`), the schema of the case's type, the collection, caption and transcript, temperature, output limit and time limit:

- The **text model** is replaced by a stand-in that names nothing, so every case escalates as a post whose text named nothing does. No text model is called.
- The **escalation model** is the candidate, built by `app.models.factory.build_model_clients` with production's settings from the committed `.env.example`, checked by `ModelSettings` and `PipelineSettings` (`production.py`). Their environment, `.env` and secrets sources are switched off: a setting missing from `.env.example` is an error, never filled in from the environment. Only the key, the escalation model and the attempts per request (one, no retry) differ. A wrapper keeps the candidate's own reply and latency, because production keeps the text model's answer when the video model names nothing.
- The **media** is read from a media store, as a stored item's is: the MP4 for models that take video. `deepseek/deepseek-v4.1-flash-1017` takes images only, and production's escalation sends exactly one media part, so it gets **one JPEG grid** of 8 frames (4 × 2), taken at the middle of 8 equal stretches of the video. The grid is the same in every run. An image case is shown as it is to every model.

Models without audio input still get the speech through the transcript. Requests go run by run, case by case, model by model, four at a time.

**What it can't send.** Production only escalates types with a resolver (`place`, `movie`). Sport (a team or a player), music and other posts without a built-in type never reach the video model today, so a run refuses such cases before any request. Sending them needs a production change, which waits for Muhammed's decision on SAV-61. Their labels and scoring are ready: re-scoring reads any label, including `"type": "none"`.

The candidates and their prices (OpenRouter's public catalog, checked on 1 Dec 2026) are in [`video_models/settings.py`](video_models/settings.py). Check both again before a live run; they change.

### The cases file

One JSON object per line ([`cases.schema.json`](video_models/cases.schema.json); an invented example is [`cases.example.jsonl`](video_models/cases.example.jsonl)):

| Field | Meaning |
|---|---|
| `id` | A short label for the report. Not a real post id |
| `media_path` | Absolute path of the stored `.mp4` video or `.jpg`/`.jpeg` image (what the fetch step stores), outside the repository. The worker's media folder holds these |
| `caption`, `transcript`, `collection` | What production reads next to the media; `null` when there is none |
| `expected.type` | A built-in type, or `"none"` for a post without one. It picks the schema, as the decision model's answer does in production. A run accepts only `place` and `movie` (above) |
| `expected.category` | Every wording of the open category that counts as right, e.g. `["cafe", "coffee shop"]` |
| `expected.name` | Every wording of the venue, title, team or player that counts as right, or `"none"` |
| `expected.area` | Every wording of the area that counts as right, or `"none"`. Always `"none"` for a type whose answer has no area field (a movie, or no type) |
| `expected.notes` | Free text for the reader |

The videos are Muhammed's real saves, so neither they nor the labels are ever committed.

### What it measures

Per model: the named thing correct; hallucinated names (a name given when the label says none); the category correct; the area correct; invalid or empty output; the error rate; median and 90th-percentile latency of the video model's call; the cost per save; how many cases ended the same way in all 3 runs; and the providers that served it (the models are not pinned). `report.md` also has a per-case table, the pending name checks and every failed request with its charge; `report.json` has every attempt with the model's answer.

A wording counts when it appears as whole words, after case, accents and punctuation are folded (`scoring.py`). For a place or movie, the name is looked for in the name fields of the answer's mentions (a place's `name`, a movie's `title`) and the area in the field the type's area filter reads (a place's `area_hint`), as search reads them; a name only in the summary does not count. An answer without mentions (no type) is free text, so a labelled name is looked for anywhere in it. A failed or invalid request counts as wrong. The type is not scored: here it is an input.

**Hallucinated names** are checked automatically when the answer has mentions: a mention with a name on a case labelled `"none"` is invented. A free-text answer can name a team or a player in any sentence, which only a person can tell, so its check is **pending**: listed under "Pending name checks", shown next to the rate as unscored, and never counted as clean. No model judges it.

**Cost per save** is the mean charge OpenRouter reported per request, answered or invalid, since a rejected reply is paid for too. Each attempt records where its cost comes from: `reported` (`usage.cost`), `not_reported` (a reply without usage) or `unavailable` (no reply reached the spike). The last two are counted next to the cost as "at estimate", and the spending ledger keeps their estimates. A reply that is valid JSON but breaks the schema keeps its charge. A reply that is not JSON at all is rejected inside the provider client, which raises without the reply's usage, so its charge is `unavailable` and stays at its estimate: never dropped, but not the real figure. Keeping it needs a small change to `app/models` (see record 0022).

### Judging pending name checks

After a live run, read each answer under "Pending name checks" in `report.md` and write one line per answer to a JSON Lines file outside the repository ([`judgments.example.jsonl`](video_models/judgments.example.jsonl)):

```json
{"case_id": "match-01", "model_id": "google/gemini-3.5-flash-lite", "run": 2, "invented_name": true, "note": "names two teams the video doesn't show"}
```

Then score the finished run again; nothing is sent and no key is needed:

```bash
python -m scripts.spikes.video_models \
  --cases /path/outside/the/repo/cases.jsonl \
  --rescore /path/outside/the/repo/results/report.json \
  --judgments /path/outside/the/repo/judgments.jsonl \
  --output-dir /path/outside/the/repo/results-judged
```

A judgment can only settle a pending check. One that matches no pending check, or judges an attempt twice, is refused. Checks without a judgment stay pending.

### Tests

`tests/spikes/test_video_*.py` cover the cases file, the frame grid, the scoring and judgments, the requests and their charges (through production's extract step and the real `app/models` clients over a mocked HTTP transport), the settings isolation, the report and the command line, including the CI refusal and re-scoring. The replies come from [`tests/fixtures/openrouter/video_models/`](../../tests/fixtures/openrouter/video_models/), so `pytest` stays offline.

`test_video_frame_grid_ffmpeg.py` runs real ffmpeg on an invented 16-second, 24 fps video whose brightness tells the time, and checks that the grid shows the middle of each stretch (1, 3, …, 15 s). It is skipped where ffmpeg is missing; CI installs ffmpeg and fails on skipped tests. On a machine without ffmpeg, run the spike's tests in the worker image with networking off. The image has no pytest, so mount a folder holding the project's own pure-Python test tools from your virtualenv (`pytest`, `_pytest`, `py.py`, `pytest_asyncio`, `pluggy`, `iniconfig`, `packaging`, `pygments` and their `.dist-info` folders):

```bash
docker run --rm --network none \
  -v "$PWD":/work:ro -v /path/to/test-tools:/opt/testlibs:ro -w /work \
  -e PYTHONPATH=/opt/testlibs -e PYTHONDONTWRITEBYTECODE=1 -e HOME=/tmp \
  --entrypoint python <worker image> -m pytest -p no:cacheprovider tests/spikes
```
