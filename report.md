# Forum anonymity hardening

Reviewed against the worktree base `c7c4331a`. The locally recorded `origin/main` subsequently advanced to `94f3995b`, including the separate share fix.

| Item | Finding | Change | Remaining |
| --- | --- | --- | --- |
| 1 | Real on the worktree base. | Fixed separately by `c0e8b223` (#1297). | The worktree needs to move onto the updated main. |
| 2 | Real in both hot-notice modes. | Hot notices use signed posts and published public commenters only. | Regression coverage awaits CI. |
| 3 | Real with Grow off. Anonymous milestones could also consume the shared allowance. | Anonymous posts no longer generate hot or reaction-milestone notices. The shared rule uses signed sources and preserves new delivery reservations when their source is removed. | The rolling ceilings are preserved. A signed notice can take a slot formerly consumed by a suppressed notice, so the strict per-recipient delivery limit remains unresolved. |
| 4 | Impossible through the application. | The introducing commit `c3d600f8` and the parent of `00793e32` reject `hours and anon` before insertion. `00793e32` removes creation entirely. | No change. |
| 5 | Real when Forum Plus is enabled. | Private answers require a signed exchange. Older anonymous exchanges stop appearing uniformly and still follow the existing account-deletion rules. The anonymous public fallback uses the same eligibility before and after author erasure. | The private-answer restriction applies to both sides. Already observed copies can outlast this change. |
| 6 | Real for held and hidden moderation records, and for reported text on retained anonymous posts. | Published and moderation material loses the account link. Moderation evidence expires on its own schedule. Never-dispatched live drafts still leave with the account. | Legacy revisions still checking and author-only drafts follow their original erasure rules. Retention and in-flight sends await CI. |
| 7 | Real in both helper modes. The cap also affected explicit pen-pal invitations. | Helper invitations require a signed source. Helper, hot and pen-pal selection and delivery use the same daily reservation policy. | Coverage awaits CI. See item 3 for the delivery-count caveat. |
| 8 | Impossible for the same reason as item 4. | The only scheduled help posts the old writer allowed were signed. | No change to signed help expiry. |
| 9 | Real for text replies and comments. | New anonymous replies and comments use opaque IDs and Telegram publication time. Legacy published text without a publication timestamp falls back to the hour. | Existing IDs remain valid. An hour with more legacy replies than a page can hold can hit the timestamp-only API pagination limit. |
| 10 | Real with Grow on. | Its regular-reader allowance counts public, published participation only. | Regression coverage awaits CI. |
| 11 | Real for pre-publication moderation. | New anonymous posts use opaque IDs. Staff ordering uses the precision of the displayed timestamp. | Historical sequential IDs remain valid to preserve existing links and moderation references. |

The independent review covered notice reservation durability, dispatch opt-outs, legacy reply timestamps, Telegram acknowledgements in flight and the expiry of retained reports and albums. It also found that erasing an unsent masked reply could change public answer eligibility. The account link and content now leave on schedule while the post retains that eligibility state. Regression cases were added to the Forum test suites.

No local tests, type checks or builds were run. The shared Git index is read-only, GitHub is unreachable from this workspace, and the configured GitHub authentication is invalid. No PR or CI run was created.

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
