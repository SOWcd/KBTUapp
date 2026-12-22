# Risky server paths: test audit and handoff

Account: Edu 16. Base: cached `origin/main`, `f38f79fcd7fb98edf143cae21429a135da743058`.
Worktree: `/home/w-codex/SOWcd/KBTUapp-testgaps`, branch `testgaps`.

All five requested areas already have tests. The gaps below are specific failure and
authorization branches without a focused assertion found in the existing tests, not
claims that their entire modules have zero execution coverage. This was a static
source/test audit; no coverage collection, local test execution or build was performed.
The selection prioritizes unauthorized writes, loss of payment records, irreversible
erasure and consent enforcement. Existing tests reviewed include `test_money_audit`,
`test_paid_events`, `test_receipt_auto`, `test_sponsor`, `test_medium_door`,
`test_checkin_audit`, `test_account`, `test_account_deletion`, `test_evreports`,
`test_appeals`, `test_cohosts`, and `test_role_race`.

## Ten covered gaps

All new tests are in [server/tests/test_risky_paths.py](server/tests/test_risky_paths.py):
10 test functions, 24 parameterized cases. The names below omit only the `test_` prefix.

| # | Server path and previously unasserted branch | New test | Checks and bug outcome |
| --- | --- | --- | --- |
| 1 | [logic/receipts.py](server/kbtu/logic/receipts.py), `add_receipt`: failure after deleting the old receipt during replacement | `receipt_replacement_failure_restores_original` | Original receipt, file, replacement quota, sequence and seat survive; original image still opens; retry works. No bug found by inspection. |
| 2 | [logic/receipts.py](server/kbtu/logic/receipts.py), `review_receipt`: failure after rejection and waitlist promotion | `receipt_rejection_failure_restores_payment_and_queue` | Receipt decision, both seats, audit and notification rows roll back together; retry rejects once and promotes the waiter. No bug found by inspection. |
| 3 | [logic/donations.py](server/kbtu/logic/donations.py), `review`: medal update fails after confirm, reject or undo | `donation_decision_failure_rolls_back_ledger_and_medal` (3 cases) | Ledger, revision, grant, level and notifications roll back; the same revision can retry once and then conflicts. No bug found by inspection. |
| 4 | [logic/doorscan.py](server/kbtu/logic/doorscan.py), `checkin`: club membership or temporary helper access revoked before the write lock | `checkin_rechecks_revoked_door_right_under_lock` (2 cases) | Denies admission without changing attendance, awards or notifications; revocation remains committed and an authorized operator can still scan. No bug found by inspection. |
| 5 | [logic/doorlist.py](server/kbtu/logic/doorlist.py), `undo_checkin`: same revocation during an undo request | `undo_checkin_rechecks_revoked_door_right_under_lock` (2 cases) | **Bug fixed:** access was checked before the transaction, allowing a revoked operator to erase manual attendance. Authorization now runs under the write lock; denied undo preserves attendance and awards. |
| 6 | [logic/evreports.py](server/kbtu/logic/evreports.py), `mark`: author or subject withdraws feature consent before the write lock | `report_mark_cannot_outlive_consent_withdrawal` (2 cases) | Denies the write with the appropriate consent error; no report or mark is created. Explicit reacceptance permits it. No bug found by inspection. |
| 7 | [logic/account/consents.py](server/kbtu/logic/account/consents.py), `accepted`: manual student records, obsolete explicit acceptance and a suffixed current policy | `policy_acceptance_requires_verified_or_explicit_consent` (5 cases) | A manually supplied student row cannot establish policy acceptance; verified or explicit current acceptance works. Accepting does not verify the student. No bug found by inspection. |
| 8 | [logic/account/deletion.py](server/kbtu/logic/account/deletion.py), `delete_due`: cancellation after selecting the due batch but before locking | `deletion_cancelled_after_batch_selection_keeps_account` | The real `keep_me` action wins; account data stays, photo-deletion preference clears, and no erasure audit or journal is written. No bug found by inspection. |
| 9 | [logic/account/deletion.py](server/kbtu/logic/account/deletion.py), `delete_due`: one journal failure among multiple due accounts | `deletion_batch_failure_rolls_back_one_account_and_continues` (2 cases) | Failure before or after the healthy account rolls back the failed account's data, presidency transfer, handover notification and file cleanup marker. The other account finishes; retry completes the failed account once. No bug found by inspection. |
| 10 | [logic/appeals.py](server/kbtu/logic/appeals.py), `act` on both desks, and `solved_add`, `solved_delete`, `solved_restore`: desk grant revoked before locking | `appeal_writes_recheck_revoked_desk_grant` (5 cases) | **Bug fixed:** all four operations authorized before their transaction. Revoked staff could answer/close appeals or change public solved entries. Authorization now runs under the write lock; rejection leaves records, audit and notifications unchanged, and regrant permits the operation. |

Existing tests covered replacement success and stale receipt IDs, serial donation
decisions, serial revocations, ordinary deletion cancellation and single-account
journal failure. The new tests specifically exercise the missing failure/interleaving
branches. Deterministic interleavings use the existing `helpers.racing` hook to commit
a change immediately before the operation acquires its write lock; they are not
thread-scheduling stress tests.

## Additional identified gaps left for follow-up

These lower-priority scenarios also lacked a focused assertion in the inspected tests.
They are not reported as confirmed bugs and are outside this ten-group patch.

| Server path | Missing assertion | Nearest existing coverage |
| --- | --- | --- |
| `logic/account/consents.py::consent` | Repeating current acceptance preserves both original acceptance timestamps. | `test_account::test_consent_again` checks versions and admission markers. |
| `logic/receipts.py::review_receipt` | The organizer loses membership or the custom events right immediately before locking; no payment decision or seat change follows. | `test_cohosts::test_paid_receipts_stay_with_the_host` checks static access. |
| `logic/donations.py::review` | Founder authority is revoked between request authentication and acquiring the write lock. | `test_sponsor::test_receipts_and_amounts_are_private_even_from_other_staff` checks static access. |
| `logic/donations.py::add_manual`, `remove_manual` | Failure after a derived medal update restores the manual ledger entry and audit together. | `test_sponsor::test_admin_donation_add_by_hand_grants_the_medal_shown_by_default` checks successful add/remove and duplicate protection. |

This is a bounded audit of the requested risk areas, not an exhaustive repository-wide
branch-coverage measurement.

## Validation and delivery

- Python AST parsing passed for the new test file and both changed production modules.
- `git diff --check` passed. No test suite, individual spec or build was run locally.
- An independent security agent reviewed the test fixtures, schema assumptions,
  rollback assertions and authorization changes, finding no blocking issue by static
  inspection. Its additional handover-notification assertion was incorporated.
- Seven cases target the two bug families (two undo cases and five appeal cases).
  Inspection of the original implementations shows they would permit the operation
  instead of raising `forbidden`; no executed red/green result is claimed.
- CI must execute `server/tests/test_risky_paths.py` and the repository's normal PR
  checks. Runtime results remain pending.
- Git metadata is read-only in this environment; `git fetch origin main` failed while
  opening `FETCH_HEAD`. The supplied clean worktree already matched cached
  `origin/main`. Changes are left here, uncommitted, for the orchestrator.
- Nothing was pushed or merged. The orchestrator controls any merge after the talk.

## Suggested PR text

Title: **Cover ten risky server paths and recheck revoked permissions under lock**

Body:

Revoking a door operator or appeal-desk grant while a request waited for the database
write lock could still allow a manual check-in undo or appeal mutation. Move those
authorization checks inside their transactions, including solved-entry add/delete/restore.

Add 24 focused cases across ten risk groups covering receipt and donation rollback,
check-in permissions, policy and report consent, and account-deletion cancellation and
failure isolation. `TEST-GAPS.md` maps every path to its test and records remaining gaps.

Validation: Python syntax parsing and diff whitespace checks passed; independent
security review completed. Tests and builds intentionally deferred to CI. Do not merge;
the orchestrator will handle release timing after the university presentation.
