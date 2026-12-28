# AGENTS.md

For any coding agent and for people. What the app is: [README.md](README.md). Before any UI change: [DESIGN.md](DESIGN.md).

## The owner's goals, in this order

1. **Speed**: every tap answers in the same frame (optimistic UI), a page never waits for its data when it opens
   (`lib/state/data.svelte.ts` loads it with the app), heavy screens are lazy chunks, lists read each fact once.
2. **Beauty, never at speed's cost**: as good as the best iOS apps; no visible seams, jumps or mismatched colours.
   Design goes to the best model by contest (so far Fable); one screen per PR, checked on a phone in both themes.
3. **A simple repository**: no bloat, no speculative layers, delete before adding.

**A push to `main` deploys production**: work on a branch, open a PR, merge once CI is green; never push to `main` directly.

## Run and check

```bash
cd web && npm ci && npm run build          # fails if a bundle uses regex lookbehind (old iOS)
cd server && python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements-dev.txt
.venv/bin/python tools/qa.py --port 8790   # a seeded server; prints a signed link per made-up person
# the full suites run in CI on every PR; locally run only the file you touched:
cd server && .venv/bin/python -m pytest -q -n auto tests   # ~5 min on 4 cores; one file ~1 min (schema built per process)
cd web && npm run check && npm test                        # svelte-check 0 errors, 0 warnings; vitest + design ratchet
git config core.hooksPath .githooks                        # once per clone: English only outside UI strings and server/kbtu/texts/ (\u escapes in tests)
```

Check a screen through a `qa.py` link at 375 and 320 px, both themes, in a **visible** tab (hidden tabs freeze
animations and `requestAnimationFrame`). The Android and iPhone apps build only in their GitHub workflows.

## Gotchas

- `web/src/lib/i18n/{ru,kk,en}.ts` are ~70k tokens each: never read them whole. Add a string from `web/` with
  `node tools/i18n.mjs add <key> --ru "…" --kk "…" --en "…"` (`--staff` for Admin/Studio-only words, read with `sw()`; `--club` for a club's recruitment `cast.*` and memo
  `memo.*` words, read with `cw()`).
- API routes live in `server/kbtu/routes/<area>.py` (`app.py` keeps the setup and re-exports the shared dependencies: who is calling in `deps.py`, each area's gate in `guards.py`); find one
  without reading them: `python3 server/tools/routes.py <text>`.
- Today's tables: `server/kbtu/schema.current.sql` (generated). Never edit `schema.sql`: append to `MIGRATIONS` in
  `migrations.py` (one transaction), then run `server/tools/schema_dump.py`. SQLite can't alter a CHECK, and a table
  rebuild with foreign keys on cascades deletes into children: prefer a new table or column. A column the image in
  production still writes is dropped a release after the last use, so a rollback keeps working.
- **A rollback stops at #1389.** An older image takes an 18+ guest's age for a check-in, and one from before #1378 that
  starts on a restored copy marks called-off deletions as done without reading them: the account is then deleted. Restore a
  copy only under #1378 or newer. Once clubs have written in the Forum (`admin forum clubs on`), an image without
  `fchannel_club.py` shows each such post under its writer's name: no rollback past it.
- A new nightly cleanup goes in `logic/daily.py::stats_day`. A per-day cap counts the table's own rows in the last
  86400 s inside `db.tx` and raises `ApiError("rate_limited", ...)`.
- A client's build: `BRAND=<id> npm run build` reads `web/brands/<id>/brand.json` (name, mark, accent; `lib/brand.ts`);
  no `BRAND` is KBTU's build. Areas the server switched off (`ENABLE_*=0`) arrive as `/api/me` `off`: gate a tab or row
  with `areaOn()` (`lib/state/session.svelte.ts`). The `brand` workflow builds Unorta and uploads its screens.
- Svelte: runes only; `@keyframes` are scoped per component. Run a changed component through the Svelte MCP's
  `svelte-autofixer` until it reports nothing.
- Looks the owner approved are listed in `web/e2e/approved-looks.md`: a PR that changes or deletes a listed file fails CI without a line `Owner asked: <his words> (<date>)` in its description; new pictures are free.
- Deliberate shortcuts are marked `# ponytail:` / `// ponytail:` with their ceiling and upgrade path. Comments state
  their rule; never cite a document outside this repo.

## Hard rules no test checks

- **Personal data** never in the repo, logs or screenshots. One consent version for everyone (`CONSENT` in
  `logic/account/consents.py`). A new data category: the policy says so first, and the feature asks its own consent inside
  itself (like `appeals.ASK_CONSENT`), never a suffix on the version. No feature switch changes the policy or consent.
- **The bot** sends templates with a button into the app, never a user's words; the exceptions are in
  `server/kbtu/BOT_WORDS.md`: read it before touching the bot, outbox, forum channel or video-reply code.
- **Bot texts**: open with an emoji, a few lines; a new or changed one, above all a broadcast, goes to the owner as a
  preview (`admin broadcast ... @who` or a screenshot) for his yes first.
- **One interface for everyone**: staff get only the extra Admin sheet; every staff/moderation control lives there.
  Destructive staff actions confirm first and can be undone. (Club people in Studio are not staff.)
- **One Back**: Telegram's BackButton (outside Telegram, our Back pill) is the only way out, overlays included; a
  photo viewer also closes by swiping down. No back links, arrows or close buttons of our own.
- **Security review**: money, check-in, anonymity or personal data get an adversarial second-agent review before shipping.
