# Adversarial review: PR #1304 (`money-fixes`)

**Verdict: Not ready to merge until pushed and CI passes (safe to merge once pushed and CI is green).**

## What was attacked

1. **`sweep_orphans` in `server/kbtu/logic/receipts.py`**:
   - Shared file paths across multiple `files` rows (`files WHERE kind = 'receipt'`, legacy content-addressed rows).
   - Other file kinds in the same `receipts` directory (`receipts/donations/<2 hex>/...` from `donations.py`, non-image files).
   - Restored backups (`offsite.py` / `backups/` preserving older `st_mtime` alongside `kbtu.db`).
   - Slow or concurrent in-flight uploads (`receipt.take` before `add_receipt` commits).
2. **Guest-list path in `_receipt_slot` (`server/kbtu/logic/receipts.py`) + `PaySheet.svelte` / `TicketView.svelte` / `data.svelte.ts` / `bot_dm.py`**:
   - Pure guest-list attendees (`hold_until IS NULL`, no receipt) vs preserved holds (`status = 'hold'`) vs guest-matched holds (`status = 'going'`, `hold_until` preserved, `receipt = 'none'`).
   - Expiry during OCR or while `PaySheet` is open, `sweep_holds` turning an expired hold into `cancelled / hold_expired`, and `paidMeanwhile` when the bot or a concurrent upload completes first.
3. **`review_receipt(..., reject=True)` on a guest-list event**:
   - In-app buyers (before activation or from preserved holds) vs matched guest tickets (`guests._ticket`), door check-in (`doorscan.py`, `roll.py`), and re-import via `guests._place`.
4. **Replaying the same file & known red check (`server/tests/test_receipt_auto.py::test_own_replaced_file_is_not_clean_with_a_new_ocr_number`)**:
   - Byte-identical retry on the current unreviewed receipt (`add_receipt`), re-uploading an earlier replaced file, replaying a rejected file on a new seat, and replaying across events/users.
5. **Remaining PR #1304 surface**:
   - `bookings.py` (`forget`, `_claim`, `book`, `sweep`, `CancelledError`, concurrent `tg_id` account move).
   - `guests.py` (`_surnames`, `_proves_surname`, `_ticket`, `_place`, `claim_username` with recycled handles).
   - `checkin.py::badge` + `roll.py::came`, `evlife.py::update_event` (paid -> free), `chores.py` (`sweep_holds`), `bot.py` / `bot_dm.py` (lock retries, `bot_receipt` replay).
   - Failed picture check `e2e (--project=snap-dark --project=snap-light --shard=5/6)` (`person-friend.png`).

## What broke (and fixes applied in worktree)

1. **`_receipt_slot` returned `403 guest_list` instead of `409 closed` for in-app payment seats on guest-list events (`server/kbtu/logic/receipts.py`)**:
   - When an in-app payment seat on a `guest_list = 1` event expired (`hold_until < now`, or `sweep_holds` marked it `cancelled / hold_expired`), had its event closed/cancelled, or already received a reviewed/`spot` receipt (e.g. via the bot), `_receipt_slot` cleared `r` to `None` and hit `if guest and not r: raise ApiError("guest_list")`.
   - That broke `data.svelte.ts::paidMeanwhile` (which only recovers on `unavailable` or `closed`) and caused `PaySheet.svelte` to show `common.error` instead of `pay.expired` ("Time is up").
   - **Fix**: Track `had_slot` (active `hold`, `hold_until is not None`, a receipt on the current seat, or `cancelled` with `cancel_reason IN ('hold_expired', 'receipt_rejected')`) and only raise `guest_list` when `not had_slot`; otherwise raise `closed`. Added regression test `test_guest_list_payment_slot_expiry_and_receipt_reject` in `server/tests/test_guest_list_studio.py`.
2. **`PaySheet.svelte` deadline timer skipped `uploadOnly` guest tickets**:
   - For a matched guest-list ticket keeping an in-flight `holdUntil` (`uploadOnly`), the deadline `setTimeout` only ran when `e?.my?.status === 'hold'`, so the UI notice stayed `warning` instead of updating to `pay.expired` and rechecking at `holdUntil + 1`.
   - **Fix**: Include `uploadOnly` in the `$effect` guard in `web/src/screens/sheets/PaySheet.svelte`.
3. **Known red check (`tests/test_receipt_auto.py::test_own_replaced_file_is_not_clean_with_a_new_ocr_number`)**:
   - **Decision**: Keep the new `add_receipt` behavior (returning the first receipt on a byte-identical re-upload of the current unreviewed receipt) and fix the test.
   - **Reason**: For the student, a flaky-network retry or accidental re-selection of the same file must not consume one of the 3 `RECEIPT_TRIES` replacements or falsely stamp `resent`. For the organizer, keeping the first receipt avoids bogus `resent` flags, redundant `receipt_replaced` rows, and overwriting a specific warning (like `amount_short`) with `partial,resent`. The test's second `_send` accidentally reused the default `shade=240` bytes instead of first replacing with another file (`shade=241`) before re-uploading its own replaced `240` file with a new OCR number.
   - **Fix**: Updated `test_own_replaced_file_is_not_clean_with_a_new_ocr_number` in `server/tests/test_receipt_auto.py` to replace with `241` first, then re-upload its replaced `240` file with the new OCR number.

## What held

- **`sweep_orphans`**: `files WHERE kind = 'receipt'` protects paths shared by multiple rows and all committed files in a restored backup; `root.glob("[0-9a-f][0-9a-f]/*")` excludes `receipts/donations/...` and `media.drop` only removes `.webp`/`.t.webp`/`.jpg`; the 86400 s `mtime` cutoff protects slow/in-flight uploads.
- **`review_receipt(..., reject=True)` on guest-list events**: Removing `not e["guest_list"]` closes the bypass where an in-app buyer kept a ticket after rejection on a guest-list event, while preserving `free = 1`, zero/null-price events, and pre-rejoin receipts; re-importing on a subsequent guest list renews the ticket via `renew_cancelled_ticket`.
- **Replaying the same file**: Identical current unreviewed receipts are idempotent and drop only the new temporary path (`saved["path"] != f["path"]`); rejected files replayed on a new seat still flag `duplicate,resent`.
- **Guest list matching, bookings, check-in, hold sweeps, and bot retries**: `guests.py` two-word surname matching, `claim_username` signed-identity check, `bookings.py` `sp:` claim preservation across `unsure`/`CancelledError`/account moves, `checkin.badge` calling `roll.scanned`, `evlife.update_event` sweeping expired holds before converting to free, and `bot.py`/`bot_dm.py` `bot_receipt` checkpointing and lock retries all held.
- **Unrelated picture check**: `e2e (--project=snap-dark --project=snap-light --shard=5/6)` failed only on `person-friend.png` (`web/e2e/snap.spec.ts:569`); PR #1304 touches no profile/friend screens, so the failed e2e job only needs a single rerun after push.

## Blockers in this environment

- **No local test/build run**: Per house rules, no local tests, type checks, or builds were run.
- **GitHub push / `gh` auth unavailable**: `gh auth status` is not logged in and git has no push credentials in this sandboxed `w-gemini` environment (`git credential fill` / `ssh` unconfigured), so changes are committed locally in the worktree branch `rev-money-fixes`, and pushing to `origin/money-fixes`, rerunning the failed snapshot job, checking CI, and posting the PR comment could not be executed from here.

---

# Seats, receipts, guest lists and bookings

| # | Finding and disposition | What changed | What the organizer would notice |
|---|---|---|---|
| 1 | Real. Opening the app with the handle on a student-ID row could take the row before its buyer signed in. | Student-ID rows require the verified ID and surname. Handle-only rows require the signed Telegram handle to match the account under the write lock. | The student-ID buyer's door entry stays available until they claim it. Lists intentionally entered by handle alone still rely on Telegram's identity for that handle. |
| 2 | Real. Forget deleted in-flight claims, and cancellation during the provider POST released the claim despite an unknown outcome. | Forget deletes only the confirmed reminder. Booking renews its claim before sending and retains it on cancellation or an ambiguous answer. | No event organizer sees a change. A student can't start a second app booking during the claim window. |
| 3 | Real. The replay query could answer a second receipt using the student's earlier event. | Saving a bot receipt checkpoints the exact Telegram update in the same transaction. Replay acknowledges that update's ticket if it still belongs to the buyer on a published event. | The organizer sees the receipt on the event it was submitted for, even after a bot restart. |
| 4 | Real. Expiration depended on requests, and changing the event to free could turn expired holds into tickets. | The worker sweeps holds. Changing to free also sweeps that event before converting its remaining holds. | The next person on the waitlist gets a hold automatically, or a ticket if the event has become free. |
| 5 | Real. A receipt picker tap could be consumed on database contention. | Direct receipts and picker taps retry the same update on SQLite busy or locked errors. Other local failures use the existing private failure message. | Receipt selections survive a temporary write lock without another upload. |
| 6 | Real. First activation could remove paid or checked-in people, and two-word surnames could not match. | Activation preserves paid seats, check-ins and live app payment holds. Matching requires all words in one verified surname spelling. A matched hold yields a guest ticket and keeps its original deadline for attaching the receipt. Receipts follow the same review rules whichever write wins. | The door keeps prior check-ins and paid tickets. The preview counts only seats actually removed, and displaced unpaid ticket holders get the existing removal notice. |
| 7 | Real. The same file could replace itself and count as a resubmission. A database exception could strand the upload. | A byte-identical retry keeps the existing receipt and drops its new copy. The app limits overlapping uploads. Both transports delete the new file when the receipt write fails, and the nightly sweep removes aged files left by interrupted workers. | No extra receipt revision or warning for the identical upload. |
| 8 | Already handled for the reported sequence. If Telegram returns its message IDs, the send completion queues a signature rewrite for a transferred post or removes the messages if the post disappeared. | No change. A separate lost Telegram response can still leave an ambiguous send. | No change. |
| 9 | Real. The reminder write happened outside the transaction's account check. | The success transaction checks the signed-in account and consumes the exact claim before writing the reminder. A removed claim can't recreate a reminder after account erasure. | No event organizer sees a change. |
| 10 | Real. Cancelled or ended events could still appear among the bot's payable holds. | The receipt picker uses live holds on published events that have yet to end. | A closed event no longer competes for another event's incoming receipt. |
| 11 | Real. Profile badge scans skipped the expected-list match. | The badge path runs the same matching step as a screen QR scan. | A listed attendee appears once, on their expected row. |

The booking safeguards cover the app's own requests during a claim and while a confirmed reminder exists. Microsoft can complete an ambiguous request after the app loses the response. The app keeps the existing five-minute claim for that case and honors early reminder erasure. It has no way to reconcile a later retry after that claim or reminder is gone.

The independent review covered receipt replay, guest admission and in-flight uploads, booking cancellation and account changes, and orphaned receipt files. The changes are schema-free. GitHub main at 10e0eabf is one commit ahead of the local worktree base bd023478 and changes only power-saving settings. Migration 347 remains the last migration.

Regression tests are in the worktree. The shell could not reach GitHub, and the connected GitHub account has read-only access to this repository. The branch has no CI result.

---

# Fresh iPhone Home Screen launch: investigation in progress

Status: **not fixed, not reproduced, not merged**. Regression coverage has been added but has not run.
No production layout change is included without a reproduction. This does not satisfy the requested done condition.

## Baseline and commit attribution

The supplied checkout's `origin/main` is `5d78331b0db3c92cb827383fea978d0919160b55` (#1047).
The writable branch `fix/ios-fresh-standalone` in `/tmp/kbtu-ios-launch` starts at that exact commit.
Fetching GitHub failed, so this is the available remote-tracking baseline, not a verified current GitHub head.

**Commit that reintroduced the reported gap: not established.** The history does not demonstrate that any merge
since #1026 reverted its fix. Naming #1036 or #1042 as the cause would be speculation.

| Change | Evidence |
| --- | --- |
| `2cd754921b5010e4b5124e2efc8d1bedd420652f` (#1026) | Removed the `#app` splash transform and stopped sizing the web shell from `--app-h`; retained `position: fixed; inset: 0`. Its e2e tests start after a demo login and require `header.bar`, so they never observe the unsigned entrance. |
| `abc6e4712e12f2d93baed8d3f179388500a20cd7` (#1036) | Replaced the bot sign-in flow and removed the code UI. It did not introduce the sticky dock or change the shell geometry. |
| `1a690b788549945077a794e4a88a2a7b3d3def9f` (#1042) | Added the username/password disclosure inside the existing dock. The form starts closed (`pwOpen = false`); no automatic focus was added. It changes entrance content, not the root viewport sizing. A browser-layout interaction is not ruled out without reproduction. |
| `8497e10e20ec5f1dbe8b3a5e9ede23c76ec53092` (#1038) | Changed the map and forwarded its overlay theme to standalone controls; no launch root geometry change. |
| `2ed83245deb5bef9520e7f4910ed947ddbf2a317` (#1043) | Suppressed notification prompts for demo accounts; no launch root geometry change. |

The sticky `.enter { position: sticky; bottom: 0 }` dates to `059cca43` (#185), before #1026.
Between #1026 and the supplied head, the following files are unchanged:

- `web/index.html`, `web/src/ui/base.css`, `web/src/ui/tokens.css`.
- `web/src/main.ts`, `web/src/lib/tg.ts`, `web/src/lib/state/keyboard.svelte.ts`.
- `web/src/lib/boot.ts`, `web/src/lib/launchLayout.ts`.
- `web/src/sw.ts`, `web/public/manifest.json`.

Reproduce the audit with:

```sh
git diff 2cd75492..5d78331b -- web/src/screens/WebEntrance.svelte web/src/App.svelte
git log 2cd75492..5d78331b -- web/index.html web/src/ui/base.css web/src/ui/tokens.css \
  web/src/main.ts web/src/lib/tg.ts web/src/lib/state/keyboard.svelte.ts \
  web/src/lib/boot.ts web/src/lib/launchLayout.ts web/src/sw.ts web/public/manifest.json
git log -S'position: sticky; bottom: 0' -- web/src/screens/WebEntrance.svelte
```

## Root cause: what is and is not established

#1026 addressed an app-authored transform during the signed-in splash handoff. That transform has not returned.
The December 15 report concerns a fresh install at the entrance, which the existing e2e suite did not exercise.
The supplied screenshot could not be inspected: `/srv/sow-ask/ios-shift.png` is mode 0600, owned by another user,
and reading it returns `Permission denied`.

The existing production observer compares `#app` against a second fixed `inset: 0` element. It can detect an
app-specific displacement but cannot detect a whole native web view that is shorter than the available phone area.
Likewise, changing only a simulated `innerHeight` cannot reproduce an OS window-sizing error.

WebKit has reports of installed-app viewport gaps, including an install-time-dependent difference between fresh
and existing Home Screen icons ([WebKit 317153](https://bugs.webkit.org/show_bug.cgi?id=317153)) and a gap where
all DOM viewport measurements agree ([WebKit 301994](https://bugs.webkit.org/show_bug.cgi?id=301994)). These are
possible investigative leads, **not evidence that this incident has the same cause**. The phone model, iOS version,
and whether any control was tapped before the gap appeared are still unconfirmed.

## Added regression coverage

`web/e2e/standalone-launch.spec.ts` now includes:

- `first launch fills the viewport: entrance, safe top 0/47`.
- `first launch fills the viewport: signed-in app, safe top 0/47`.

The existing four standalone projects supply the iPhone user agent, 375x812 and 320x568 viewports, and dark/light
themes. Each test gets a fresh browser context, sets both standalone APIs, brings the tab to the foreground, and
opens the real qa.py entrance. Only the signed-in case gets a demo session before navigation.

The fixture holds `innerHeight` 140 px short through the keyboard module's 700 ms settlement, then restores it.
Every sampled handoff frame checks root, actual page surface, splash/background bounds, bottom-edge hit targets
across the page width, and zero document scroll. The oracle is Playwright's configured viewport, not the mocked
JS height or a second fixed box. Samples must exist before and after height recovery. The original signed-in
splash/top-bar and injected-shift-counter checks remain.

This is additional coverage, not a demonstrated failing-before/passing-after reproduction of the owner's incident.
It cannot prove the absence of a system-painted band outside the web view. `web/e2e/README.md` now states that
limitation and corrects its browser description to match the actual Chromium standalone project.

## Validation and shipping blockers

Passed:

- `/opt/node-26/bin/node --check web/e2e/standalone-launch.spec.ts` (syntax only).
- `git diff --check`.

Not run: Svelte/type check, frontend tests, build, qa.py, Playwright, or physical iPhone verification.
The checkout has no installed dependencies; offline `npm ci` fails with `ENOTCACHED` (first reported missing
package: `zxing-wasm`). Python lacks FastAPI. Package caches and alternate local environments did not supply them.

GitHub's connector returns `USER_NOT_LOGGED_IN`; both `git fetch origin` and `gh api` fail on network resolution.
The supplied worktree's Git metadata is read-only, so branch work uses the isolated clone above. The changed files
are also copied back into the supplied workspace for review. No PR was created, no CI result was obtained, and
nothing was merged or deployed.

Once dependencies and access are available:

```sh
cd web
npm ci
npm run check
npm test
npm run build
npx playwright test e2e/standalone-launch.spec.ts --project=standalone-375-dark \
  --project=standalone-375-light --project=standalone-320-dark --project=standalone-320-light
```

Before choosing a production fix, inspect the screenshot and reproduce on the reported iPhone with a fresh Home
Screen install. Compare the phone's visible content area with `#app`, `main.entrance`/`main.app`, `#boot`,
`innerHeight`, `documentElement.clientHeight`, and `visualViewport` height/offset, before any focus or scroll.
Then isolate the first failing commit against #1026, make the smallest supported fix, demonstrate that its
regression test fails without it, and merge a PR only after CI is green.
