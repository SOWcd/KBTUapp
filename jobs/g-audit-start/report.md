# fix-start-3: PR #1475 handoff (2026-12-27)

Source changes are ready for the runner's merge commit and CI. This report does **not** claim green CI or measured bundle savings: this workspace cannot run checks, build, access CI, or write Git's index.

- First-pass commit: `0e9a520b70ed58126b0750c7b0fd1445dd78e67b` (prepared HEAD, supplied as fix-start-2).
- Main being merged: `b3d2665de448b06ba3ee908c208eebb279593080` (both local `origin/main` and `MERGE_HEAD`). No fetch was possible; this is the runner-supplied main.
- Result commit: **pending runner commit**. These edits form the pending merge; its SHA does not exist yet.
- The only textual conflict, `web/src/lib/state/links.ts:12`, is resolved. Main's removed `eventById` import stays removed; `loadChats` remains for the shared directory read at line 80. Main's other merged behavior is retained.
- No add, commit, checkout, abort, merge, push, local suite, type check, build, or browser run was performed. The index will still report the conflict until the runner stages the resolved file.

## Disposition of all nine findings

“Fixed” below means implemented in the pending source, with the named regression awaiting CI.

| # | Disposition and current evidence | Regression coverage |
| --- | --- | --- |
| 1 | **Fixed; still applicable after #1463.** Main still dynamically imported Today26 above the agenda. `web/src/screens/afisha/List.svelte:3` and `:237` now mount it synchronously; the unused legacy hero is lazy at `:281`. `web/src/main.ts:68` readies an explicitly selected legacy look. The obsolete audit description of the old card and its 750–850 px displacement is not a measurement of #1463's carousel. No HeroCard/Today26 layout or carousel seam change is included. | `web/e2e/start.spec.ts:6` holds the former Today26 request and requires Today with the agenda. Existing start-chunk and size budgets remain unchanged. |
| 2 | **Fixed.** `web/src/App.svelte:259` no longer starts a second news read on initial student detection. `web/src/lib/state/keep.svelte.ts:20`, reached through App's verified-student effect, owns the launch read after Afisha. Losing student status still clears news; becoming a student later still triggers loadMine. | `web/e2e/start.spec.ts:18` holds events, expects no subscriptions read before release, then one read. |
| 3 | **Fixed.** `web/src/screens/WebEntrance.svelte:27` imports only the ticket type; the reader loads on error/offline at `:217`. Sign-out drops its storage through recovery without loading awards. `:206` explicitly types the mutable next view, resolving the supplied svelte-check error. The sign-out generation and recovery checks at `:216` and `:222` guard both awaited chunks. `web/src/lib/shell.ts:14` retains the reader for offline use. | `web/src/lib/startChunk.test.ts:84` walks the built WebEntrance static graph and rejects offlineTickets/awards. It reuses the existing CI-only build. `web/src/lib/auditGuards.test.ts:73`, shell tests, and existing `web/e2e/web-ban.spec.ts:37` cover cleanup/packaging and entry failure states. |
| 4 | **Fixed; still applicable after #1463/#1455.** Main still derives askSched from scheduleReady (`web/src/screens/afisha/List.svelte:136`) and draws the conditional row in `Today26.svelte:140`. Menu openings did not remove it. Save readiness at `web/src/lib/state/keep.svelte.ts:39`; restore it, with old-cache fallback, at `web/src/App.svelte:313`. The old pixel estimate is not carried forward as a measured value. | `web/e2e/start.spec.ts:47` reopens a saved empty timetable while its network refresh is held. |
| 5 | **Fixed for saved launches.** `web/src/lib/state/keep.svelte.ts:51` saves rateable prompt fields instead of full attended registrations. `web/src/App.svelte:314` restores them; `:228` checks recovery ownership. `web/src/screens/afisha/ListRating.svelte:13` uses them only until the attended list arrives. `web/src/lib/state/data.svelte.ts:365` updates the cached prompt after rating/dismissal. No ticket codes, check-in timestamps or friends are added to the snapshot by this fix. A first-ever launch without a saved prompt still needs the server. | `web/e2e/start.spec.ts:62` holds both past-list reads after relaunch; `web/src/lib/state/keep.test.ts:111` checks that registration details do not enter the prompt copy. |
| 6 | **Fixed.** `web/src/lib/state/data.svelte.ts:260` shares the chats flight and files the early reply under the resolved viewer. Main's authorization behavior is preserved: role/school/course mismatches re-read or discard; cancelled requests cannot publish. `server/kbtu/logic/chatlist.py:39` supplies the school/course used for the reply. Clubs and the chats deep link join this load (`web/src/screens/afisha/Clubs.svelte:50`, `web/src/lib/state/links.ts:80`). | `web/src/lib/state/data.test.ts:87`, `:106`, `:122`: cold profile arrival, stale student directory for a guest, and late reply after cancellation. `server/tests/test_chats.py:180` and `:184`: guest/student response metadata. |
| 7 | **Taken out.** Hero.svelte is restored byte-for-byte from main, including its flame-dependent fit update. The first pass's resize test was red, and its premise was wrong: both 480 and 375 px viewports can leave the badge at its 340 px cap (`web/src/screens/profile/Hero.svelte:188`). A viewport resize did not prove the name column narrowed. Keeping the new sizing algorithm would also risk changing typography without the required phone checks. Its test is removed with the implementation. The original repeated-layout/hidden-profile concern remains for a separate task. | No retained fix to test. Existing profile/film checks remain in CI. |
| 8 | **Fixed.** `web/src/lib/chats.ts:26` caches one compact formatter per language, preserving formatting and language switching. | `web/src/lib/chats.test.ts:60` compares output against native formatting and counts constructions across repeated values/language switches. |
| 9 | **Fixed.** `web/src/screens/afisha/Gallery.svelte:40` gives month runs stable keys and `:161` uses them. A month can recur because feed order is file ID, not timestamp, so the run counter avoids duplicate keys. | `web/e2e/start.spec.ts:76` uploads into a new month and checks the old thumbnail DOM node stays connected. |

## The supplied red checks

- **web:** the widened string assigned to view is now explicitly `'signin' | 'offline' | 'error'`. Expect that reported type error to disappear. The 697 pre-existing warnings in the excerpt were not individually investigated.
- **chromium-375-dark shard 2/2:** the unverified profile sizing change and its invalid resize assertion are removed together, not skipped or relaxed. Expect that failure to disappear.
- **film head / webkit-light:** `web/e2e/profile-motion.spec.ts:90` uses the same current menu route as main's menu-opening tests. At `:92`, setup observes the Gallery GET and requires a successful reply, visible region, and the same visible album thumbnail before filming. At `:143`, the tab is brought to the foreground before readiness and layout work. The original thumbnail assertion and timeout are retained. This targets setup/navigation timing; the excerpt alone does not establish the original cause, and only CI can confirm the fix. Gallery loading and #1455's product animations were not changed.

No screenshot baseline, CSS, card design, or first-card/carousel seam was changed relative to main. Main's incoming approved pictures remain intact.

## Launch requests: before and after

These are source-derived counts for a successful launch with no tab return, reconnect, auth/profile change, or retry; **not a recorded network trace**. “Before” is main without this PR. A request still in flight can already be coalesced on main, so the duplicated counts describe the audit's separated-flight case.

| Request | Before | After expected |
| --- | ---: | ---: |
| HTML prefetch set: `/api/me?platform=…`, `/api/events`, `/api/orgs`, `/api/me/schedule`, `/api/posts?scope=all`, `/api/chats` | 6 total, reused by client | 6 total, reused by client |
| `/api/posts?scope=subs`, signed-in student | 2 | 1, after Afisha |
| `/api/posts?scope=clubs`, student with memberships | 2 | 1, after Afisha |
| `/api/posts?scope=clubs`, student without memberships | 0 | 0 |
| `/api/chats`, cold Telegram through Clubs prebuild/open (includes HTML read above) | 2 | 1 |

Thus the targeted saving is up to three GETs on a cold Telegram member launch, two without memberships, and one or two news GETs on other student launches. A changed authorization/profile can deliberately require another chats request. Other launch endpoints and idle warm-ups are unchanged. Existing `web/src/lib/api/startup.test.ts:54` covers reuse of the six HTML requests; the new request regressions are listed above.

## First-load KB and remaining verification

All KB here use 1024 bytes, matching `web/tools/size.mjs`.

| Quantity | Before | After |
| --- | --- | --- |
| Measured first-load gzip KB for main `b3d2665de` versus the resulting merge | **Unavailable: no baseline build artifact supplied** | **Pending runner CI; merge SHA pending** |
| Recorded first-screen budget, not a fresh main measurement | 238,610 B = **233.0 KB** | Unchanged; allowed ceiling **240.0 KB** (+3%) |
| Existing startup JS-only guard, different scope from firstScreen | Limit 159,500 B = **155.8 KB** | Limit unchanged |
| Offline awards/reader saving stated by the original audit | About 68 KB raw / 20 KB gzip on non-Telegram critical path, **estimate only** | Eager edge removed; actual minified saving not measured |

The static Today26/legacy-hero swap can change chunk sharing; the source graph cannot establish the net first-load KB. No budget increase is proposed. The runner must attach `npm run size` results for main and the final merge, the `start JS` log, and the final commit SHA before calling the quantitative acceptance criteria complete. The new build-graph assertion uses the existing start-chunk test's build, not an additional one.

Completed here: source/diff review against the prepared main, conflict-marker scan (none), whitespace diff check, and the AGENTS-required adversarial second-agent review of ticket revocation, rating-cache ownership and chats isolation. That review found no blocking security regression; its metadata and cancellation test recommendations were added.

Not checked here: any test execution, svelte-check, Svelte MCP autofixer (not available), build/size output, CI status, browser/network trace, screenshots, 320/375 px visual comparison in either theme, real iOS/Android performance, CLS, GPU behavior, or offline service-worker recovery after a deploy. No production data or deployment was accessed. The runner owns staging the resolved merge, committing, pushing to PR #1475, and confirming green CI; this handoff is not a claim those steps already happened.
