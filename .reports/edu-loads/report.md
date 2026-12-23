# Edu load fixes — 2026-12-23

Implemented all four findings on one branch with one commit and regression coverage per item. No items skipped. Publication and visual verification are blocked; this does not meet the PR, screenshots, and green-CI completion requirements yet.

Branch: `edu-load-fixes` in `/tmp/kbtu-edu-load-fixes`.
Base: supplied `origin/main`, `b707296eb5876201ba8e4ec09f16a5590f453b54` (#1240). All four findings still held at that base. Current remote main could not be verified.
PR: **not created — GitHub is inaccessible**. Nothing merged, deployed, or sent to anyone. No production settings changed.

| Item | What a person sees now in the implementation | Commit | Regression coverage added |
|---|---|---|---|
| 01-event-sheet-blank | An uncached event shows a skeleton while loading, then offline text and Try again on an unexpected failure; retry fetches the event. Existing school, members-only, and missing-event views remain. | `36dd3b98` | `EventSheet.test.ts`: pending request, failure, retry, and successful load using the actual load effect. |
| 04-waitlist-tap | “You're on the waitlist” is an inert status. The separate “Leave the waitlist” action asks for confirmation; cancelling keeps the place. | `021729c6` | `registration.test.ts`: inert markup, confirmation cancellation/acceptance, unregister call, and promotion to a ticket while confirmation is open. |
| 05-forum-load-fail | A failed first feed load shows offline text and Try again; cached feeds stay visible, including a previously confirmed empty feed. | `ada17722` | `channel.test.ts`: first-load failure, successful empty retry, cached feeds, and stale failures. |
| 06-comments-load-fail | Failed first reads show offline text and Try again in both the thread and reply sheet, while writing remains usable. Loaded replies stay visible. The thread's empty message follows a successful empty read. | `f006df25` | `ChannelLoads.test.ts`: both sheets' actual load callbacks, failure, successful empty retry, cached replies, and stale failures. |

Pictures changed: **none**. No approved-look file, snapshot, or approved-looks list entry changed. The new loading/error states and waitlist footer need visual verification; no new screenshots were captured.

Checks completed:

- `git diff --check` and the repository's English-only pre-commit hook passed.
- Node syntax checks passed for the four changed/added test files and `channel.svelte.ts`.
- Changed paths were compared with `web/e2e/approved-looks.md`; no protected path or image changed.
- Required adversarial second-agent static review completed. One parameterized-test fixture issue was corrected and folded into item 05. No further concrete issues were reported.
- Four-commit Git bundle verified: `/tmp/kbtu-edu-loads.bundle` (requires base `b707296e`).

Not checked / blockers:

- No local builds or suites ran. The sole spec attempt was `npm exec --offline -- vitest run src/lib/state/registration.test.ts`; it stopped before executing tests with `ENOTCACHED`. Web dependencies are absent. All regression tests remain unexecuted.
- No browser/phone QA, visible-tab checks at 375 or 320 px in either theme, event failure/retry screenshots, keyboard/accessibility checks, or snapshot comparisons. No runnable built app or installed web dependencies are available, and a local build was prohibited.
- Svelte MCP/autofixer is unavailable; Svelte compilation and type checking remain unchecked.
- The supplied worktree's Git metadata is read-only. Fetch failed there. An independent writable clone and worktree under `/tmp` contain the four commits; the finished source changes are also copied into the supplied workspace for review.
- GitHub DNS/network access fails, and the GitHub connector returns `USER_NOT_LOGGED_IN`. Therefore current remote main, push, PR creation, CI status, and screenshot attachment to a PR are blocked.
- Requested `~/SOWcd/jobs/edu-loads/report.md` is outside the permitted writable roots. This report is saved in the supplied workspace instead.

Owner questions: none introduced or decided. Outstanding work is verification and publication, not an unresolved product choice.

Prepared PR title: **Fix event and forum load failures and confirm waitlist withdrawal**

Prepared PR description:

> Opening an uncached event or forum conversation after a failed request now offers an offline state and retry instead of a blank or misleading empty view. Cached content remains visible. Waitlist membership is an inert status with a separate confirmed withdrawal action.
>
> Four commits cover audit items 01, 04, 05, and 06, each with regression tests. No approved-look files or pictures changed. Static checks and second-agent review completed; tests could not execute because dependencies are unavailable. Required event screenshots at 375 px in both themes and CI results are pending. Do not merge until verification is complete.

To recover the committed branch from a writable checkout with the base commit:

```bash
git fetch /tmp/kbtu-edu-loads.bundle edu-load-fixes:edu-load-fixes
```
