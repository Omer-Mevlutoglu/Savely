# Savely signup and Instagram linking: implementation plan

> **Status:** draft for review. Nothing here is approved yet. Decision record 0021 has to be approved by the project owner (Muhammed) before any application code is written.

## What changed from the previous draft

1. **Two confirmations, one on each side.** The bot now asks for confirmation in Instagram, showing the masked email. The website still asks for confirmation, showing the detected Instagram handle. With the website check alone, an attacker could verify their own email, send their pairing code to a victim ("send `LINK 7KQ2…` to Savely"), and then approve the victim's handle in the attacker's own browser. That would attach the attacker's email to the victim's Instagram account, including an existing user's saves. Each confirmation stops one direction of attack (Phase 2).
2. **This environment's setup.** The old paths (`/workspace/Savely`, `/workspace/SavedAgents-worktrees/…`) and the existing local `feat/authentication` branch don't exist here. Work happens in the fork (`Omer-Mevlutoglu/Savely`, cloned at `/home/user/savely`):
   - `origin` is the fork and `upstream` is `muhammederbay10/Savely`.
   - Branches start from `upstream/main`.
   - This container is temporary, so work that must survive is pushed to the fork, after Omer approves each push.
   - PRs to Muhammed's repo need Muhammed's approval (Phase 1).
3. **Named settings.** The gate is switched by a setting (`SIGNUP_GATE_ENABLED`). Every limit and expiry lives in a new `AuthSettings`, following the repository's "no magic values" rule.
4. **Auth provider code has a boundary.** Calls to the auth provider live in one module (`app/auth/`) behind an interface, with a fake for tests, like `app/models/`.
5. **Pairing work runs in a worker.** Handle lookup, confirmations and replies run as arq jobs, never in the webhook's response path.
6. **New open decisions:** how the website is served, where the email is stored, and pairing-code length and limits.

## The flow

**First DM → generic Savely signup link → verify email on the website → website shows a pairing code → user sends `LINK <code>` to the bot → bot asks "Link this Instagram account to j\*\*\*@g\*\*\*.com?" and the user taps Yes → website shows "You're linking @handle" and the user taps Link this account → bot replies "Your account is linked".**

## Phase 1: Prepare the branches and get approval

1. Work in the fork at `/home/user/savely`. Read `AGENTS.md`, `docs/ARCHITECTURE.md` and `docs/development.md`. Before choosing a base commit, run `git fetch upstream main` and check for uncommitted changes.
2. Get the three real SAV ticket numbers. Use one branch and one worktree per ticket, all in `/home/user/SavedAgents-worktrees/` (next to the repository, as `AGENTS.md` §2 asks). Replace `<n>` with each ticket's number.

   | Ticket | Branch | Scope |
   | ------ | ------ | ----- |
   | 1 | `sav-<n>-instagram-signup-gate` | Webhook gate, fixed signup replies, receiving `LINK <code>`, the Instagram-side confirmation |
   | 2 | `sav-<n>-web-email-signup` | Website, email verification, pairing codes, the website-side confirmation, the final link |
   | 3 | `sav-<n>-auth-recovery` | Existing users, recovery, deletion across Savely and the auth provider |

   ```bash
   git -C /home/user/savely fetch upstream main
   ticket_branch="sav-<n>-instagram-signup-gate"
   git -C /home/user/savely worktree add -b "$ticket_branch" \
     "/home/user/SavedAgents-worktrees/$ticket_branch" upstream/main
   ```

   - Give each worktree its own virtual environment and Compose project name. Never copy `.env` into a worktree.
   - Ticket 2 builds on ticket 1, and ticket 3 on both. When a ticket needs an unmerged commit from an earlier ticket, record the exact base SHA in the handoff.
   - For combined local testing, create an integration branch `sav-auth-integration`. It stays local, or is pushed to the fork only. It never becomes a PR.
3. **Approvals:**
   - Pushing a branch to the fork needs Omer's approval in chat, each time.
   - Opening a PR to `muhammederbay10/Savely` needs Muhammed's approval, after review. Only Muhammed merges.
   - The architecture, the auth provider and any new dependency need Muhammed's approval before coding.
   - Staging deployment and production rollout each need their own approval.
4. Write decision record **0021** for Muhammed's approval. Check that number 0021 is still free on the fetched `upstream/main`. Cover:
   - why Savely needs an email identity: web sign-in, account recovery, future platforms, and verified signup;
   - the new web surface;
   - the linking flow with both confirmations;
   - the existing-user exception;
   - deletion, including the provider account;
   - the copy-and-paste trade-off of a typed code;
   - the alternatives considered: a signup link carrying a token, and a quick-reply-only confirmation.
5. Propose, and record in 0021:
   - **Auth provider:** email one-time codes, Python-side session checks, separate test and staging credentials, user deletion, and session revocation. Prefer calling its REST API with `httpx`, which is already a dependency, over adding its SDK.
   - **How the website is served:** recommended as server-rendered pages from the existing FastAPI app, under a new router. Any template library is a new dependency and needs approval.
   - **Staging HTTPS subdomain:** it hosts signup and the privacy policy.
   - **Staging Meta app or bot account:** separate, so staging webhooks don't take messages from development.
   - **Language of the fixed replies:** per-language templates like `app/agent/replies/templates.py`, or English only for v1.
   - **Pairing-code length, expiry and rate limits** (see Phase 3).
   - **What happens if Meta can't supply the Instagram handle** (see Phase 3).
   - **What is stored:** the provider's stable account ID and the email, or the ID only, with the email fetched from the provider when needed.

## Phase 2: How proof moves between the website and Instagram

1. **The signup link is the same public URL for every sender.** It contains no sender ID or token, and opening it changes nothing. Link previews and email scanners can't consume it or leak anything.
2. **Two separate codes:**
   - The **email code** is sent by the provider to the inbox and entered on the website.
   - The **pairing code** is created by Savely for a verified browser session, shown on the website, and sent by the user to the bot as `LINK <code>`.
3. **Two confirmations, both required:**
   - **In Instagram:** after a valid `LINK <code>`, the bot replies "Link this Instagram account to j\*\*\*@g\*\*\*.com? Only continue if this is your email. If someone asked you to send this code, tap No." It offers **Yes, link** and **No** quick replies, each with a payload unique to this pairing request. Meta has delivered this kind of quick-reply tap in a live test.
   - **On the website:** the browser session that created the code shows "You're linking @handle", using the handle of the sender that Savely actually detected. It offers **Link this account** and **Cancel**.
   - The link is created only when both confirmations hold, in either order. Either side can cancel.
4. **Why both are needed:**

   | Attack | Stopped by |
   | ------ | ---------- |
   | Someone forwards the generic link | Nothing to stop: the link carries no code and no account |
   | An attacker gets the victim's pairing code and sends it from the attacker's own Instagram | The victim's website shows the attacker's handle, and the victim cancels |
   | An attacker gets the victim to send the attacker's code from the victim's Instagram | The victim's Instagram shows the attacker's masked email, and the victim taps No |
   | Repeated, duplicate or late taps or clicks | The single-use request, its expiry and the uniqueness constraints (Phase 4) |

## Phase 3: Ticket 1. Gate Instagram ingestion and receive the pairing code

1. **Gate position:** after the signature check and parsing, and before `ingestion.resolve_user` in `app/api/webhooks.py` (`_ingest`). Linked senders and explicitly grandfathered senders keep their normal chat, save and deletion routes. Check the sender's Instagram-scoped ID in the context of the configured bot and Meta app. The gate is controlled by `SIGNUP_GATE_ENABLED`, off by default.
2. **An unlinked sender:**
   - Keep only the short-lived Redis state needed to deduplicate by message ID, rate-limit reminders and queue the reply. Give it a short expiry and no message content.
   - Queue the reply as an arq job carrying an opaque reference. Answer 200 once that is recorded. Follow the existing retry contract: if Postgres or Redis fails, answer 500 so that Meta retries.
   - Store no message bodies, captions, media links, chat receipts or indexing payloads. Create no Savely user, save, chat job or indexing job.
3. **The replies** are fixed text with no model call, sent by the existing `InstagramMessenger` within the existing reply-window checks:
   - the signup invitation, with the generic link;
   - for a shared reel or post, "resend it after signup";
   - for a save into a collaborative collection, "save it again after signup";
   - a rate-limited reminder for repeated DMs.
4. **`LINK <code>`:**
   - It is recognized before normal routing, from both unlinked and linked senders.
   - Compare the code's digest with the current pairing requests.
   - The first valid claim records the sender's Instagram ID and bot context from the signed webhook, atomically.
   - A duplicate delivery of the same message changes nothing. A second sender can't replace a successful claim.
   - The text never enters chat routing, ingestion state, `conversation_msg` or logs.
   - **A linked sender:**
     - If the sender is grandfathered and has no email, the claim adds an email to their existing account. The Instagram confirmation is mandatory here, because their saves are at stake.
     - If the sender already has an email, reply that the account is already linked, and point to recovery (Phase 5).
5. **Rate limits on claims:** per sender and overall, so guessing codes is impractical. Proposed values (to confirm in 0021):
   - codes of 8 characters from an unambiguous alphabet, about 40 bits;
   - a 10-minute expiry;
   - at most 5 wrong codes per sender per hour.
6. **After a claim**, a worker job:
   - looks up the sender's handle through Meta's official API;
   - sends the Instagram confirmation with the masked email.

   The Instagram-scoped ID is the identity and the uniqueness key. The handle is only for display. If no trustworthy handle comes back, the website shows a retry or restart state, and the final link stays unavailable until a lookup succeeds.
7. **The Instagram confirmation:** a tap is valid only from the same sender, with the request's own payload, before the request expires. A **No** cancels the request. Other fixed replies cover expired, invalid and already-used codes. If the 24-hour window has closed, a new DM opens a fresh window and the user starts again.
8. **Tests** use signed local webhooks and a fake Instagram client. They cover:
   - unknown, linked and grandfathered senders;
   - reels and collection saves from unlinked senders;
   - duplicate deliveries and reminder throttling;
   - concurrent claims and guessing limits;
   - taps from the wrong sender, late taps and repeated taps;
   - that nothing about an unlinked sender is stored beyond the short-lived state.

## Phase 4: Ticket 2. Website signup and the final link

1. **Signup and sign-in page:** entering an email asks the provider to send a code, and a valid code creates a verified session. Use the provider's expiry, resend cooldown and attempt limits. Keep the user in the same flow when an email fails to arrive or a code expires.
2. **Sessions:**
   - Check the session in Python on the server.
   - The web identity is the provider's stable account ID.
   - Use secure, HTTP-only, SameSite cookies and CSRF protection for every state-changing action.
   - Set `Referrer-Policy: no-referrer` on the signup and linking pages.
3. **Pairing requests:**
   - A verified session creates a short-lived pairing request with a random, single-use code. Store only the code's digest.
   - Bind the request to the account ID and the browser session.
   - Rate-limit how many codes are issued. A new code cancels the previous request.
4. **The code page** shows the code, exactly what to send ("LINK 7KQ2-M9XD"), an **Open Instagram chat** button and instructions for returning to the chat manually. The code never appears in URLs, the chat link, analytics, logs or referrers.
5. **The handle page:** once the code has been claimed and the handle found, the same browser session shows "You're linking @handle" with **Link this account** and **Cancel**. Opening or refreshing a page approves nothing. An unexpected handle → Cancel → a new code.
6. **Finalizing**, in one database transaction:
   - Lock and recheck the request: not expired, owned by this session, claimed, the handle confirmed, and the Instagram confirmation tapped.
   - Create the Savely user, or reuse the grandfathered user. Record the link and mark the request complete.
   - The database enforces one web identity per Savely user and one Savely user per Instagram account.
   - Retrying after an uncertain response returns the recorded outcome and creates no duplicates.
7. **After the commit:**
   - The website shows success.
   - The bot sends "Your account is linked" if the reply window allows.
   - The gate lets the sender's new DMs, saves and questions through.
   - The pairing and confirmation endpoints call no model.
8. **Tests** use a fake auth provider. They cover:
   - wrong, expired and repeated email codes;
   - missing or wrong sessions, and CSRF;
   - the correct handle, and failure to look up a handle;
   - Cancel and restart;
   - a No in Instagram;
   - concurrent finalization;
   - an already-linked Instagram account or email;
   - each attack in the Phase 2 table.

## Phase 5: Ticket 3. Existing users, recovery and deletion

1. **Existing users:** confirm with Muhammed which test accounts are grandfathered. Mark them with a reviewed, repeatable migration that keeps their user IDs, Instagram links, saves and access. Email stays optional for them. Adding an email later goes through the same flow (both confirmations) and keeps the same user and saves.
2. **Recovery:**
   - An expired or cancelled pairing never blocks a new attempt.
   - Fixed messages cover:
     - wrong or expired codes;
     - an expired browser session;
     - a used code;
     - an email or Instagram account that is already linked elsewhere;
     - a closed reply window.
   - For a conflict, point the user to sign in to the existing account or to the approved recovery route. Moving an account to a different email or Instagram account requires verifying both identities.
3. **Deletion:** extend `UserDataEraser` (`app/db/deletion.py`, built in `app.agent.worker.build_toolbox`) to remove:
   - the web identity and email;
   - pairing requests and code digests;
   - reminder counters.

   Also revoke web sessions and delete the provider account. Provider deletion survives temporary failures: keep only the minimum needed to retry it, and report full completion only once it succeeds. "Delete my data" from the DM keeps working the same way. Deletion from the website is out of scope for v1.
4. **Cleanup:** decide how expired pairing requests and abandoned signups are removed, locally and at the provider. Codes, tokens, emails, Instagram IDs and message bodies never appear in operational logs. Use only non-sensitive status values or correlation IDs.
5. **Tests:**
   - access for grandfathered users;
   - optional email pairing, with saves kept;
   - conflict recovery and expiry cleanup;
   - full deletion, including a provider outage followed by a successful retry.

## Phase 6: Validate everything and hand off

1. **Combined checks:** combine the three tickets on `sav-auth-integration`. Run the suite against real local Postgres and Redis, with fake email and Instagram services:
   - `ruff format --check .`
   - `ruff check .`
   - `mypy app`
   - `pytest`, with the repository's service-backed test settings

   Check both a fresh database and an upgrade of a database with existing test data.
2. **End-to-end cases before asking for staging approval:**
   - An unlinked sender gets a signup invitation, and no user, save or chat job is created.
   - Opening or previewing the generic link changes nothing.
   - Each attack in the Phase 2 table is stopped at the expected confirmation.
   - Bad signatures, repeated webhooks and codes, wrong browser sessions, competing claims and duplicate confirmations leave links consistent.
   - The browser that started the pairing sees the right handle and links it. A test save and a question then work.
   - Existing test users keep their saves. Deletion works before and after they add an email, and removes the provider account and any leftover signup state.
3. **Staging test** (after staging approval), with the staging bot and a fresh personal Instagram account with no Meta app role:
   - the first reply arrives with no manual acceptance of a message request;
   - the test email code arrives;
   - the pairing code is received in the DM;
   - both confirmations work;
   - a save, a question, and deletion all work;
   - the return-to-chat shortcut works on iOS and Android, and so does the manual way back.

   Separately, link an existing staging account and check that its saves survive.
4. **Handoff:** for each branch, report:
   - the base SHA, the head SHA and the worktree path;
   - migration notes and test results;
   - decision record 0021;
   - the new settings (`AuthSettings`, `.env.example`, `docs/development.md`);
   - the `docs/ARCHITECTURE.md` changes: a signup and linking section and the new tables in §4;
   - operator instructions.

   Push to the fork only after Omer approves. Open PRs to `muhammederbay10/Savely` only after Muhammed approves.
5. **Before production:**
   - Agree on the staging and rollback procedure.
   - Activate only after the existing-user migration and the privacy and deletion checks have passed.
   - Turning `SIGNUP_GATE_ENABLED` off pauses onboarding without breaking accounts that are already linked.
   - Production rollout waits for Muhammed's separate approval.

## Evidence and open decisions

- **Reported results:**
  - At `1bcf115`, 203 targeted local webhook, adapter and messenger tests passed.
  - On 2 December 2026, a fresh personal account with no Meta app role received an automatic reply to its first DM, with no manual acceptance of a message request. The same account's quick-reply tap reached Savely, and Savely matched the button's unique payload. That test ran on `main`.
- **Still to decide:**
  - the auth provider;
  - how the website is served;
  - the staging subdomain and staging Meta setup;
  - the language of the fixed replies;
  - pairing-code length, expiry and limits;
  - whether the email is stored or fetched;
  - the ticket numbers;
  - the list of grandfathered accounts.
- **Starting points in the repository:**
  - `AGENTS.md` and `docs/ARCHITECTURE.md`;
  - `app/api/webhooks.py` (`_ingest`) and `app/adapters/instagram.py` (quick-reply payloads);
  - `app/ingestion/service.py` (`resolve_user`);
  - `app/agent/replies/messenger.py` and `app/agent/replies/templates.py`;
  - `app/db/deletion.py`.
