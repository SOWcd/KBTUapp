# One event once on Afisha

Status: source changes are uncommitted on `one-event-once`; CI and picture review are blocked by access. This is also
the proposed PR description. The continuation rechecked access on 2026-12-28; the blockers below remain.

Owner asked: "The same event three times in a row" (2026-12-28)

The same event had a ticket row, a Soon row, and a dated Events card. The updated default Afisha gives it one place.

| Case | Intended student view |
| --- | --- |
| One upcoming event with a ticket, more than a day away | One full card in Events under its date. No duplicate ticket row or Soon heading. |
| Two distant upcoming events | Each appears once in Events under its date. No Soon block repeating them. |
| The day before or day of an event | One Today card with the existing Ticket button; a nearby ticket outside the carousel has one ticket row instead. The same event is absent from Events and Soon. |
| Two tickets today | Each appears once, with a direct ticket action, including the card reached by swiping. |
| Late news or a refreshed event list | Already selected Today cards keep their membership, including when restored from cache. Late news does not insert a carousel or turn one card into two during the visit. |

The Today-only secondary-list calculation stays in a lazy module, and the optional legacy ListHero component loads
lazily. The start limit remains **159,500 bytes gzip**. Its measured result is pending CI. No styles or approved
snapshot files have been edited.

Regression coverage is prepared in `web/e2e/one-event-once.spec.ts` for one event, two events, tomorrow, today,
two tickets today, cached events, and late news with zero, one, and eight Today cards. Unit coverage in
`web/src/screens/afisha/todayEvents.test.ts` checks deduplication across all held days, cards, and tickets.
Review pictures are configured in `web/e2e/snap.spec.ts` at 375 and 320 px in both themes. The fixture now sets
the scenario's clock before opening the app. The existing `afisha-layout.spec.ts` eight-card test now warms its
complete cached event/news fixture before checking the carousel; it no longer expects a late response to add cards.

An adversarial source review found the singleton and cached-carousel late-news gaps; both have corresponding
changes and regression cases. Ticket actions still call the existing ticket sheet directly. Runtime verification
is pending. A second adversarial source review in the continuation found the cached-carousel test conflict above;
it found no new ticket authorization, check-in, or personal-data paths. No tests, type checks, builds, or screenshot
runs were performed on this server. `git diff --check` reported no whitespace errors.

## Remaining work

1. Restore GitHub/network access and writable worktree Git metadata. This session's `git fetch` was refused because
   the shared Git directory is read-only; `gh` could not connect to `api.github.com`; the GitHub connector reported
   `USER_NOT_LOGGED_IN`. No remote branch or PR was created or updated in this session.
2. Check current `origin/main`, retain these changes on `one-event-once`, and push. Open the PR with the owner line
   above and label **hold**; leave it unmerged.
3. Run `gh workflow run snapshots.yml --ref one-event-once`. Inspect the generated changed pictures, including
   375 and 320 px in both themes, and commit only intended baseline changes before the final CI run.
4. Capture the same single-event fixture against the base revision in CI as well. Assemble genuine before/after
   captures into `jobs/one-event-once/before-after.png`: iPhone width, before left, after right, light and dark.
   That file has **not** been made; no substitute or simulated screenshot is provided.
5. Read the full CI result, fix any failures, and confirm the start-size measurement without raising its limit.
   Verify the updated `afisha-layout.spec.ts` cached fixture alongside the new late-response regressions.
6. Run the changed Svelte components through `svelte-autofixer` when its MCP is available; no Svelte MCP was
   available in this session. Finish visual review and report the actual CI and PR URLs.
