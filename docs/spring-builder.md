# Spring builder: server and pure logic handoff

Status: implementation only, no screen or visible entry. Keep the PR labelled `hold`.
No published policy text or global consent version was changed. Proposed clauses are in
`server/kbtu/i18n/proposals/spring.{en,ru,kk}.html`; they are not served as the policy. Before enabling, publish the reviewed policy clause
and add the in-feature consent screen in the screen job. Never ask for a portal password or scrape a portal.

## Switch and boundaries

`ENABLE_SPRING_BUILDER=1` is the only new server switch, off by default. Only the exact value `1` enables it.
Off: every `/api/spring` route returns 404 before authentication/body parsing; `/api/me.off` includes
`springBuilder`. No startup requests, menus, UI strings, pictures, or Svelte components were added.
Account deletion, startup/nightly retention, operator moderation and account export continue while off.
`ENABLE_TIMETABLE=0` also blocks plan reads/writes and apply before authentication or body parsing.
The shared catalogue and privacy export do not need the timetable switch.

Term format: `YYYY-spring`. A term is open from November 1 of the preceding year through July 14 of its year
(Almaty). The first term is `2027-spring`; ISE can use the same endpoints from January 5, others January 8.
These are group-selection dates, not a server permission window. Already-past terms cannot be applied to My week.

The rollback boundary is the **first personal builder write**, including a saved empty plan, a report,
a contribution or feature consent, before any apply. An older image lacks deletion/replay handling for the
new non-null personal references. Never return to it after that boundary: keep this image and disable
`ENABLE_SPRING_BUILDER` for emergency shutdown. After apply, older images also mix terms and shorten exact ends.
All student writes are inside the disabled API namespace; import writes require the switch too. Empty builder
tables alone do not impose this boundary. Retain the existing repository rollback limits.

## Data and limits

Migration 368 (provisional until origin/main is rechecked):

- `spring_options`: subject/group/term, meetings JSON, canonical duplicate identity, private nullable
  author, creation time, official provenance and hidden flags. University corrections keep the existing ID. AUTOINCREMENT prevents a deleted ID being reused by an existing saved plan.
- `spring_reports`: one wrong report per option/person, report time. Three distinct other verified students hide a student entry; reports never automatically hide an official entry.
- `spring_plans`: one private row per person/term: selected subject codes, main IDs, spare IDs, last save time.
- `spring_consents`: the feature's own `spring1` consent and time. This is not a new global consent version.
- Existing `schedule_classes`: `exact_end` flag and a `(user_id, term)` index.

All catalogue and plan calls require a currently verified student (`students.manual = 0`), excluding university
staff placeholders and staff-consent rows via `core.is_staff`. App staff with an ordinary student verification
remain eligible. Export returns only the caller's data. All writes reuse `need_current_student` under `db.tx`,
including its verification-generation check. Publishing also reuses the existing Apple first-post Terms gate. First write needs `consent: "spring1"`; later writes reuse that consent.
Authorship is never returned in an option, report, plan or catalogue response. No author detail or reveal route exists.
Export returns only the requesting account's contributions and reports, without account identifiers.

An option is a **whole group**, not a single class: 1..6 meetings, including its lecture/practice/lab. One plan can
select 0..8 distinct subject codes; nonempty main/spare must each contain exactly one whole group for every selected
subject, with no clashes. Empty main or spare is allowed while planning. Apply requires a nonempty main.

Limits: course code 24 ASCII letters/digits/spaces/`.`/`_`/`-` (uppercased); subject input 120 characters; group and room at most 12; teacher 100.
Student submissions require a code in the configured `subjects.json`; the stored title comes from that catalogue
(English, or its first available language). Official imports also use it when the code is known. Unknown official
codes retain the validated file title. No catalogue file means no student submissions. Group labels are uppercase
ASCII alphanumeric segments (1..6, optionally `-` or `/` and 1..5). Rooms are empty, `ONLINE`, or a numeric room
with optional single-letter prefix/suffix and a short hyphenated annex; links and telephone numbers are rejected. Teacher is letters, spaces, apostrophes, hyphens and dotted initials only; empty is allowed.
Controls and hidden formatting characters are rejected. Weekdays are integers 1..6 (Monday..Saturday), times strict
`HH:MM`, start before end. Meetings within a group cannot overlap. Adjacent endpoints do not clash.

Duplicate identity is the term, course code and sorted meeting days/times/kinds. Changing subject wording, teacher,
room or group label cannot clone the same slots. A submission also resolves to an existing official group with the
same term/code/label even if its times differ. Reposting a hidden duplicate cannot restore it.
A university import promotes and corrects matching student rows, clears their author links and unhides them.
If student variants merge, main and spare IDs are rewritten to the surviving ID. Matching is prepared against one
snapshot before writes; an authoritative batch's slot claims take precedence over conflicting student labels. Official groups cannot be silently
merged into one another: ambiguous corrections reject the whole import. The format cannot distinguish separate
groups of one course with exactly the same meetings: conflicting descriptions in one file are rejected for operator
review. No last-record-wins rule. Corrections change the plan review token so apply requires a fresh review.
Review tokens depend only on public option content and availability, never private author metadata.
24 new groups and 40 new wrong reports per person per rolling 86400 seconds; counts come from their own tables under
the write lock. Duplicate requests are idempotent and do not consume a new row. Saving private plans overwrites one
bounded row per active term; it creates no history. Report counts and identities are not public. Hiding is latched;
account deletion removing a report does not unhide the group automatically.

On account erasure: author links are cleared; contributed group descriptions remain without an author until
term cleanup. Own reports, private plans and feature consent are deleted. Other students' saved selections and
review tokens do not change merely because the contributor deleted their account. Authorship is not shown, but
content or outside knowledge may identify a contributor; host/database operators can see private links before erasure.
Classes already copied into someone's My week remain that person's schedule under its existing retention, with no
author link. Today's/tomorrow's classes may enter the existing assistant path; timetable fields are stripped of
contacts using the assistant's own contact filter before entering its brief and contact allowlist.

At midnight July 15 (Almaty), term reads/writes are closed. The nightly sweep removes that term's options, reports
and plans; every startup (including restoration) sweeps overdue data before serving, even with the switch off.
Exports and operator moderation also sweep before reading, so missed cleanup cannot expose expired data there.
Physical deletion during downtime waits until startup; this is not a promise of erasure while the machine is off.
Consent lasts until account deletion. My week keeps its existing cleanup (14 days after the student's term ends).
Backups follow the existing policy's retention, and restored expired data is swept before serving.

## HTTP API examples

Use the app's normal authenticated request helper. Responses are no-store. All example people/classes are synthetic.
The option below is called `O` in the following examples; substitute the whole object, not the string `O`.

`POST /api/spring/options` body:

```json
{"term":"2027-spring","code":"MATH101","subject":"Catalogue Algebra","group":"A","consent":"spring1","meetings":[{"weekday":1,"begins":"09:00","ends":"10:00","kind":"lecture","room":"305","teacher":"Teacher Example"},{"weekday":3,"begins":"11:00","ends":"12:00","kind":"practice","room":"305","teacher":"Teacher Example"}]}
```

200 new answer (`O` is the nested `option`):

```json
{"created":true,"option":{"id":1,"term":"2027-spring","code":"MATH101","subject":"Catalogue Algebra","group":"A","meetings":[{"weekday":1,"begins":"09:00","ends":"10:00","kind":"lecture","room":"305","teacher":"Teacher Example"},{"weekday":3,"begins":"11:00","ends":"12:00","kind":"practice","room":"305","teacher":"Teacher Example"}]}}
```

200 duplicate: `{"created":false,"option":O}`. A hidden duplicate gives 409 `{"error":"conflict","message":"hidden"}`.

`GET /api/spring/options?term=2027-spring&code=MATH101&after=0`:

```text
200 {"options":[O],"next":null}
```

`code` is optional (all subjects in the term); `after` is a nonnegative ID cursor. A page holds at most 100 groups.
A non-null `next` (for example 100) means fetch `after=100`. No results: `{"options":[],"next":null}`.

`POST /api/spring/options/1/wrong` body `{"consent":"spring1"}`:

```json
{"reported":true,"hidden":false}
```

For a student entry, the third distinct reporter receives `{"reported":true,"hidden":true}`. A retry from the same reporter is idempotent.
A new report on a hidden/unknown option returns 404. Reporting one's own option returns 400 `own_option`.

`PUT /api/spring/plan?term=2027-spring` body:

```json
{"subjects":["MATH101"],"main":[1],"spare":[],"consent":"spring1"}
```

`GET /api/spring/plan?term=2027-spring` and the PUT response have the same shape:

```text
200 {"term":"2027-spring","subjects":["MATH101"],"main":[1],"spare":[],"options":[O],"invalid":[],"review":"<64 hex characters>","replace":null,"consent":true}
```

No plan yet: empty subjects/main/spare/options/invalid, a review hash, the current replacement token or null, and the
actual consent boolean. Hidden or deleted saved option: its ID appears in `invalid`, its content is absent from
`options`. A plan with a clash returns 409 `{"error":"conflict","message":"clash","subjects":["MATH101","CS101"]}`.
Plans never include another student's selections.

`POST /api/spring/apply?term=2027-spring` body:

```text
{"review":"<review from the plan the student saw>","replace":null}
```

200 answer:

```json
{"applied":true,"term":"2027-spring","classes":2}
```

If spring rows already exist and the caller has not confirmed their token:

```text
409 {"error":"conflict","message":"replace_spring","replace":"<64 hex characters>"}
```

Show a replacement confirmation **before** resending with that exact token. Do not silently retry the conflict.
GET plan also returns the token early so the screen can ask first. The server checks it again under the write lock.
A changed main plan or selected group content gives 409 `{"error":"conflict","message":"review_plan"}`: reload and let the student review it.
An invalid/hidden group gives 409 `unavailable_option`. Spring writes use `save_schedule(..., term=..., scoped=True)`;
fall rows stay byte-for-byte intact. Legacy null-term rows belong to the current term for confirmation and replacement.
A later fall portal refresh preserves spring rows, regardless of source. With two saved terms, all automatic uploads
are refused without writing, including dated pages; the student must choose the destination (the bot keeps its existing term-choice response); an explicit choice replaces only its
destination. Matching and deletion are rechecked against both saved terms under the write lock. One saved term
keeps the existing main-branch import/correction behavior. Null-term rows never establish a page's inferred term. My week shows the
current term if stored, otherwise the nearest future one, never a mixture. Exact builder end times stay exact.

`GET /api/spring/export` (all four new tables, only mine):

```text
200 {"options":[{...O,"hidden":false,"createdAt":1798416000}],"reports":[{"option_id":2,"created_at":1798416000}],"plans":[{"term":"2027-spring","subjects":["MATH101"],"main":[1],"spare":[],"updatedAt":1798416000}],"consent":{"version":"spring1","at":1798416000}}
```

This base has no general account-export endpoint to extend. The feature export and reusable
`spring.export_account(con, uid)` cover every new table; the operator export below works while the switch is off.

Common errors (existing API envelope):

| HTTP | Example |
| --- | --- |
| 400 | `{"error":"bad_input","message":"teacher_name"}` |
| 401 | `{"error":"need_student","message":""}` |
| 403 | `{"error":"forbidden","message":"spring_consent"}` |
| 404 | `{"error":"not_found","message":""}` |
| 409 | `{"error":"conflict","message":"unavailable_option"}` |
| 429 | `{"error":"rate_limited","message":"spring_add"}` |

Other validation messages: `text`, `code`, `term`, `meetings`, `meeting`, `time`, `group_clash`, `subjects`, `options`,
`main`, `replace`, `after`. Wrong-report quota uses `spring_wrong`. Follow the existing auth flow for auth errors.
Feature consent uses `spring_consent`, so the ordinary policy sheet cannot intercept it. Unknown student course
codes use `unknown_code`; invalid short labels use `group`/`room`. Localize these within the eventual lazy screen; add no words to the start chunk.

## Pure solver

From the lazy screen only:

```ts
const { search } = await import('../lib/spring/solver'); // adjust relative path for the screen
const result = search([
  { code: 'MATH101', options: mathGroups },
  { code: 'CS101', options: csGroups },
]);
```

`loadSolver` in `web/src/lib/spring/index.ts` is also available; API types live beside it in `types.ts`.
The build emits a detached `spring-solver` chunk with no startup import/preload. No AI, fetch, storage, worker or DOM.
Inputs must be at most 8 subjects x 12 options x 6 meetings, unique global option IDs and valid times. If the catalogue
has more than 12 groups for a subject, let the student filter/pick up to 12 before searching; never silently discard
options. A solver group is `{id, meetings}`; full API options are structurally compatible.

Example answers:

```json
{"status":"ok","sets":[[1,3]],"complete":true,"visited":3,"conflicts":[],"missing":[]}
```

```json
{"status":"no_set","sets":[],"complete":true,"visited":0,"conflicts":[{"subjects":["MATH101","CS101"],"unavoidable":true}],"missing":[]}
```

```json
{"status":"limit","sets":[],"complete":false,"visited":20000,"conflicts":[],"missing":[]}
```

```json
{"status":"no_set","sets":[],"complete":true,"visited":0,"conflicts":[],"missing":["MATH101"]}
```

Search returns at most 20 sets by default (caller may request 1..20) and visits at most 20,000 nodes. Pairwise meeting
compatibility is computed once, then integer masks and smallest-domain-first search do the work. On reaching the
result or node budget, `complete:false` means more may exist. If no result was found before cutoff, `limit` must
never be shown as "no timetable exists". Exhaustive failure lists actual overlapping subject pairs; `unavoidable`
means every pair of their groups conflicts. Some impossible problems involve three or more subjects jointly: the
pairs are witnesses, not a claim that one pair alone caused impossibility. Oversized/malformed input throws RangeError.
Sets contain option IDs in the original input subject order; whole groups remain indivisible.

## University-file import and privacy export

Prepare a local UTF-8 JSON array of option request objects (omit `consent`) from a file the university publishes.
This command does not fetch, scrape or authenticate to any site. Do not put official files or personal data in Git.
The input is limited to 8 MiB / 5,000 groups; every group is validated before a transaction writes any row.

```bash
python -m kbtu.admin spring import /private/official-spring.json --dry-run
python -m kbtu.admin spring import /private/official-spring.json --write
python -m kbtu.admin spring export 123
python -m kbtu.admin spring review
python -m kbtu.admin spring hide 123
python -m kbtu.admin spring restore 123
```

Omitting the flag means dry run. Example: `{"dryRun":true,"read":2,"create":1,"update":0,"duplicate":1}`.
Write answer: `{"dryRun":false,"read":2,"create":1,"update":0,"duplicate":1}`. A second write creates zero rows.
Writes require the same server switch. Imported groups have explicit official provenance and no author; they
promote/correct and unhide matching student entries. `update` counts matching groups (including unchanged imports).
Duplicate JSON object keys and conflicting duplicate groups reject dry run and write alike.
Only counts are printed on import; error output never echoes the submitted file.
`review` lists reported/hidden entries with their descriptions, official/hidden state and report count, without
author or reporter IDs. `hide` and `restore` are reversible host operations and work with the switch off; no new
in-app staff endpoint exists. Reports remain for quota/review purposes. Repeated reports are idempotent; a new
report can trigger the threshold again after restoration. Official reports only enter the review list.
Moderation descriptions and exports are operator data: deliver privately, never into ordinary logs or Git.
Account export is operator-only on the host and prints the same export shape; deliver it privately, never to logs/Git.

## Verification and release gates

No local tests, type checks or builds are authorized. Tests are in `server/tests/test_spring.py`, the deployment-switch
suite, and `web/src/lib/spring/solver.test.ts`. They cover new/duplicate/wrong/caps/off/student/consent/validation,
private main/spare, whole groups, source/destination revision checks, fall preservation, exact ends, export/deletion,
retention, concurrent duplicates, dry-run import, one/no set, joint impossibility and bounded 8x12 search.

Before release: re-fetch origin/main and renumber migration if 368 has been taken;
push spring-a-server and read CI (including size) on the existing PR #1481, retaining `hold`. No intentional picture change occurred,
so snapshots need no refresh. Screen verification and in-feature consent text belong to the screen job.


## Migration cost and round-two evidence

Migration 368 adds four empty tables and their indexes, adds `exact_end INTEGER NOT NULL DEFAULT 0`, and
builds the `(user_id, term)` timetable index. It does not rebuild, copy, delete or backfill timetable rows.
The unnecessary `CHECK` on the added column was removed: SQLite otherwise reads every existing row to validate
that constraint ([SQLite ADD COLUMN](https://www.sqlite.org/lang_altertable.html#altertabaddcol)). The server writes
only `int(scoped)` (0 or 1); old inserts receive 0. The new empty-table checks remain.

For about 200 people's timetables, work on the populated timetable is one index build over the stored class rows,
not 200 operations: for example, 30 classes per person means approximately 6,000 index entries. That row count is
an illustration, not a measured production count or timing. The existing full-database pre-migration backup still
runs and may dominate time/disk use; the startup lock and deployment's 120-second grace period are unchanged.
No production timing or disk-headroom evidence was collected here. Keep that release check pending.

Filtered catalogue reads now use exact term/code/hidden predicates with the subject index; unfiltered paging uses
a separate `(term, hidden, id)` index. Plan writes still replace a single bounded row without history; no new rate
counter was added. The existing authenticated request controls remain; a dedicated plan throttle can be added only
if measured traffic warrants it.

The detailed finding-to-change-to-test table and unverified release checks are in
[spring-builder-review.md](spring-builder-review.md). No local tests, type checks or builds were run.
