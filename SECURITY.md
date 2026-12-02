# Security policy

Savely stores what people save on Instagram and answers questions about it. If you find a way to read, change or delete another person's data, or to get into the system, please tell us privately so we can fix it before anyone misuses it.

## How to report

**Please don't open a public issue, pull request or discussion about a vulnerability.**

Report it privately on GitHub: open the repository's **Security** tab and choose **Report a vulnerability**. Only the maintainer can see the report.

If that button isn't available, open an issue that says only that you have a security report and need a private contact. Don't include any details in it.

## What to include

- What the problem is and what an attacker could do with it.
- Steps to reproduce it, with the commit or date you tested.
- Any proof-of-concept code, requests or logs. Remove real people's personal data from them.

## What happens next

- We'll confirm we received your report within 7 days.
- We'll tell you whether we can reproduce it, and keep you updated while we fix it.
- Once a fix is released, we'll credit you in the fix's notes if you'd like that.

## Scope

In scope: the code in this repository and a Savely deployment built from it. For example:
- the Instagram webhook and its signature check;
- the API;
- the indexing and chat workers;
- how saves, transcripts, media and conversations are stored and deleted.

Out of scope:
- Instagram, Meta or the model providers themselves. Report those to the companies that run them.
- Reports that need a stolen device or account.
- Denial-of-service by flooding.
- Missing best-practice headers that have no real impact.

Only the latest code on `main` is supported.

## Please don't

- Access, change or delete data that isn't yours.
- Test against other people's Instagram accounts. Use your own test account.
- Run automated scans that put load on a live deployment.
