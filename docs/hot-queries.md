# Hot queries: findings, changes and verification

Status: prepared locally, not verified by CI and not published. The working branch is `hot-queries` in
`/tmp/kbtu-hot-queries`, based on the supplied clone's cached `origin/main`,
`b7b7b22b08cd73d7e02d37ccd3c56bc2e876547b`. A fresh fetch, push and PR are blocked by GitHub DNS failure in the
shell and a disconnected GitHub connector. Migration 375 must be checked against fresh main before publishing.
No tests, type checks, builds or benchmarks were run on this server.

## Changes

- Forum streak, faces and activist queries keep their predicates and use existing writer/post indexes by
  disqualifying the broad status/gone access paths with unary `+`. These columns are STRICT TEXT/INTEGER and the
  comparisons use matching literal types. The streak keeps its existing eligibility subqueries and UNION.
- Inbox counts separate waiting statuses from sparse notes/reports. Existing partial note indexes are used explicitly;
  reply IDs are unioned so a noted reply with several reports still counts once. Permissions and visibility are unchanged.
- Migration 375 adds `vol_expected_by_vol`, `audit_by_action`, `meta_by_prefix`, `outbox_unscrubbed` and
  `outbox_device_old`. The schema snapshot was generated through `tools/schema_dump.py`.
- `meta_by_prefix` uses NOCASE so the existing LIKE predicates can seek without changing ASCII case matching,
  wildcard semantics, or any caller's SQL. `audit_by_action` serves both reveal counts and account-deletion filters.
- The device-retention delete has a redundant kind filter matching a kind-only partial index. No index parses JSON.
  Existing malformed broadcast payloads can still be queued and retired by the outbox's error handler.
- No retention window changes, new cleanup, dependencies, cache, UI, bot text or map-mark changes.

## Disposition of the supplied reports

| Finding | Disposition and reason |
| --- | --- |
| R1.1: streak | Broad status access paths are plausible in the current SQL. Try the smaller existing-index hints first; the materialized CTE/CROSS JOIN rewrite is deferred until CI measurements show it necessary. Streak work is gated by the student check and `forum_streak` switch, so the claim that every feed reader pays this cost is too broad. |
| R1.2: faces | Disqualify the live-status index in the reply branch. Drop pre-grouping: it is an additional rewrite and has not been shown necessary after the access-path fix. |
| R1.3: volunteer misses | Add the missing volunteer-first index. `vol_expected` is WITHOUT ROWID, so its new index also carries the primary-key session ID. SQL stays unchanged. |
| R1.4: inbox | Use disjoint waiting/live counts and sparse note/report inputs. UNION removes overlap between a note and any number of reports. Keep the original NULL and cutoff rules. |
| R1.5: reveal count | Use the shared full action index rather than an additional reveal-only partial index and predicate rewrite. No audit rows are removed. |
| R1.6: activist | Keep the existing query and disable the broad status access path; retain its original anonymous/club/date semantics. |
| R1.7: map flaws | Outside the explicitly requested findings 1-6. Not assessed or changed; no production map job or mark resolution performed. |
| R2.1: account deletion | The action and NOCASE meta indexes address audit filters and LIKE prefixes, including the fixed prefix before `qrshow:%:id`. Drop the proposed binary range substitutions: they change LIKE's case matching. `prefill_%` also contains a one-character wildcard; the proposed `prefill_` range is not equivalent. Its existing scan is retained rather than adding another whole-outbox index solely for this uncommon deletion filter. |
| R2.2: outbox indexes | Add partial access paths for the existing retention statements. Drop the proposed JSON expression index: `payload` has no JSON-validity constraint, and malformed broadcasts are intentionally accepted (`test_malformed_broadcast_preview_is_retired`). Keep `outbox_due` pending complete before/after workload measurements: the report's four-query inventory omits restore, notification cancellation and other consumers. No exact duplicate explicit index definitions were found by a whitespace-normalized static inventory. A prefix overlap or lack of an explicit INDEXED BY reference does not establish that an index is unused. |
| R2.3: outbox pruning | Rejected under the same-answers constraint. Scrubbed rows retain UNIQUE(user_id, kind, ref) deduplication through `seats.notify`/`notify_many`. Age alone does not prove that an event or broadcast reference cannot be enqueued again. |
| R2.4: audit pruning | Rejected. `oversight.log` reads the latest 200 non-web-sign-in actions without an age limit, including registry searches. Audit actions also support moderation undo, role history, reveal counts and other durable state. Blank data does not make the row unread. |
| R2.5: events_gone/sweep_counters | Keep both statements intact; the NOCASE index supports their existing LIKE predicates. Mixed-case keys remain matched. No case-sensitive range rewrite. |
| R2.6: meetup scan cleanup | Rejected: the assertion that only open/recent sessions read these rows is false. `account.move.holds` dynamically reads every non-exempt `_DEL_GONE` table, including `qr_meet_scans`, when fold=False. `_FOLD` also includes the table. Deleting old scans can change account recovery eligibility. Separately, never-ended sessions can still use the arrival evidence and per-person cap; created_at alone is not a safe expiry. |

The input reports' timings, VM-step totals, index sizes, growth estimates and speedup factors are not reproduced
measurements of this patch. They remain unverified; no after values have been invented.

## Cleanup search proof

The relevant searches and consumers are:

```sh
rg -n 'qr_meet_scans' server/kbtu
rg -n 'holds|_FOLD|_DEL_GONE' server/kbtu/logic/account/{move,deletion}.py
rg -n 'DELETE FROM qr_marks|ended_at|GRACE' server/kbtu/checkin.py
rg -n 'audit_log|registry_search' server/kbtu/logic/oversight.py
rg -n 'INSERT OR IGNORE INTO bot_outbox' server/kbtu/logic/seats.py
rg -n 'outbox_due|bot_outbox.*sent_at|sent_at.*bot_outbox' server/kbtu --glob '*.py'
```

Direct meetup readers are `_meet_scan` (cap), `_mark` (arrival) and `became_student` (pending arrival).
Account recovery adds the indirect reader through `_DEL_GONE`; account deletion and folding also mutate these rows.
`test_old_meetup_scans_still_guard_account_moves` records the dependency with an old closed session and no attendance
mark. There is therefore no new cleanup to prove safe in this patch.

## CI evidence to collect

`server/tests/test_hot_queries.py` runs through the normal server CI shards. It compares actual function outputs
against the previous SQL with the new indexes removed under a savepoint. The cleanup comparison checks every
surviving outbox field, and each comparison rolls back both versions before measuring. It covers masked/club/unsigned
replies, consent and ban exclusions, hidden content, duplicate reports, NULL reasons/notes and the check cutoff.
Existing forum anonymity, account deletion, outbox and volunteer tests remain applicable.

The synthetic measurement test runs both without and with ANALYZE. It writes EXPLAIN QUERY PLAN and the mean of
40 executions after one warmup to the GitHub job summary. Mutation timings exclude savepoint/rollback overhead;
all mutations are rolled back. There is no elapsed-time pass/fail threshold. No new workflow or dependency is needed.

The principal rows seeded are 4,000 users, 3,500 students, 2,500 posts, 12,000 Telegram comments, 3,000 replies
(2,727 signed), 10,000 audit entries, 75,011 meta keys plus any fixture keys, 300 volunteers, 20 sessions,
6,000 expected memberships, 2,000 shifts and 200,000 outbox messages. Actual per-table counts appear in the summary.

Replace the pending cells below with those CI summaries before publishing the PR as verified. Include the summary's
SQLite version and ANALYZE setting. The account-deletion entries below measure candidate reads, not its full transaction.

| Query | Plan and time before | Plan and time after | Rows used |
| --- | --- | --- | --- |
| Forum streak, 30 authors | Pending CI | Pending CI | 2,500 posts / 3,000 replies / 12,000 comments |
| Faces, 50 posts | Pending CI | Pending CI | 3,000 replies / 12,000 comments |
| Volunteer misses, one person | Pending CI | Pending CI | 6,000 expected / 2,000 shifts / 20 sessions |
| Inbox posts | Pending CI | Pending CI | 2,500 posts |
| Inbox replies | Pending CI | Pending CI | 3,000 replies / 58 reports |
| Reveal count | Pending CI | Pending CI | 10,000 audit entries |
| Activist posts | Pending CI | Pending CI | 2,500 posts |
| events_gone | Pending CI | Pending CI | 75,011 meta keys plus fixture keys |
| sweep_counters | Pending CI | Pending CI | Same meta keys |
| Account-deletion meta prefix and QR suffix candidates | Pending CI | Pending CI | Same meta keys |
| Account-deletion audit candidates | Pending CI | Pending CI | 10,000 audit entries |
| Outbox payload scrub | Pending CI | Pending CI | 200,000 outbox rows |
| Device retention | Pending CI | Pending CI | 200,000 outbox rows |

A required adversarial second-agent static review identified the unsafe QR cleanup and JSON expression index;
both proposals were removed. Static review is not a substitute for CI. Once GitHub access works: fetch fresh main,
resolve any migration-number collision, push `hot-queries`, open one PR, collect the measurements, inspect plain
`gh pr checks` output with bounded waits, and fix failures until CI is green. Leave the PR open; do not merge or deploy.
