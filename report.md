# Forum anonymity hardening

One rule, applied where the review found its breaks: whatever other people can watch treats an anonymous author and a
mask as any other reader or voice; only what the author alone sees may differ. A signed post behaves as before.

| Item | Real? | Fixed how | What is left |
| --- | --- | --- | --- |
| 1 Share card | Real | Fixed separately (#1297), not in this PR. | Nothing here. |
| 2 Hot count | Real: the anonymous author's own public comments were dropped, and a mask was merged with its account. | `_HOT` drops only a signed author; a mask counts as one voice by its nick. Test: `test_hot_counts_an_anonymous_author_and_a_mask_as_voices`. | Nothing known. |
| 3 Who gets "a post is hot" | Real: (a) the anonymous author and (b) masked commenters were never readers; (c) the author's own reactions notice held back their other notices for a day. | (a, b) only a signed author and named participation exclude a reader; (c) `fchannel_hot.SPENDS`: an anonymous post's reactions notice holds back no notice that picks readers; it waits itself for a day with no forum notice at all, so one post's milestones still come at most once a day. Tests: `..._are_readers_like_anyone`, `..._reactions_notice_holds_back_no_other`. | **Owner's call:** an anonymous author can get their own reactions notice plus one other forum notice on the same day, as every author already can with `FORUM_GROW` on. Strictly one a day would mean dropping one of the two, and others could see which one was dropped. Nobody gets more than one notice that picks readers. |
| 4 Help "coming" oracle | Not real: an ask for help was refused with `anon` from its first commit (c3d600f8, `help_anon`), and new asks for help can no longer be made at all. | None. | None. |
| 5 Private answers to a leaving or deleted author | Real with `FORUM_PLUS` (404 and the fallback skipped). | An anonymous post takes private answers and gets the fallback whatever its author's state. A leaving author is notified of nothing and doesn't see answers that came after they asked to leave; if they stay, they see them and get the notice (`keep_me`). Private answers to a deleted author's anonymous post go in the nightly sweep (`daily.stats_day`), not at the deletion's moment. The policy's "either account's deletion removes them" holds, and its periods are nightly-cleanup periods. A signed post behaves as before. Tests in test_forum_plus.py. | A writer can still see their answers to a post disappear some night and infer that its author deleted their account. The night narrows it only to a day. |
| 6 Moderation records vanish at deletion | Real for what was published, then taken down. | A deleted account's hidden (taken-down) anonymous posts, their report copies and its hidden masked comments move to the shared placeholder, like its live ones, and leave at the take-down's 30 days. Test: `test_an_anonymous_authors_deletion_changes_nothing_moderators_see`. | What never went out (a held post or comment: a send Telegram lost or refused) and waiting edits still go at the deletion, as the policy requires (it keeps only published words). A moderator watching a held anonymous item vanish learns that its author deleted their account. Taken-down photos kept for an undo (`takedowns`) also still go at deletion. |
| 7 Invitations to answer | Real: the anonymous asker was never invited, and their reactions notice blocked their invitations (and pen-pal invitations). | An anonymous question's author is a candidate like anyone; invitations and pen-pal invitations use `SPENDS`. Test: `test_an_anonymous_questions_author_may_be_invited_to_answer`. | None. |
| 8 Help post expiry at deletion | Not real: there are no anonymous asks for help (see 4). | None. | None. |
| 9 Comment id and time | Real for text replies and masked comments. | Every anonymous reply or masked comment gets a random id (as photos already did). A published reply always records when it went out, and the thread shows that time. Test: `test_a_masked_comment_shows_an_opaque_id_and_when_it_went_out`. | Comments published before this change keep their old ids and their written time. |
| 10 Regular reader allowance | Real with `FORUM_GROW`. | `_REGULAR` counts named comments only. Test: `test_masked_comments_do_not_make_a_regular`. | None. |
| 11 Post id next to named posts | Real for moderators. | A new anonymous post gets a random id; named ids stay sequential. Moderator queues sort by the time they show (an anonymous one's hour), never by id. Orders that used the id now use the channel message or the time. Test: `test_an_anonymous_posts_id_is_opaque`. | Existing posts keep their ids. An edit's own id (`fchan_edits`) is still sequential: moderators see when an edit of an anonymous post was written only to the hour, but the edit id can narrow that. |

Reactions notices queued in the last day before deploy have no anonymous mark. Until they age out (24 h), they still hold back as before.
No tests were run locally (house rule); CI is the check.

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
