// Guards from the Dec 22 web audit in screen components and helpers (no component test runner here): a regression shows up as
// the guard gone from the source.
import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';

const src = (f: string) => readFileSync(new URL(`../screens/${f}`, import.meta.url), 'utf8');

it('the profile hero lands nothing once it is gone', () => {
  expect(src('profile/heroMotion.svelte.ts')).toMatch(/const land = \(\) => \{ if \(!swing\) return;/);
});

it("the check-in screens' poll sleeps while hidden and a door goes only when it is no longer mine", () => {
  const s = src('club/ScreenSheet.svelte');
  expect(s).toMatch(/setInterval\(\(\) => \{ if \(document\.hidden\) return;/);
  expect(s).toMatch(/volDoor\(id\)[^\n]*e\.code === 'forbidden' \|\| e\.code === 'not_found'\)\) delete doors\[id\]/);
});

it("club chats' reload after Telegram's picker is one timer, cleared on close", () => {
  const s = src('club/OrgChats.svelte');
  expect(s).toMatch(/clearTimeout\(wait\); if \(!document\.hidden\) wait = setTimeout\(load, 1500\)/);
  expect(s).toMatch(/return \(\) => \{ clearTimeout\(wait\);/);
});

it("the profile list's retry button has a name for screen readers", () => {
  expect(src('profile/Me.svelte')).toMatch(/aria-label=\{t\('common\.retry'\)\} onclick=\{retry\}>↻/);
});

it('a staff list of reported chats that failed to load says so, never "no reports"', () => {
  const s = src('admin/ReportedChats.svelte');
  expect(s).toMatch(/\.catch\(\(\) => \(failed = true\)\)/);
  expect(s).toMatch(/\{#if failed\}<EmptyState onretry=\{read\} \/>/);
});

it("the door scanner's card goes as the next guest is asked, and «Admit» is the card's own guest", () => {
  const s = src('club/Scanner.svelte');
  expect(s.match(/busy = true; res = null;/g)).toHaveLength(2); // by code and by name
  expect(s).toMatch(/admit = \(\) => void check\(raw, true\)/);
  expect(s).toMatch(/admit = \(\) => void mark\(d, true\)/);
});

it('a name another helper let in already is a warning, never a second green mark', () => {
  expect(src('club/People.svelte')).toMatch(/if \(r\.result === 'already'\) twice\(r\.at\)/);
  expect(src('club/People.svelte')).toMatch(/p\.theirs = true; twice\(already\)/);
  expect(src('club/People.svelte')).toMatch(/class:on=\{!!x\.at && !marking\.has\(x\.key\)\}/); // green is the server's yes, never the tap's
  expect(src('club/Roll.svelte')).toMatch(/class:ok=\{!!row\?\.how && !asked\.includes\(row\.key\)\}/);
  expect(src('club/Attendees.svelte')).toMatch(/if \(r\.result === 'already'\) \{ haptic\.error\(\);[^\n]*return; \}/);
});

it('a dead check-in code leaves the screen once its lease is over', () => {
  expect(src('club/EventQr.svelte')).toMatch(/dead = setTimeout\(\(\) => \{ if \(q\) q = \{ \.\.\.q, param: null \}; note = sw\('roll\.offline'\); \}, sent \+ /); // from the asking, not the answer
  expect(src('club/Roll.svelte')).toMatch(/dead = setTimeout\(\(\) => \{ if \(sure\?\.param\) \{ sure = \{ \.\.\.sure, param: null \}; offline = true; \} \}, sent \+ 60_000 - Date\.now\(\)\)/);
});

it('two refused taps on the board leave no green mark: a refusal takes its own tap off, never a board from before it', () => {
  const s = src('club/Roll.svelte');
  expect(s).toMatch(/const b = \$derived\(ops\.reduce/);
  expect(s).toMatch(/finally \{ ops = ops\.filter\(\(o\) => o !== op\); \}/);
  expect(s).toMatch(/if \(at === epoch\+\+\) got\(r, sent\);\n\s*else if \(sure && !gone\)/); // an answer that crossed another tap or Finish is never the whole board
});

it("an Undo names the check-in it is of, and an age never lets anyone in", () => {
  expect(src('club/Roll.svelte')).toMatch(/\{ row: r\.key, on, at: r\.at \}/);
  const s = src('club/People.svelte');
  expect(s).toMatch(/undoCheckin\(id, x\.uid!, was\.at\)/);
  expect(s).toMatch(/await marking\.get\(x\.key\);[^\n]*\n[^\n]*\n[^\n]*!x\.at && !now\.manual\) return put\(was\);[^\n]*\n[^\n]*tickPending\(id, x\.pend, null, adult\)/);
  expect(s).toMatch(/menu=\{x\.at && ages \?/); // asked of a guest who scanned in by themselves too
});

it('a bad ticket held in front of the camera is asked about once', () => {
  expect(src('club/Scanner.svelte')).toMatch(/if \(!\/\\bu_\\d\+_\[A-Z2-7\]\{10\}\\b\/\.test\(raw\) && raw === shown && res\?\.result === 'not_found'\) return;/);
});

it('the kept tickets show whatever stopped the browser entry, but a sign-out', () => {
  const entrance = src('WebEntrance.svelte');
  expect(entrance).toMatch(/import type \{ OfflineTicket \} from '\.\.\/lib\/offlineTickets'/);
  expect(entrance).toMatch(/if \(next !== 'signin'\) \{\s+const at = signOuts;\s+const read = await import\('\.\.\/lib\/offlineTickets'\)/);
  expect(entrance).toMatch(/if \(at === signOuts && !session\.revoked && !recovery\.lost\(\)\) kept = tickets; else next = 'signin';/);
  expect(entrance).toMatch(/signOuts\+\+;\s+recovery\.drop\(TICKETS\);\s+if \(kept\.length\) \{ kept = \[\]; view = 'signin'; \}/);
});

it('slot creation and door-link issuance lock before sending, and unlock after failure', () => {
  for (const [file, name, busy, call] of [
    ['club/RoundBoard.svelte', 'addDay', 'addingBusy', 'addSlots'],
    ['club/VolDoor.svelte', 'make', 'making', 'volHand'],
  ]) {
    const s = src(file), body = s.slice(s.indexOf(`async function ${name}()`));
    expect(body.indexOf(`if (${busy}) return;`) >= 0 || body.indexOf(`if (!r || ${busy}) return;`) >= 0).toBe(true);
    expect(body.indexOf(`${busy} = true;`)).toBeLessThan(body.indexOf(`await api.${call}`));
    expect(body).toContain(`finally { ${busy} = false; }`);
    expect(s).toMatch(new RegExp(`(?:loading|disabled)=\\{${busy}\\}`));
  }
});

it('each incoming offer locks independently and stale offers show no error', () => {
  const s = src('forum/Forum.svelte');
  expect(s).toContain('if (answering.includes(c.id)) return;');
  expect(s.indexOf('answering = [...answering, c.id]')).toBeLessThan(s.indexOf('await api.answerOffer'));
  expect(s).toContain('finally { answering = answering.filter((id) => id !== c.id); }');
  expect(s.match(/disabled=\{answering.includes\(c.id\)\}/g)).toHaveLength(2);
  expect(s).toMatch(/loadOffers\(\);\s+return;\s+}\s+fail\(e\)/);
});

it('both Teams editors validate alike and read the API error code', () => {
  expect(src('club/AkoDaySheet.svelte')).toContain('isTeamsLink(link)');
  const desk = src('club/AkoDesk.svelte');
  expect(desk).toContain('isTeamsLink(text)');
  expect(desk).toContain("err.code === 'bad_input'");
});

it('the forum field counts normalized text and headings without UTF-16 input truncation', () => {
  const s = src('forum/Field.svelte');
  expect(s).toContain('bodyLength(text, utf16, prefix)');
  expect(s).toContain('pollOption(o)');
  expect(s).not.toMatch(/<(?:textarea|input)\b[^>]*maxlength=/);
  expect(src('forum/Write.svelte')).toContain('<Field {prefix}');
  expect(src('subjects/Subject.svelte')).toContain('prefix: base ?');
});

it('the event title grows on browsers without field-sizing', () => {
  expect(src('club/EventEditor.svelte')).toMatch(/<textarea[^>]*use:grow[^>]*class="name"/);
});

it("lists search names with the app's matcher (Kazakh letters, Latin spelling, any word order), never a bare substring", async () => {
  const { readdirSync } = await import('node:fs');
  const root = new URL('../', import.meta.url);
  const files = readdirSync(root, { recursive: true, encoding: 'utf8' }).filter((f) => /^(screens|ui)\/.*\.(svelte|ts)$/.test(f) && !f.endsWith('.test.ts'));
  expect(files.filter((f) => /toLowerCase\(\)\.includes\(/.test(readFileSync(new URL(f, root), 'utf8')))).toEqual([]);
  // an event by its club and title together ("ACM hackathon"), its co-host too
  expect(src('afisha/Everything.svelte')).toMatch(/\[e\.title, e\.place, e\.org\.name[^\n]*e\.coHost\?\.name[^\n]*\.join\(' '\)/);
  // reviews: "nothing found" only once the server answered this query
  expect(src('subjects/Subjects.svelte')).toMatch(/saidFor === q\.trim\(\)/);
});
