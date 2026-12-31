# Spring builder

Off by default: `ENABLE_SPRING_BUILDER=1` is the only opt-in;
otherwise every `/api/spring` route returns 404 before authentication/body parsing and `/api/me.off` includes
`springBuilder`. `ENABLE_TIMETABLE=0` also blocks plan reads, saves and apply. Deletion, export on the host,
moderation and retention work while the builder is off.

Proposed policy and feature consent: `server/kbtu/i18n/proposals/spring.{en,ru,kk}.html`. They are not published.
Publish the approved policy before enabling. Global consent is unchanged. Never request a portal password or fetch a portal page.

Words: a course's set of meetings is a **stream** (Russian "potok", Kazakh "agyn"); "group" is said only of language courses.
Students add subjects and their streams themselves; one adds and everybody sees it. The API keeps the field name `group`.

## The screen

Look A (the week as a board), `web/src/screens/spring`, a lazy chunk. The only way in is one row in my timetable
(`WeekSheet`), shown while the switch is on and I am a student; `startapp=sp` opens it too. Nothing in the start bundle
beyond `sheets.spring`. `lib/spring/look.svelte.ts` is its state over a Source; `lib/spring/live.ts` is the Source over
`/api/spring`. Its first screen is the feature's own consent, sent with the first write.

- Saves queue one at a time with the revision they were made from; the reply is the saved plan. A 409 `plan_revision`
  reads the plan again: fields this screen changed since its last read keep its values, the others take the server's,
  then it saves once more and says so.
- Apply waits for the queue, reads the plan again (review, replace, `from`), asks before replacing a timetable, and asks
  again on every 409 `replace_week` (never a silent retry). `review_plan` / `unavailable_option` reload the plan.
- Each refusal has its own line (quota, sign-in, policy, `spring_consent`, hidden stream).
- Send to a friend: `startapp=sp_<ids>`, the main week's stream ids in base 36 joined by `-` (at most 8 x 6 characters,
  within the 64-character limit), shared through Telegram's own share link. No name and nothing stored; the friend's
  screen reads the streams by id and is titled "a friend's week".
- The Forum: a row to the subject's card (and its review count) only where the app's subject cards are on.
- Streams set aside on a phone are kept only on that screen (`off`, a marked shortcut).
- e2e: `qa.py --spring` seeds a catalogue and made-up streams; flows in `web/e2e/spring.spec.ts`, pictures of every
  state in `web/e2e/spring-snap.spec.ts` (ux artifact `spring/`), a film in `spring-film-snap.spec.ts`.

## One saved week

A student has one saved week, as on main. A private builder plan is not another timetable.
Apply requires `account.schedules.my_term(student) == plan.term`, checked inside the write transaction.
The existing calendar decides the student's own switch day: January 8 for ordinary bachelor's students,
January 4 for ISE bachelor's students (classes start before January 5 planning); other cohorts use their own dates.
Before that day, apply returns HTTP 409 `{"error":"spring_not_started","message":"","from":"2027-01-08"}`.
The plan and timetable stay unchanged. A term that is no longer current gives 409 `conflict` / `term`.

Apply replaces **all** saved classes after the existing replacement confirmation, including any old or null-term rows.
Its replacement token covers every saved row. Each new class starts with its own title and no inherited translations.
Builder end times remain exact; portal rows retain their ten-minute adjustment. A bot correction whose message
predates (or shares a second with) the applied week cannot replace it, even in the same term or with different slots. A newly sent portal page still replaces it; later correction messages work normally.
The bot compares effective ends against builder classes, so a ten-minute shortening counts as a change.
Portal-to-portal comparison stays unchanged, with either switch setting.

## Data and limits

Migration **368** added `exact_end INTEGER NOT NULL DEFAULT 0` and four tables.
Additive migration **369** adds the report round on options/reports, `applied_at` on classes, and a per-account
`schedule_revision`. Insert/update/delete triggers advance the revision; no second timetable, rebuild or backfill.
Older applied rows without a timestamp conservatively refuse correction buttons; fresh uploads still work.

- `spring_options`: whole groups, public descriptions, official/hidden flags, private nullable author and creation time.
- `spring_reports`: one report per option/student and its time.
- `spring_plans`: private subjects, main/spare IDs, increasing revision and last save time per account/term.
- `spring_consents`: separate `spring1` consent and time, retained until account deletion.

A term (`YYYY-spring`) is open from November 1 before it through July 14, Almaty time. All student writes recheck
current verification and term eligibility under the write lock. University staff accounts are excluded; verified
student accounts with app staff duties use the same interface. Publishing also checks the existing Apple Terms gate.
Every write first requires the current global policy under the write lock, including students who already accepted
`spring1`; an older policy gives 403 `forbidden` / `consent` without storing anything.
First write also needs `consent: "spring1"`; a missing feature consent gives 403 `forbidden` / `spring_consent`.

One option has 1..6 meetings. A plan has 0..8 distinct courses; nonempty main/spare each select one whole group
per course without clashes. Empty selections are allowed while planning. Apply needs a nonempty main.
Student course titles come from configured `subjects.json`; unknown codes give `unknown_code`. Unknown official
codes may keep the university file's title; contact links, handles and phone numbers are refused.
`ENABLE_FORUM=0` leaves the builder's configured catalogue available while subject cards stay disabled.
Student meetings have **no teacher field**, including in storage. Only an official file can supply a teacher (up to 100 characters).
Group/room labels are short ASCII forms with at most six digits total, excluding phone numbers. Codes: up to 24
ASCII letters/digits/spaces/`.`/`_`/`-`; titles: 120; labels: 12. Controls/hidden formatting are refused. Days: 1..6;
times: `HH:MM`, start before end. Touching endpoints are allowed, internal overlaps are refused.

A student can add **three new options per course per rolling 86400 seconds**, and make 40 new reports across courses.
Counts use their own tables inside the write transaction. Duplicate retries create no row. Slot identity includes
term/course/days/times/kinds; changing descriptions alone cannot clone it. Official entries take precedence for the
same term/course/group label/kinds. Catalogue responses expose `official` and list official entries first.
Three distinct other students' reports hide a student option. Reports never automatically hide official entries.
Host hide/restore preserves reports and quotas. Only new reports in the round started by the last restoration count
towards hiding; three distinct new reporters are needed again. Duplicate reports remain idempotent across rounds.

Account erasure deletes private plans, reports and feature consent, and clears contribution links. Shared descriptions
and other students' selections remain. No author/report identity is returned publicly. Host/database operators can
see private links; hiding authors does not guarantee anonymity. Applied classes follow normal timetable retention
and assistant processing. Assistant feedback captures an answer-specific timetable revision before reading facts,
then checks it under the feedback write lock. If classes changed, only the vote is kept, never the question/answer
text. This also covers ordinary portal re-uploads, deletions, changes during generation, and legacy answers whose
revision is unknown. Unchanged weeks retain the existing class/room redaction. No extra timetable is stored.

At July 15, term access closes. Nightly and startup cleanup erase expired options, reports and plans even while off;
startup also handles restored backups before serving. Export only reads the caller's unexpired rows and consent;
it performs no sweep. Host moderation can sweep. Downtime erasure waits for startup. Existing backup rules apply.

## API handoff

Use normal authenticated, no-store requests. `GET /api/spring/courses` gives `{term, courses:[{code, names}]}`: the term
open today (null from July 15 to October 31) and the catalogue's codes (`SUBJECTS_FILE`, empty without it). Example student option for `POST /api/spring/options`:

```json
{"term":"2027-spring","code":"MATH101","subject":"Algebra","group":"A","consent":"spring1","meetings":[{"weekday":1,"begins":"09:00","ends":"10:00","kind":"lecture","room":"305"}]}
```

Response: `{created, option}`; option contains `{id, term, code, subject, group, official, meetings}`.
A duplicate returns `created:false`; a hidden duplicate gives 409 `conflict` / `hidden`.
`GET /api/spring/options?term=2027-spring&code=MATH101&after=0` returns `{options, next}` with at most 100 rows.
`code` is optional. Pass the returned ID cursor as `after`; official entries precede student entries across pages.
`ids=1,2,3` (at most 8) instead returns those visible streams of the term: a friend's shared week.
`POST /api/spring/options/:id/wrong` with optional first-write consent returns `{reported:true, hidden}`.
Own-option reports fail; duplicate reports are idempotent. Quotas give 429 `rate_limited` / `spring_add` or `spring_wrong`.

`GET /api/spring/plan?term=2027-spring` returns:

```text
{term, subjects, main, spare, options, invalid, revision, review, replace, from, consent}
```

`invalid` lists hidden/missing saved IDs. `from` is my own first day of the term while it is ahead, else null. An absent plan has empty selections and `revision:0`.
`PUT /api/spring/plan?term=2027-spring` takes `{subjects, main, spare, revision, consent?}`.
Send the revision the edit was made from. A successful save increments it; a stale request gives 409
`conflict` / `plan_revision`, without overwriting newer subjects/main/spare. The screen reloads and reconciles (above).

`POST /api/spring/apply?term=2027-spring` takes `{review, replace, consent?}` and returns `{applied:true, term, classes}`.
`review` covers main selections and their current public content/availability. Changes give 409 `review_plan`;
hidden/missing options give `unavailable_option`. Spare-only edits do not change the main review token.
`replace` is null only when no timetable rows exist. Otherwise the screen must ask for replacement confirmation
before sending the exact token returned by GET plan. A changed destination gives 409 `conflict` / `replace_week`
with the new `replace`. Never silently retry. Both checks and the calendar gate run inside the write transaction.

`GET /api/spring/export` returns only the caller's `{options, reports, plans, consent}`. The reusable
`spring.export_account(con, uid)` also serves host exports while off; this base has no general account export API.
Other errors use the existing envelope: 400 `bad_input`, 401 `need_student`, 404 `not_found`.
Type-only contracts are in `web/src/lib/spring/types.ts`.

## University files and host tools

Supply a local UTF-8 JSON array of option objects; official meetings may include `teacher`. No network fetch.
Limit: 8 MiB, 5,000 groups. Duplicate JSON keys and conflicting identities in the file reject the whole batch.

```bash
python -m kbtu.admin spring import /private/groups.json --dry-run
python -m kbtu.admin spring import /private/groups.json --write
python -m kbtu.admin spring review
python -m kbtu.admin spring hide 123
python -m kbtu.admin spring restore 123
python -m kbtu.admin spring export 123
```

Dry run is the default. Writes require the builder switch. Output is counts only; errors do not echo the file.
An ID is kept only for the same term, course, label and set of class kinds. Times/rooms/official teacher may change.
Only conflicting official records refuse an otherwise valid file, in both dry run and write. Official slot identities
are separate from student identities. Student variants, slot claims and hidden options cannot block publication:
a new official row is published without changing student rows or their saved main/spare references, reports or quotas.
Existing official rows keep their IDs, hidden status, attribution, timestamps and reports when updated. Imports never
merge/delete variants or rewrite plans. Only explicit host restore unhides. New official rows have no author;
legacy official rows retain their private contribution link until account erasure. Private exports and moderation
descriptions must never enter ordinary logs or Git.

## Solver and release

Load `web/src/lib/spring/solver.ts` dynamically (or use `loadSolver`), only from the lazy screen.
The pure search accepts at most 8 courses x 12 options x 6 meetings, visits at most 20,000 nodes and returns
at most 20 sets. If more than 12 options exist for a course, the student must narrow them before searching.
Do not feed an oversized catalogue into search or silently discard options. Official entries appear first.
`status:"limit"` is distinct from proven `no_set`; `complete:false` may mean further sets exist. IDs remain in
original course order. No fetching, storage or startup solver import. Phone frame performance is unverified.

Rollback boundary: **the first personal builder write**, including empty plan/consent, contribution or report.
After it, keep this image and disable the switch for emergency shutdown; older images lack erasure/replay for the
new personal references and shorten exact class ends. Preserve existing repository rollback limits.

The feature remains disabled. The proposed policy texts are not published; their approval is a prerequisite for enabling.
Regression coverage is in `server/tests/test_spring_fixes.py`, with existing import expectations updated in
`test_spring.py`, additive migration coverage in `test_migrations.py`, and catalogue configuration coverage in
`test_deployment_switches.py`. No local tests, type checks or builds: CI must pass before release.
