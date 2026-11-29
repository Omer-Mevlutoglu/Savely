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

## `collection_caption_probe.py`: the caption of a collection-saved reel (SAV-43)

A reel saved into a collaborative collection shared with the bot arrives as `unsupported_type` with only an MP4 link, so it has no caption (record [0003](../../docs/decisions/0003-collaborative-collections.md)). This probe tries the official read-only Graph API routes that weren't tested before: the message by its Graph id, its edges, and an IG Media lookup by the `asset_id` in the MP4 link, on v27.0 and v21.0. Record 0003's SAV-43 section lists every step and what Meta's documentation predicts for it.

The script uses only the standard library, so it needs Python 3.12 but no virtualenv or dependency. macOS's own `python3` is older, so the commands below use `uv run --no-project --python 3.12 python`; any Python 3.12 works the same. **Copy it to a folder outside every Git repository and worktree and run it there.** It refuses webhook files and raw folders inside a Git tree.

### 1. Record the samples (Muhammed, about 10 minutes)

Run a signature-checking recorder behind ngrok as in record 0002 ("How to record again"). Keep raw bodies in a private folder such as `~/savedagent-probe/` (not in a repo). Then, from the tester account, with no other messages in between and **at least 30 seconds between the three steps** (a clock helps):

1. **C1:** save a third-party reel **that has a caption** into the collection shared with the bot. Save the webhook body as `c1.json`.
2. **S1:** send **the same reel** to the bot with the Send button. Save it as `s1.json`. Its caption is the reference the probe looks for; it is never printed.
3. **C3 (optional):** save a reel **published by the bot account, with a caption**, into the collection. Save it as `c3.json`. Skip it if the bot has no such reel.

Why the gap: the probe attributes a webhook to a Graph message only when exactly one message from the tester was created within 10 seconds of it, and that message is within 10 seconds of no other recording. Recordings closer than 30 seconds make the message steps (M3–M5) **inconclusive**, and the dry run warns about it ("Record again"). Why not wait longer: only the 20 newest messages of a chat can be read. Three recordings 30–60 seconds apart, with no other messages, stay far inside that limit; run the probe within a few minutes of the last one.

### 2. Dry run (no token, nothing sent)

```bash
cd ~/savedagent-probe
uv run --no-project --python 3.12 python -I collection_caption_probe.py --collection-webhook c1.json --send-webhook s1.json \
    --own-collection-webhook c3.json
```

It prints the webhook facts (step W1) and the plan with placeholders. It must say 30 requests or fewer.

### 3. Live run (read-only, needs Muhammed's approval on SAV-43)

```bash
uv run --no-project --python 3.12 python -I collection_caption_probe.py --collection-webhook c1.json --send-webhook s1.json \
    --own-collection-webhook c3.json --live
```

Paste the bot's token from **API setup with Unified login → Generate access tokens** at the hidden prompt. It is sent only in the `Authorization` header, never stored, and never printed. Redirects are never followed (a 3xx is reported as "redirect not followed"), so the token can't be carried to another host or over plain HTTP. If the terminal can't hide what you type, the probe stops before reading anything; run it in an interactive terminal such as Terminal.app.

- `--host instagram` repeats the run on `graph.instagram.com`. It needs a token from Business Login for Instagram; the existing Unified-login token is rejected there (record 0013, B0). Getting a new token needs Muhammed's approval.
- `--versions v27.0,v21.0` is the default.
- `--raw-dir <folder outside any repo>` keeps raw responses for the owner's private check, with the token redacted. Delete them after the results are posted.

### 4. Post the results

The output is a Markdown table that holds only steps, request templates, statuses, error codes, field names, string lengths, whether a `caption` field came back, and where the S1 caption was found, if anywhere. M2 lists the whole chat, the Send share included, so it is never searched as a whole: its evidence is the `M2m` row, built from the attributed collection message only. The notes under the table say for each sample whether it was attributed or why it is inconclusive. Check it once for anything private, then post it on SAV-43 with the date, the host and versions, and which samples were used. Then delete `c1.json`, `s1.json`, `c3.json` and any raw folder.

Tests: `tests/spikes/test_collection_caption_probe.py` uses the anonymized fixtures and a fake Graph API, so `pytest` stays offline.
