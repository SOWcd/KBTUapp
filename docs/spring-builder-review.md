# Spring builder round-two review fixes

All fourteen findings are real; none is dismissed. Changes continue the existing work on
`spring-a-server`, PR #1481. Keep the PR on hold and the builder switch off by default.
No screens, images, published policy, global consent version or TypeScript were changed.

The table names regression tests written for CI, not results from local execution.
Unless specified otherwise, tests are in `server/tests/test_spring.py`.

| Finding | What changed | Regression test(s) |
| --- | --- | --- |
| H1 | With two saved terms, automatic portal uploads refuse without writing, including dated pages. Explicit selection replaces only its destination. Both saved terms are rechecked under the transaction. Single-term import/correction behavior remains. | `test_changed_autumn_page_in_january_preserves_both_terms_with_switch_off` (undated, autumn dates, fresh spring dates); `test_upload_rechecks_both_terms_under_write_lock` (including no alternative term); `test_undated_page_with_two_terms_stays_ambiguous_without_adjacent_calendar` |
| H2 | Official provenance and precedence; catalogue titles for known codes; descriptive edits cannot clone meeting slots. Imports correct existing IDs, clear authors, unhide, and rewrite merged main/spare references. A student variant cannot block an official correction; the official ID survives. Conflicting official identities reject atomically. | `test_official_corrects_wording_keeps_plan_and_survives_author_deletion`; `test_student_variant_cannot_block_official_correction`; `test_import_joins_student_variants_and_keeps_both_saved_selections`; `test_official_batch_slot_claims_win_over_student_labels`; `test_import_refuses_to_merge_different_official_groups` |
| H3 | Student codes must exist in the configured subject catalogue; titles come from it. Short strict group/room forms and existing teacher validation constrain public text. Host moderation can hide/restore descriptions. The assistant's existing contact filter removes contacts from timetable fields before brief/allowlist construction. | `test_subject_must_be_known_and_uses_own_catalogue`; `test_public_labels_are_short_strict`; `test_bad_meeting_fields`; `test_reports_spare_official_and_cli_restores_student_entries`; `server/tests/test_assistant_facts.py::test_timetable_text_never_authorizes_assistant_contacts` |
| H4 | Handoff places rollback boundary at the first personal write, including an empty saved plan/consent. Emergency shutdown keeps this image and disables the switch. New-image deletion and startup replay work while off. | `test_first_personal_plan_write_deletes_and_replays_with_switch_off`; `test_off_absent_before_auth_or_body` |
| M1 | Null-term legacy rows cannot establish upload provenance; explicit page dates retain precedence. Display/cleanup still assign legacy rows to the current term. | `test_legacy_match_never_overrides_dated_spring_page` |
| M2 | Replacement hashes and scoped deletion use the same destination-week selector, including legacy rows displayed in that term. | `test_legacy_destination_requires_confirmation_and_is_replaced` |
| M3 | Reports cannot automatically hide official records. Host CLI provides review, hide and restore while off; saved plans become usable on restoration. | `test_reports_spare_official_and_cli_restores_student_entries` |
| M4 | Account erasure clears authorship independently; shared descriptions and other students' selections persist until term cleanup. Review hashes exclude author metadata. Proposed policies explain retention and anonymity limits. | `test_account_export_erasure_and_retention`; `test_official_corrects_wording_keeps_plan_and_survives_author_deletion` |
| M5 | Existing timetable middleware also gates plan reads/writes and apply. | `test_timetable_switch_blocks_destination_and_apply` |
| M6 | Startup sweeps after deletion replay and before serving, including restored databases and switch-off. Exports and moderation sweep before reading. Term APIs close at the cutoff. Policy describes downtime honestly. | `test_overdue_erasure_before_export_or_startup_with_switch_off`; `test_account_export_erasure_and_retention` |
| M7 | Existing current-verification and first-post Terms checks are reused. University staff placeholders are excluded. Feature consent errors use `spring_consent`, distinct from ordinary policy consent. | `test_stale_verification_cannot_write_or_record_consent` (all four writes); `test_staff_placeholders_and_first_post_terms`; `test_guest_manual_student_and_consent` |
| L1 | Migration 368 removes the unnecessary added-column CHECK scan. No timetable rebuild/backfill; only the populated timetable index needs building. Full-database pre-migration backup remains. | `server/tests/test_migrations.py::test_spring_migration_preserves_two_hundred_timetables` (6,000 synthetic rows; functional, not a timing benchmark) |
| L2 | Filtered/unfiltered catalogue queries are separate, with matching indexes. Private plan saves remain one bounded row without history; no speculative rate-counter mechanism added. | `test_catalogue_filtered_and_unfiltered_paging`; existing `test_empty_selection_and_plan_bounds` |
| L3 | Duplicate JSON keys and conflicting duplicate identities/labels reject dry-run and write before mutation. Exact duplicates remain idempotent. | `test_import_rejects_conflicting_duplicates_atomically`; `test_official_import_dry_run_atomic_and_same_table` |

## Migration and policy

For roughly 200 people's timetables, the populated-table work is an index over class rows:
30 rows each would mean about 6,000 entries. This is illustrative, not a production row count.
Four new tables start empty. Removing the added-column CHECK avoids its validation scan;
there is no destructive rebuild. The existing whole-database backup may dominate time and disk.
Production timing, available disk space and the 120-second startup grace margin remain unmeasured.

`schema.current.sql` was regenerated from the frozen baseline and all migrations using SQLite
and the same sqlite_master ordering as `tools/schema_dump.py`. The normal script could not
load because the local Python lacks `httpx`; a standard-library-only generation supplied the artifact.
No tests, type checks or builds were executed.

Proposed clauses and in-feature consent in `server/kbtu/i18n/proposals/spring.{en,ru,kk}.html`
cover the actual eligible audience, shared descriptions, private links, operators, moderation,
author-link erasure, retained anonymous descriptions, July cleanup/startup restoration and assistant use.
These files are proposals only; the published policy is unchanged. Approval and publication,
and the future in-feature consent screen, remain prerequisites to enabling.

## Review and unchecked work

An adversarial second-agent static review required by AGENTS.md identified two remaining edges:
a student blocking an official correction, and a second saved term appearing after an inference
with no alternative term. Both were corrected with regression coverage as listed above. Final static re-review found no
further blocking defect in the reviewed paths; this is not a substitute for CI.

No local tests, type checks, builds, phone checks, screenshots or performance benchmarks ran.
CI results for these edits are unavailable because the edits could not be committed or pushed.
Git staging failed: the shared worktree metadata is read-only (`index.lock`). Fetch also failed
on read-only `FETCH_HEAD`; a read-only remote lookup failed because GitHub DNS was unavailable.
All edits remain in the requested folder and branch. No replacement checkout or PR was created.
Local `origin/main` is `edd9cafa5` and ends at migration 367, so 368 is retained provisionally.
Confirm the remote migration number and run/read CI before removing the PR's hold.
