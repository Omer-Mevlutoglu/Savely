# 0003: Saving to a collaborative collection does reach the bot

- Status: spike result recorded. Whether to use this as a capture path is **Muhammed's decision** (see [Proposal](#proposal)).
- Date: 2026-11-16
- Ticket: SAV-6 (the ticket asked for `0002-…`; that number went to the SAV-5 payload record, so this is `0003`)
- Follow-up: SAV-43 (28 Nov 2026) checks whether an official route returns the caption of a collection-saved reel. See [Follow-up: the caption of a collection-saved reel (SAV-43)](#follow-up-the-caption-of-a-collection-saved-reel-sav-43). Its live results are **pending**.

## Context

`docs/ARCHITECTURE.md` §7 asked: if a user saves a post into a collaborative collection that the bot account belongs to, does the bot get a webhook? If yes, users could keep tapping Save as they do today, with no sharing step. The setup from SAV-5 was reused: development mode, the recorder behind ngrok, and Muhammed's personal account (an Instagram Tester).

Muhammed created a **new** collaborative collection with the chat `savedagent2026` as collaborator; collaborators can only be added when a collection is created. He then saved a reel, a photo post, and a reel with a caption into it.

## Result: yes

Every save arrived as an ordinary `messages` webhook in the 1:1 chat between the user and the bot, from the user's `sender.id`, with a valid `X-Hub-Signature-256`. Fixtures: `tests/fixtures/webhooks/instagram_collection_save_*.json`.

| Saved | Attachment type | What the payload holds |
|---|---|---|
| Two reels, saved 20 s apart | `unsupported_type` | **Only a `url`**: a signed `lookaside.fbsbx.com` link that returned the **MP4 file** (about 7 MB each) |
| Photo post | `ig_post` | `ig_post_media_id`, the caption in `title` (166 characters), and a JPEG link. The same shape as a DM share |
| Reel with a caption | `unsupported_type` | Only the MP4 link (2.5 MB). **The caption was not sent** |

### Compared with sharing by DM (record 0002)

| | DM share | Save to the shared collection |
|---|---|---|
| Reel caption | ✅ full caption | ❌ none |
| Reel video file | ❌ only the public page link | ✅ direct MP4 link |
| Reel id or page link | ✅ `reel_video_id` + page URL | ❌ none |
| Photo post | `ig_post` with caption and image | the same |
| Which collection | the user can type a hint | ❌ not in the payload; every collection shared with the bot posts into the same chat |
| Effort for the user | Share → pick the bot | Tap Save (after a one-time setup) |

### Why it works
Muhammed confirmed that **every save into the collaborative collection is automatically posted into his DM chat with the bot**. A collaborative collection is tied to that chat, so each save becomes a message, and the message triggers the webhook. The two reel events were two saves.

The bot didn't have to accept anything. From Muhammed's personal account, **the bot is listed as a member of the collection**. But when he logged in as the bot, the collection **didn't appear in the bot's own saved collections**, and he couldn't save into it from the bot's side. Either way, the bot doesn't need to see it: capture works because each save is posted into the shared chat.

### What a first Graph API check showed (inconclusive)
With Muhammed's approval, we made a few read-only Graph API calls (`graph.facebook.com`) with the bot's Unified-login token (`EAA…`), to see whether the API returns more than the webhook. These are observations for this one account and these requests only:
- Reading a message directly by the webhook's `mid` failed twice with `500 "An unknown error has occurred"`. That leaves **direct message lookup inconclusive**: it may need another id, version, field set or permission.
- Listing the bot's conversations (`/{ig-user-id}/conversations?platform=instagram` with `messages{id,created_time,is_unsupported,attachments,shares}`) worked. It marked the shared posts we tested as `is_unsupported: true`, with no attachments and no shares: the collection saves and the DM shares of reels, photos and carousels alike. Plain texts (`is_unsupported: false`) and one directly sent photo (with `image_data`) came back normally.

In these tests **no missing caption was recovered**, and the **webhook was the richest source we tested**. Other official routes, such as other fields, API versions, or a media lookup by `reel_video_id`, were **not tested**. Until one is shown to work, plan for a collection-saved reel being understood from its video and audio alone.

## Open points
1. **Official enrichment routes are not settled.** Direct message lookup returned HTTP 500, and other routes weren't tried (see above). SAV-43 checked Meta's current documentation and prepared a probe for the untested routes; its live results are pending (see the follow-up section below).
2. **`unsupported_type` is undocumented.** Meta sends it but doesn't describe it, so its shape can change or disappear without notice.
3. **Link lifetime:** the MP4 and JPEG links worked minutes after the save. Their lifetime is unknown; download right away (as in 0002).
4. **New users:** not tested with an account that never chatted with the bot, nor outside development mode.

## Proposal

Use this as a **second, optional capture path** next to the DM share, not as a replacement. Muhammed decides.

- **Why:** it's the zero-effort path the design hoped for. Better still, it delivers the reel's **video file**, which DM shares don't (0002, consequence 1). It's an official webhook and an official CDN link, so it is not scraping.
- **What it can't do:** no caption, no link back to the original reel, no collection name. The Graph API calls we tried didn't fill these in, but that check was inconclusive (see above and open point 1). A reel saved this way has to be understood from the video alone (Gemini Decision 1 + speech-to-text), and the confirmation DM can't link to the original post. When the bot isn't confident, it asks the user in the chat, as §1 "Ask when unsure" already says.
- **How it could work:** the adapter (SAV-11) maps `unsupported_type` with an MP4 link to a `CaptureEvent` with `media_type="reel"`, `media_url` = the MP4, no caption and no `post_url`. The pipeline downloads the video at once. Users are told: "Create a collection, switch on Collaborative, add @savedagent2026. Everything you save there is indexed." One shared collection per user is enough, because the collection name doesn't arrive anyway.
- **A combination worth testing later:** for a reel, a DM share gives the caption and page link, and the collection gives the video. If a user does both, the two could be matched on timing, but there's no shared id, so this is best-effort only.
- **Before relying on it:** re-test open point 4 with a second tester, and settle open point 1. Put it behind a setting, so it can be switched off if Meta changes `unsupported_type`. Keep the DM share as the documented main path for App Review.

## Follow-up: the caption of a collection-saved reel (SAV-43)

In the Instagram retest on 26–27 Nov 2026, 3 of 4 reels saved into the shared collection arrived without a caption, so a place named only in the caption (for example its district) got no location. SAV-43 asks whether any official route returns that caption. This section keeps **documentation evidence** (what Meta's pages say) apart from **routes actually tested** (what our app and token returned). A route that was not tested is not ruled out.

### What Meta's documentation says (read 28 Nov 2026)

Pages are on `developers.facebook.com`. The latest Graph API version is v27.0 (4 Nov 2026); v21.0 is the oldest one still available.

| Route | Documented | Permissions and token | Page |
|---|---|---|---|
| Webhook attachment | Instagram's pages list `share` (deprecated after Feb 2026), `ig_post`, `ig_reel`, `reel`, `story_mention`, `ig_story` and media types. **`unsupported_type` is not documented**, and no page mentions saves into a collection. Messenger documents a `fallback` attachment "for unsupported shares", with `url` and `title`; Instagram sent `unsupported_type` with only `url`. "Only the URL for the shared media or post is included in the notification." | — | `/documentation/instagram-platform/webhooks/examples`, `/documentation/business-messaging/instagram-messaging/webhooks`, `/docs/messenger-platform/reference/webhook-events/messages` |
| Post-share change (27 Oct / 3 Nov 2025) | Adds `ig_post` with `ig_post_media_id`, `title` (the caption) and `url`. Covers post shares only; nothing about reels or collections. | — | `/documentation/instagram-platform/webhooks/new`, Instagram Platform changelog |
| Conversations and messages | `GET /{conversation-id}?fields=messages{…}` and `GET /{message-id}`. Message fields: `id`, `created_time`, `from`, `to`, `message`, `attachments{id,name,file_url,image_data,video_data,generic_template}`, `shares{id,name,description,type,url,template}` ("you need to request the sub-fields also"), `story`, `reactions`, `is_unsupported` ("Only returned when `true`; a message contains unsupported content"). The message id comes from "the conversation endpoint or Webhooks". Only the 20 most recent messages can be read. **Limitation: "Only the image or video URL for a share will be included in the data returned in a call to the API or in the webhooks notification."** | Facebook Login: Page token, `instagram_basic`, `instagram_manage_messages`, `pages_manage_metadata`, `pages_messaging`. Instagram Login (`graph.instagram.com`): Instagram User token, `instagram_business_basic`, `instagram_business_manage_messages`. Advanced Access (App Review) to serve accounts the app doesn't manage. | `/docs/graph-api/reference/message`, `/documentation/instagram-platform/instagram-api-with-instagram-login/conversations-api` |
| IG Media by id | `GET /{ig-media-id}`: "This API returns only data for media owned by Instagram professional accounts. It can not be used to get data for media owned by personal Instagram accounts." The `caption` row ends with "Available for Instagram API with Facebook Login only." (the page doesn't make clear whether this covers the whole field or only its `@` rule). `owner` only when the app user created the media. | Unified login: `instagram_basic`. Instagram Login: `instagram_business_basic`. Facebook Login: `instagram_basic`, `pages_read_engagement`. | `/docs/instagram-platform/reference/instagram-media` |
| Business Discovery | Another Business or Creator account's media, captions included, by that account's **username**. | Facebook Login only: `instagram_basic`, `instagram_manage_insights`, `pages_read_engagement`. | `/docs/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery` |
| oEmbed | Takes a post or reel **URL**. Returns `html`, `provider_name`, `provider_url`, `type`, `version`, `width`; `author_name`, `author_url` and thumbnails were removed on 3 Nov 2025. "**only** meant to be used for embedding"; deriving information "for analytics purposes" is "strictly prohibited". | Meta oEmbed Read (App Review, Business Verification); no token needed since 15 May 2026. | `/docs/instagram-platform/oembed`, `/docs/features-reference/oembed-read` |
| Collaborative Media API (22 Apr 2026) | Media "where your app user is an accepted collaborator", meaning co-authored posts. **Not collaborative collections.** | `instagram_basic` | Instagram Platform changelog |
| Saved collections | No endpoint for a user's saved posts or collections is documented. | — | — |

### Already tested (not repeated)

| Route | Where | Result |
|---|---|---|
| Message by the webhook `mid`, v27.0, v25.0, v24.0 | this record; 0013 A3–A5 | HTTP 500, code 1, every time |
| Conversation listing with `shares{…}` and `attachments{…}` sub-fields | this record; 0013 A2 | collection saves and DM shares alike: `is_unsupported: true`, no shares, no attachments |
| IG Media by `reel_video_id` / `ig_post_media_id` (DM shares) | 0013 A6–A7 | bot-owned reel: 200 (that reel had no caption); third-party reels and photos: 400, code 100, subcode 33 |
| `graph.instagram.com` with the Unified-login token | 0013 B0 | 401, code 190 (wrong token type; route untested with a valid token) |

### Routes the probe tests

The probe is `scripts/spikes/collection_caption_probe.py` (how to run it: `scripts/spikes/README.md`). It is safe by default, sends at most 30 read-only `GET`s with a token typed at a hidden prompt, and prints only statuses, error codes, field names and string lengths. Samples: **C1** a third-party reel with a caption saved into the shared collection; **S1** the same reel sent with the Send button (gives the reference caption and `reel_video_id`); **C3** (optional) a reel the bot owns, with a caption, saved into the collection.

| Step | Request (Graph API, `{…}` filled in by the probe) | Why | Expected from the documentation |
|---|---|---|---|
| W1 | none: compares the webhook files | Is the MP4 link's `asset_id` the reel's media id? For photos it equals `ig_post_media_id` (record 0002) | Not documented; likely yes |
| M1 | `/{bot_ig_id}/conversations?platform=instagram&user_id={sender_igsid}&fields=id,updated_time` | find the chat | 200 |
| M2 | `/{conversation_id}?fields=messages.limit(20){id,created_time,from,is_unsupported,attachments{…},shares{…}}` | find the save's **Graph** message id (the webhook `mid` is encoded differently, 0013 point 4). Evidence is read only from the attributed message (row `M2m`), never from the whole chat | 200; the save `is_unsupported: true` with no shares |
| M3 | `/{graph_message_id}?fields=id,created_time,is_unsupported,message,attachments{…},shares{…},story` on v27.0 and v21.0 | message by its Graph id: never tried | the same as M2, or at most a video URL ("only the image or video URL for a share") |
| M4, M5 | `/{graph_message_id}/attachments`, `/{graph_message_id}/shares` on v27.0 | the message's edges | empty or a video URL; no caption |
| G1 | `/{asset_id}?fields=id` on v27.0 and v21.0 | can the token read the media object at all? | C1: 400, 100/33 as in 0013; C3: 200 |
| G2 | `/{asset_id}?fields=id,caption,media_type,media_product_type,permalink,shortcode,username,timestamp` on v27.0 and v21.0 | does it return the caption? | C1: 400; C3: 200, with `caption` only if this token type may read it |
| optional | the same steps with `--host instagram` | Instagram Login, with a new Instagram-Login token | Needs Muhammed's approval for a new token; same documented share limitation |

Not in the probe, with reasons: **oEmbed** (no caption field, needs the reel URL that collection saves don't carry, and its terms allow embedding only); **Business Discovery** (needs the creator's username, which the save doesn't carry, plus scopes the token lacks); **the reel's page** (scraping, `AGENTS.md` §6); **the webhook `mid` lookup** (already 500 three times).

**Attribution.** A collection sample is tied to a Graph message only when exactly one message from the tester (`from.id` = the webhook's `sender.id`) was created within 10 s of its webhook, and that message is within 10 s of no other recording, the Send share included. The bot's own messages never count. Otherwise M3–M5 are skipped and the sample is reported as **inconclusive**, not as "no caption". This keeps the Send share's caption from being counted as the collection save's, so the recordings are made at least 30 s apart.

The answer is decided like this: **possible** if any step returns the S1 caption for C1; **possible with conditions** if only C3 (media the bot can read) or only a token or permission we don't have yet returns it; **not possible in the tested setup** otherwise. The last answer is scoped to this app, token, permissions and versions; it does not show that every official route is impossible.

### Live results

**Pending.** Muhammed and Claude run the probe outside the worktrees on a real collection save and post the anonymized table on SAV-43. This section is filled in from that table.

### Alternatives if no route returns the caption (Muhammed decides)

| | What | For | Against |
|---|---|---|---|
| (a) | Read on-screen text more often for collection saves: send collection-saved reels with no place area to the multimodal escalation (we have the MP4) | No extra step for the user; works for every collection save; uses a path that already exists | Costs one escalation call per such reel (the rate needs measuring); finds the area only when it is shown or said in the video, not when it is only in the caption; widens the "no OCR" decision's escalation use, so it needs Muhammed's approval and a threshold in config |
| (b) | Tell users to use the Send button when the caption matters | No cost, no code beyond onboarding text; the Send share brings the full caption (record 0002) | Users must judge which reels need it; the one-tap path stays caption-less; Send brings no video file (0013), so those reels lose the video instead |
| (d) | The bot asks once in chat when a place has no area ("Which area is White Pizza in?") | Exact answer from the user; cheap; fits "ask when unsure" (SAV-22 §3); the answer can be stored as the item's area | One question per such save; users may ignore it; needs a reply-handling flow for the answer |

They combine: for example (d) as the fallback after (a) fails, with (b) as an onboarding tip. A recommendation follows the live results.
