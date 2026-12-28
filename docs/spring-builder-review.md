# Spring builder round three

PR #1481 remains on hold; switch off by default. No screens or published policy changes.
The second review's findings are addressed below by removal or regression coverage written for CI.
These are implementation closures, **not claims that tests passed**. Tests below are in
`server/tests/test_spring.py`, except the existing solver suite.

| Finding | Closure and evidence |
| --- | --- |
| H1 — dated bot uploads | Removed two-term storage, selection and automatic refusal. Bot code and ordinary upload inference match `origin/main`; no second destination exists. Existing `test_schedule.py` exercises bot uploads and callbacks. |
| H2 — stale correction deletes spring | Removed the second timetable. Applied rows' `exact_end` marker also prevents them being mistaken for the portal upload an old correction takes back. `test_stale_bot_correction_cannot_remove_builder_week` exercises the actual callback with switch off/on and identical slots. |
| H3 — public catalogue abuse | No student teacher field or stored teacher value; only university imports supply it. Group/room labels allow at most six digits. Three new options per course/day; official provenance and ordering. `test_bad_meeting_fields`, `test_public_labels_are_short_strict`, `test_official_import_preserves_hidden_reports_and_course_quota`, `test_catalogue_filtered_and_unfiltered_paging`. Existing solver tests reject >12 options and bound search. |
| M1 — deletion erases hidden week | Removed the hidden second week. Apply replaces all saved rows; existing deletion again erases exactly the one saved week. `test_plan_main_spare_private_whole_groups_and_apply`. |
| M2 — legacy term rollover | No parallel spring rows before the student's switch day. Whole-week replacement includes null-term rows. `test_apply_waits_for_own_term_and_replaces_legacy_week` covers the preceding day and midnight for the student's calendar. |
| M3 — inherited course title | Builder inserts fresh classes with no stored translations and never calls portal `_merge`. `test_stale_bot_correction_cannot_remove_builder_week` also replaces a differently titled Russian class sharing its place/instructor and checks fresh names. |
| M4 — official ID redirected | IDs survive only for the same term/course/label/kinds; ambiguous existing or in-file claims reject the whole file. `test_ambiguous_official_file_leaves_ids_and_plans_unchanged`, `test_import_refuses_to_merge_different_official_groups`, `test_official_id_and_precedence_require_same_kinds`, `test_import_rejects_conflicting_duplicates_atomically`. |
| M5 — import resets hiding/quota | Imports preserve hidden status, contribution links, timestamps and report rows. No variant deletion or promotion-driven quota reset. `test_official_import_preserves_hidden_reports_and_course_quota`. |
| M6 — stale plan overwrites choices | Required expected revision covers every subjects/main/spare save; checked and incremented under the writer lock. `test_plan_save_rejects_stale_main_spare_and_subjects`. |
| M7 — global export/import writes | Removed export sweep; account-scoped reads omit expired rows. Removed import merging/remapping entirely, so it performs zero plan rewrites rather than repeated passes. `test_export_is_read_only_and_startup_erases_overdue_with_switch_off`; official ID tests keep selections unchanged. |
| M8 — restoration test lacks journal | Test now calls `helpers.delete_now`, checks the completed-deletion hash in the durable journal, then opens the snapshot while off. `test_first_personal_plan_write_deletes_and_replays_with_switch_off`. |
| L1 — assistant discards academic titles | Removed the shared text filter and its obsolete test. Assistant brief matches main except exact builder ends; ordinary titles are unchanged. |
| L2 — assistant misses hidden spring | Removed the state causing this: apply requires the student's current term and creates the only saved week. Assistant term selection matches main. Calendar-gate and whole-week apply tests cover the prerequisite. |
| L3 — cutoff before writer wait | Contributions, plan saves and apply revalidate inside the write; imports check inside the transaction and before each mutation. `test_cutoff_rechecked_after_waiting_for_writer`. Reports already validate inside their write. |
| L4 — migration cost | Answered by owner: production has 2,394 rows for 193 students, none without a term. No additional measurement requested. Migration remains 368; the now-unneeded timetable term index is removed. |

The shared schedules/bot/assistant diff is limited to exact end times and the builder-only correction guard.
University imports deliberately refuse ambiguous variants rather than merging them; there is no plan remapping
or quota bookkeeping mechanism. Ordinary student behavior stays on main's path.

Policy proposals in English, Russian and Kazakh are under half their previous length by both characters and words.
They match university-only teacher input, private links, operator access, erasure, read-only export and retention.
They remain proposals; publication and the future consent screen are still required before enabling.

Schema was regenerated from the baseline and migration SQL using the standard library and the generator's ordering.
The normal `schema_dump.py` path could not load because this machine lacks `httpx`. This generated the schema only;
no tests, type checks or builds ran.

## Review and unchecked work

The required second-agent static privacy review found a same-label/different-kind official lookup mismatch;
the lookup now uses the import's kind-aware identity and has regression coverage. Final static review found
no further blocking defect after fixing the callback stub and translation regression setup.

Not checked locally: tests, type checks, builds, phone behavior, screenshots, solver frame time or production timing.
No pictures changed. Live PR/CI access failed: the GitHub connector is not connected and the CLI cannot reach
api.github.com. Git staging failed because shared worktree metadata is read-only (`index.lock`). All edits remain
in the requested folder on `spring-a-server`; nothing was committed or pushed. Local `origin/main` remains
`edd9cafa5` (migration 367); the live remote base and CI were not verified. Do not remove the PR's hold.

The diff against local `origin/main` is smaller than the reviewed 1,960 additions / 31 deletions.
The remaining shared schedule and assistant changes are shown directly by the user's requested diff command.
