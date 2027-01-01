# KBTU App

A Telegram Mini App for students of KBTU (Kazakh-British Technical University, Almaty): events and tickets, clubs,
news, friends, the class timetable and a campus map. It runs at [@KBTUappBot](https://t.me/KBTUappBot).
An unofficial student project, not a service of the university.

## Author

Made by Sukhrab Nurmatov (**SOWER**), a KBTU student. Questions, ideas, bugs or just hello:
Telegram [@Sowers](https://t.me/Sowers) · GitHub [@SOWcd](https://github.com/SOWcd) · [sow.kz](https://sow.kz).

## The code is open, running a copy is not

The source is published under the [Business Source License 1.1](LICENSE): **read it, fork it, run it locally
and send pull requests**. Running it for real users (a university, a club, anyone) needs the author's written
permission: write to [@Sowers](https://t.me/Sowers). Each version becomes AGPL-3.0 four years after it is published.
This is "source-available", not open source in the OSI sense. Third-party materials: [NOTICE](NOTICE).

## How it's built

- `web/`: Svelte 5 + Vite + TypeScript, a static build.
- `server/`: Python (FastAPI) with SQLite in WAL mode: the API, the Telegram bot and the background jobs in one process.
  Today's tables are in `server/kbtu/schema.current.sql` (generated from `schema.sql` plus the migrations in
  `server/kbtu/migrations.py`; [AGENTS.md](AGENTS.md) says how to change them).
- One Docker image (`Dockerfile`) serves both.

What the app stores and who sees it: the privacy policy at [kbtu.sow.kz/privacy](https://kbtu.sow.kz/privacy)
(the texts are in `server/kbtu/i18n/legal/`). The app never asks for the KBTU portal password: students type their
name, student ID and year, marked unconfirmed until the KBTU account is confirmed.

## Running it locally

No bot or real accounts needed: `qa.py` seeds a fresh database with made-up students and a club, starts the real
server with the bot off and prints a link per person that opens the app as them.

Node 22, Python 3.14 (as the `Dockerfile`).

```bash
cd web && npm ci && npm run build
cd ../server && python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements-dev.txt
.venv/bin/python tools/qa.py --port 8790
```

Checks: `cd server && .venv/bin/python -m pytest -q -n auto tests`, `cd web && npm run check && npm test`.

## Client bot and public links

The server reads `BOT_USERNAME` (without `@`, default `KBTUappBot`) and `DOMAIN` (HTTPS host, default
`kbtu.sow.kz`). These settings cover bot buttons, shares, calendar and certificate links, Wallet QR codes,
screen pairing and redirects, including the Android tester broadcast's button.

The web build accepts optional `botUsername` and `publicBaseUrl` in `web/brands/<id>/brand.json`:
`"botUsername": "ExampleClientBot", "publicBaseUrl": "https://client.example"`.
`VITE_BOT_USERNAME` and `VITE_PUBLIC_BASE_URL` override those fields at build time, including through Vite's
`.env` files. The base URL is an HTTPS origin, with no path, credentials, query or fragment; a trailing slash
is removed. Missing settings retain KBTU's exact URLs, also for a brand that only changes its appearance.
Public HTML pages use the same settings; the install guide's static QR is regenerated for a different URL.

For example, build with `BRAND=unorta VITE_BOT_USERNAME=ExampleClientBot VITE_PUBLIC_BASE_URL=https://client.example npm run build`
from `web/`, and run the server with `BOT_USERNAME=ExampleClientBot DOMAIN=client.example`.
Docker accepts `BRAND`, `VITE_BOT_USERNAME` and `VITE_PUBLIC_BASE_URL` as build arguments. Match the server
and web settings; changing server environment variables alone cannot change an already built web app.

The native iOS/Android host configuration and store links, KBTU-specific integrations and channel handles,
support contacts, legal copy, documentation examples and historical assets are separate from these settings.

## The assistant's documents

The university's documents never go in the repo. Rebuild: `scp -r docs/ sowcloud:<the kbtu volume>/docs-src`; in the
container `cd /app/server && python -m kbtu.docs build /var/lib/kbtu/docs-src /var/lib/kbtu/docs.db` (scans via tesseract;
`.doc` → `.docx` first), delete `docs-src`; `python -m kbtu.docs audit /var/lib/kbtu/docs.db` must show no `left`; `DOCS=1` turns it on.
Curricula: any file whose path has "RUP" (Latin or Cyrillic) is read as a table, one chunk per semester; the year in its
name, else its folder's, is the intake.
The one source in the repo: `server/kbtu/kbtu-qa/` (salyamq's public Q&A set, MIT, LICENSE and CHANGES beside it),
added by every build; into an existing `docs.db`: `python -m kbtu.admin docs-qa`.

## Free rooms on the map

The timetable scrape never goes in the repo. `python3 -I server/tools/rooms.py <progress.json> rooms.json` (busy hours by
room only), copy it next to the database (`/var/lib/kbtu/rooms.json`) or point `ROOMS_FILE` at it; no file: no "Free now".
`python3 -I server/tools/subjects.py <course-list.json> subjects.json` (names, codes, credits, school only), next to the database or
`SUBJECTS_FILE`; no file: no subjects' cards.

## Instagram stories

Instagram story videos and login-gated posts use a spare account's session with `TIKTOK=1` and `INSTAGRAM_COOKIES`.
Setup, limits, rotation and revocation: [Instagram runbook](INSTAGRAM.md#instagram-stories).

## Clubs' Instagram posts

Clubs' public business or creator posts appear in News through Meta's Graph API with `IG_USER_ID` and `IG_TOKEN`.
Setup, limits, rotation and revocation: [Instagram runbook](INSTAGRAM.md#clubs-instagram-posts).

## Contributing

Ideas and fixes are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Security issues: [SECURITY.md](SECURITY.md).

## Feature switches

- `ENABLE_CREDIT_THANKS=1`: Telegram thanks when the team records or ships a contribution; **off by default** until
  the owner approves the ru/kk/en previews. Groups each person's lines for 15 minutes, up to three named lines and
  a remaining count, under the general app announcements preference and quiet hours. `credit add ... --quiet`
  silences that line's recorded and shipped notices permanently. Earlier lines only get their first shipped notice;
  no history is replayed. The existing name question waits at least a day after a shipped notice (and vice versa).
  One network attempt per batch: a crash or an uncertain Telegram reply can lose a notice, never duplicate it.
- `ENABLE_SPRING_BUILDER=1`: the spring timetable builder API and shared whole-group catalogue; **off by default**.
  No screen or menu yet. Enable only after the policy clause and in-feature consent screen are approved.
  API, import dry run, retention, solver limits and rollback boundary: [Spring builder handoff](docs/spring-builder.md).
- `FORUM=1`: the find-people forum for the app's staff (`founder`: the creator alone).
- `BOARD=1`: the assistant, sign-up questions, the map's flaws for every student; `BOARD=staff`: admins and
  moderators only. Its old in-app forum is off for good.
  Assistant questions and event fills share 30 attempts per student in 24 hours and 1,000 across all students per
  UTC day, reserved before AI calls. The global count lives in `meta` across restarts; failures still count, and
  an exhausted or unreadable allowance blocks calls even when a provider key is billed.
- `BRAND_NAME`, `BRAND_SHORT`: the server's own words for a client's deploy (default `KBTU App` and `KBTU`): bot texts,
  share cards, page titles, the calendar and the wallet pass say `BRAND_NAME`; texts naming the place ("the KBTU
  forum") say `BRAND_SHORT`. The web build's brand is `BRAND` at build time (`web/brands/`).
- `IMPORTANT_NEWS=1`: a club's Head marks a post "Important" till a last day: its followers get one notice from the bot
  and one reminder a day before, until they open it or press "Read"; one a week per club. **Off by default.**
- `NEWS_CHANNEL`: the news channel (default `@KBTUevents`; the old name `EVENTS_CHANNEL` still read).
- `FORUM_CHANNEL=<chat id>`: the forum channel: students post from the app, the bot publishes (`logic/fchannel.py`).
  `FORUM_GROUP`: its discussion group.
- `forum_answers` in `meta`: off unless exactly `on`. After approving `fch_answer` in ru/kk/en, the owner can run
  `python -m kbtu.admin forum-answers on`; `off` cancels pending invitations. Questions or short-list requests in
  ru/kk/en with fewer than two answers from other voices wait two hours and
  expire after 48 hours. Signed team and signed personal-author comments do not count; masks and clubs always do.
  Pending replies, polls, sensitive/distress posts, private answers and completed guarantees stay excluded.
  Up to three recent public participants in request threads with the same tag (topic when untagged) are invited
  (no school or anonymous-comment matching), at most six across
  the forum per rolling day and one per person, shared with hot/reaction notices and pen pal invitations. Existing
  Forum activity settings and the message's off button apply; quiet hours and the broadcast cooldown apply too.
  Telegram only, one attempt, with eligibility checked again at the send slot. The approval flag stays off at deploy.
- `forum_streak` in `meta`: off unless `flame` or `medal` (`python -m kbtu.admin forum-streak flame|medal|off`). A flame
  with the number of days in a row by a name in the Forum and on the profile, from 2 days on: a day counts (Almaty) with
  a signed post or comment still up, one missed day in seven breaks nothing. Masked words count nowhere, not even on
  their writer's own screen. `medal` adds the medal; leaving it drops the levels recorded for it.
- `forum_notices` in `meta`: smart Forum notices (`logic/fchannel_notices.py`), off unless exactly `on`:
  `python -m kbtu.admin forum-notices on|off|stats|dry`. On, a student hears of at most one live post a day and three a
  week, around the hour of their last visit. A request short of answers qualifies without reactions, and an empty
  request wins a points tie; at most 40 readers per post receive its ask invitation. It replaces the hot-post notice,
  the AI also names each new post's topic (as with `FORUM_TAGS`), and a masked author hears of answers,
  reactions and a moderator's decision 1 to 3 minutes later, at random; under their name, at once. Switch it off before going back to an image without it.
- `FORUM_TAGS=1`: topics on forum posts; **off by default** (the feed has no filters). On, the AI's moderation look at a new post also names one of
  six topics (study, campus, events, career, market, life; `ai.POST_TAGS`) in the same answer, and the Forum feed has
  a row of topic chips. Off, the prompt is the plain moderation one and the chips go.
- `FORUM_MC=1`: the students' Minecraft server's place in the Forum (`screens/forum/Smp`); **off by default**. On, a forum post may be a
  build (topic `mc`, with `mc: {x, y, z, world}`): the server writes its first line, `⛏ KBTU SMP · X … Y … Z …`, and the rest is an ordinary
  post (the AI's look, masks, answers, reactions, the Telegram channel). Builds have their own feed (`tag=mc`) and stay out of the whole
  feed, the Forum tab's dot and the "hot" notices. Off, the topic is refused and the app shows no way in.
- `FORUM_PLUS=1`: private answers and the answer guarantee; **off by default**. Private answers stay in the app,
  visible only to the post author and writer. They use the same named and anonymous choices and shared comment
  limits. Private masks have their own names inside each thread. Sending records consent for that private answer.
  The author gets the existing template-only new-comment notification. Deleting the answer or post wipes its words
  immediately; deleting either account erases the private rows.
  Under the author's thread controls, "Sensitive or mental-health topic" disables both guarantee steps.
  After three hours without an answer, up to five recent public same-topic responders can be invited using the existing
  `fch_answer` queue: six invitations across the forum per rolling day, one per person shared with other forum notices,
  existing preferences, quiet hours and broadcast cooldown. Helpers are selected from named public participation
  in the last 30 days. The old `forum_answers` meta switch continues to control its original mode.
  The guarantee applies to posts created with the flag on. At six hours, an unanswered post gets one clearly labelled,
  app-only assistant answer. A durable per-post reservation
  and final eligibility check prevent duplicate answers and discard drafts after a human answer, an edit, a deletion
  or a sensitive mark. Only the public post text goes to the EU provider, and generated drafts pass the forum reply
  check there. If the provider is unavailable or the draft fails the reply check, the app posts localized next steps.
  Sensitive posts, distress posts, polls and expired help requests skip the guarantee. The assistant runs alongside
  the postman with its own database connection. The PR lists the ru/kk/en texts for the owner's review before enabling.
- `TIMETABLE_PHOTO=1`: import timetable pictures; **off by default**. Requires timetable access, an EU provider key and `TIMETABLE_PHOTO_MODEL` set to the deployment's image reader.
  Each bot consent covers only its replied-to picture; an unpaid seat always offers an explicit receipt choice.
  Consent `tt-p2` also covers later pictures selected in the app and can be withdrawn in Settings.
  Reservations precede download and decoding: 12 per person and 3,000 overall in 24 hours, including malformed uploads;
  the shared processing-attempt counter also limits bursts. Each reservation permits one external attempt only.
  Drafts are visible for 24 hours and deleted at the next nightly cleanup; backup copies expire on their own schedule,
  up to 30 days after creation. Withdrawal clears live drafts and cancels pending reads, without changing existing backups.
  Before enabling: the owner must supply and approve the missing policy clauses and approve the bot consent previews; review the phone screenshots,
  pass CI and check recognition with a real Telegram file. The policy files are not changed by the switch.
- `DOCS=1`: the assistant answers from the university's documents (`kbtu/docs.py`, a separate file at `DOCS_DB`, default
  next to the database; built by hand, README). Word search runs locally on the server.
- `TIKTOK=1` enables captionless group replies to TikTok, YouTube Shorts, youtu.be videos under three minutes, and Instagram reels and posts (`kbtu/tiktok.py`). A TikTok slideshow's music follows its photos as an audio reply. A post of photos, or a carousel of photos and videos, goes as one album of its first 10 items: an item that fails is left out, and its files together stay within one 50 MB upload. Instagram stories only with `INSTAGRAM_COOKIES` (below). Tikwm resolves TikTok videos and photo albums. yt-dlp resolves YouTube and Instagram. Videos use the highest compatible H.264/AAC resolution within 50 MB. Each worker caches Telegram file IDs and tries direct HTTPS files up to 20 MB before uploading. Failures are silent. All sources share `CHAT_CAP` per chat per minute and skip bots, stale messages, banned users and the forum discussion group.
- `INSTAGRAM_COOKIES=<path>`: with `TIKTOK=1`, an Instagram story's video (`instagram.com/stories/<user>/<id>`) and
  the posts Instagram keeps behind its login page for anonymous readers, through a spare account's cookies ([Instagram runbook](INSTAGRAM.md#instagram-stories)).
  Unset, or no readable file at the path: story links are ignored as before and nothing is requested. Read at each
  link; never logged.
- `IG_USER_ID` + `IG_TOKEN`: the clubs' Instagram posts in their news through the app's own Instagram account
  (`kbtu/instagram.py`, [Instagram runbook](INSTAGRAM.md#clubs-instagram-posts)). Either unset: off, nothing is requested.
- `CF_ZONE_ID` + `CF_PURGE_TOKEN` (a Cloudflare token with Zone > Cache Purge only): a photo removed from the disk
  (moderation, a deleted account, an avatar or Gallery photo) is purged from Cloudflare's cache too (`media.drop`), as
  `/media/` is cached for a year. Either unset: no purge.
- `REPORTS=1`: clubs' event reports in Studio and the member's own log in their profile (`logic/evreports.py`). Off by default. Separate consent covers attendance marks and comments under section 3 of the privacy policy.
- `LIBRARY=1`: library seats (`logic/library.py`): a QR sticker per table, scan and sit for 3 hours, "nobody here"
  with 10 minutes to answer; Profile → Library, Admin → Library (rooms, tables, the sticker PDF, the big screen
  `/show?lib=<key>`). `LIBRARY=staff`: the app's admins and moderators only (a demo). Off by default. Its own consent
  (`lib1`) under the privacy policy's section 16; sits and reports are kept 7 days.
- `PSYCH=1`: booking KBTU's psychologist in the app (`kbtu/bookings.py`) for every student; unset: the creator alone; `0`: off.
- `EVENT_END=1`: when an event really ended (`logic/evend.py`): at its end time the bot asks 3 random checked-in guests
  "has it ended? [Yes] [Still on]"; 2 yeses set `events.ended_at`, "still on" asks 3 others 30 minutes later, silence
  changes nothing; one ask per person a day. Off by default (the owner previews the text first).
- `ROOMS_FILE`: the map's "Free now", the timetable's busy rooms (`server/tools/rooms.py`, default `rooms.json` next to the database); no file: off.
- `SUBJECTS_FILE`: the subjects' cards, "find people to study it with" (`server/tools/subjects.py` from the portal's course list scrape, default `subjects.json` next to the database; `logic/subjects.py`: a listing is a find-people request on a subject); no file: off.
- `IOS_BUNDLE_ID`: the iPhone app's bundle ID, `kz.sow.kbtu` ([ios/README.md](ios/README.md)); set, Sign in with Apple and its push
  tokens are on (`logic/apple.py`). `APNS_KEY_ID`, `APNS_TEAM_ID`, `APNS_KEY` (the APNs .p8's text, `\n` allowed): push
  through Apple instead of the bot's message for people with the app's notifications on (`kbtu/apns.py`); any empty: the bot alone.
- `VAPID_KEY`: the Android app's Web Push key, a P-256 private key's PEM text (`\n` allowed; `openssl ecparam -name prime256v1
  -genkey -noout | openssl pkcs8 -topk8 -nocrypt`): push through the browser's push service (FCM for Chrome) instead of the
  bot's message for sessions that subscribed (`kbtu/webpush.py`, `/api/me/webpush`); empty: the bot alone. A new key ends
  every subscription made with the old one. In the installed Android app, turn on **Notifications on this device**
  under Profile → Settings → Notifications. Tapping a notification opens its screen. Turning the switch off or
  signing out removes this device's subscription.
- `PLAY_DEMO=<32+ random characters>`: the store reviewers' code (Google Play and the App Store): typed in "Sign in with
  a code" on the sign-in page, or the link `admin play-demo` prints, it opens one made-up student with tickets,
  friends and a Forum that exist only in the reviewer's browser (`android/README.md`); the server gives that account
  nothing real. Unset: a 404 and every demo session ends. Only while a review is due.
- `ANDROID_CERT_SHA256=<AA:BB:...>[,...]`: the Android app's signing certificates for `/.well-known/assetlinks.json`
  (the upload key's and Play's app signing key's); unset: no file, the app shows a browser bar.
- `WALLET_PASS_CERT` + `WALLET_PASS_KEY` + `WALLET_PASS_TYPE_ID` + `APPLE_TEAM_ID`: "Add to Apple Wallet" under My QR
  on an iPhone or a Mac (`kbtu/wallet.py`): one pass per student, their badge QR, which every event's door already
  takes; added once, never updated. The certificate is the Pass Type ID certificate followed by Apple's WWDR G4
  intermediate, both PEM; the key is its unencrypted PEM. Each value is the PEM itself (`\n` escapes are fine), a
  path to it, or its base64. Any one unset, or a key that isn't the certificate's: off (no button, `/wallet/…` is a
  404). The download link is in `/api/me` only (Safari has no session), signed with `TOKEN_KEY` over the badge's
  code: it gives what `/api/me` already gives, and dies with the code (a deleted account) or a ban. Never in the repo.
- `AKO_REMIND=1`: an admissions applicant's interview reminders (`logic/ako.py`, `kbtu/akosend.py`): their page offers
  the bot's link (`/start ako_…`), and the bot writes a day and an hour before. Off (the default): no link and no send
  by any channel. Only after the owner's yes on `admin ako-preview @who`, and once the policy names the chat and the
  e-mails. `AKO_MAIL_FROM` + `SMTP_HOST` (`SMTP_PORT`, 587 by default with required STARTTLS, 465 is implicit TLS;
  `SMTP_USER`, `SMTP_PASSWORD`; credentials require TLS on every port): the
  same reminders and the invite (`.ics`) by e-mail to the address the applicant gave; either unset: no e-mail. Never in
  the repo. WhatsApp is the next channel (the note atop `akosend.py`).
- No switch changes the policy or the consent version.
- `WEB_CONCURRENCY`: uvicorn workers (the app is multi-worker safe).

## Sponsor donations

Settings → Support accepts Telegram Stars and private receipt images/PDFs. `DONATE_PHONE` is the destination's
phone; `DONATE_RECIPIENT` must be its owner's name and initial as printed by Kaspi. Keep both in the deployment's
environment, never in source. Without a full recipient name, every receipt needs the creator's review in
Admin → Donations. Clean Kaspi receipts reuse the event checks, including file/number reuse across both features
and the same one-in-five random audit. Only a recognized Kaspi issuer heading permits automation; other banks,
missing branding and partial readings always wait for the creator. Each upload has its own private image path,
while its original file hash detects reuse across donations and event payments.

The proposed recognition rate is **1 Star = 10 KZT**; medal levels are **any confirmed amount / 5,000 / 20,000 KZT**
(`logic/donations.py`). Receipts must be at most seven days old for automatic confirmation. Images are erased
30 days after the first decision; unresolved uploads expire at 90 days. Corrections recalculate the medal.
Undo restores the earlier decision and retention deadline. The daily limit counts all five submitted receipts,
including ones already decided. Exact totals stay private. Publication of name and tier is separately opt-in and
withdrawable; this also controls whether the medal appears to other people on the profile.

New Stars invoices disclose the linked total, use version `ds1` and can only be paid by the requesting account.
Old invoice links cannot start a new payment.
Already completed legacy payments retain the earlier anonymous handling and Fuel award. They are not backfilled.

Before rollout, the owner confirms the rate, thresholds and recipient configuration, approves the Russian-binding
privacy clause with its Kazakh/English translations in `server/kbtu/i18n/legal/privacy.*.html`, and previews
`BOT.donation_confirmed`, `BOT.donation_rejected` and `STARS_INVOICE` in `server/kbtu/texts/` (`bot_ru.py`, `bot_kk.py`, `bot_en.py`, `bot.py`) in all three languages.
CI must run the server tests, Svelte check, frontend tests and build; phone review remains at 320/375 px in both themes,
including a redacted Kaspi receipt to check issuer recognition. No tests or builds were run locally for this change.
