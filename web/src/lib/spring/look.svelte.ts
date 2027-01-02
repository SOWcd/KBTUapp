// The spring builder's state, for its lazy screen only (screens/spring): the plan as the server keeps it, each
// subject's streams, the weeks the solver finds, and the main and the spare. A Source is the server's calls
// (docs/spring-builder.md, "API handoff"; live.ts); the unit tests pass one from memory.
import { loadSolver, type SearchResult } from './index';
import type { SpringApplyInput, SpringMeeting, SpringOption, SpringOptionInput, SpringPlan, SpringPlanInput } from './types';
import type { SpringWord } from '../i18n/spring';
import { ApiErr } from '../api/errors';

export type Course = { code: string; title: string };
export type Source = {
  /** the term it plans now (null: none open) and the courses a student may name */
  start(): Promise<{ term: string | null; courses: Course[] }>;
  plan(): Promise<SpringPlan>;
  /** a subject's streams, every page */
  options(code: string): Promise<SpringOption[]>;
  /** gives the plan as saved */
  save(input: SpringPlanInput): Promise<SpringPlan>;
  add(input: SpringOptionInput): Promise<SpringOption>;
  wrong(id: number): Promise<void>;
  apply(input: SpringApplyInput): Promise<void>;
};
export type Class = SpringMeeting & { id: number; code: string; title: string; group: string; official: boolean };
export type Traits = { days: number; free: number[]; first: string; last: string; gaps: number };
type Field = 'subjects' | 'main' | 'spare';

const mins = (hm: string) => Number(hm.slice(0, 2)) * 60 + Number(hm.slice(3));
const same = (a: number[], b: number[]) => a.length === b.length && a.every((id) => b.includes(id));
const refused = (e: unknown, code: string, message?: string) => e instanceof ApiErr && e.code === code && (message === undefined || e.message === message);
/** a refusal's own short line */
export function lineOf(e: unknown): SpringWord {
  if (refused(e, 'rate_limited', 'spring_add')) return 'quotaAdd';
  if (refused(e, 'rate_limited', 'spring_wrong')) return 'quotaWrong';
  if (refused(e, 'need_student') || refused(e, 'unauthorized')) return 'signIn';
  if (refused(e, 'forbidden', 'consent')) return 'policy'; // client.ts opens the policy's own sheet too
  if (refused(e, 'forbidden', 'spring_consent')) return 'agreeFirst';
  if (refused(e, 'conflict', 'hidden')) return 'hiddenStream';
  if (refused(e, 'conflict', 'term')) return 'termOver';
  if (refused(e, 'bad_input', 'group')) return 'addBadLabel';
  if (refused(e, 'bad_input', 'room')) return 'addBadRoom';
  if (refused(e, 'bad_input', 'time')) return 'addBad';
  if (refused(e, 'bad_input', 'group_clash')) return 'addClash';
  if (refused(e, 'bad_input', 'own_option')) return 'ownStream';
  return 'failed';
}

export class Builder {
  status = $state<'loading' | 'ready' | 'failed' | 'closed'>('loading');
  /** the feature's own consent: said on the first screen, sent with the first write; nothing is stored before it */
  agreed = $state(false);
  catalogue = $state<Course[]>([]);
  subjects = $state<string[]>([]);
  options = $state<Record<string, SpringOption[]>>({});
  // shortcut: streams set aside are kept on this phone's screen only, the plan has no field for them; store them once it has
  off = $state<number[]>([]);
  main = $state<number[]>([]);
  spare = $state<number[]>([]);
  /** saved streams that were hidden or deleted since */
  gone = $state<number[]>([]);
  found = $state<SearchResult | null>(null);
  /** subjects with more than the solver's 12 streams left: the student narrows them first */
  many = $state<string[]>([]);
  /** my own switch day (YYYY-MM-DD) while it is still ahead, else null */
  from = $state<string | null>(null);
  applied = $state(false);
  /** a line the screen says once: a refusal, a reconciled plan */
  note = $state<{ key: SpringWord; n: number } | null>(null);
  term: string | null = null;
  private plan: SpringPlan | null = null;
  /** what changed here since the plan was last read: kept over another device's save (409 plan_revision) */
  private dirty = new Set<Field>();
  /** counts edits: a save that ends after a newer edit leaves that edit's fields marked */
  private edits = 0;
  private run = 0;
  private queue: Promise<void> = Promise.resolve();

  /** the first load, done or failed */
  readonly ready: Promise<void>;
  constructor(readonly source: Source) { this.ready = this.load(); }

  say(key: SpringWord) { this.note = { key, n: (this.note?.n ?? 0) + 1 }; }
  title = (code: string) => this.catalogue.find((c) => c.code === code)?.title ?? this.options[code]?.[0]?.subject ?? code;
  option = (id: number) => { for (const code of this.subjects) { const o = this.options[code]?.find((x) => x.id === id); if (o) return o; } };
  /** the streams of a subject the weeks may use */
  used = (code: string) => (this.options[code] ?? []).filter((o) => !this.off.includes(o.id));
  /** a kept week whose stream is gone: the subjects it no longer covers */
  holes = (set: number[]) => (set.length && set.some((id) => this.gone.includes(id)) ? this.subjects.filter((c) => !set.some((id) => this.options[c]?.some((o) => o.id === id))) : []);
  is = (set: number[], kind: 'main' | 'spare') => same(set, this[kind]) && set.length > 0;
  /** a subject with streams the student set aside: not "no streams yet", not "every stream" */
  unticked = (code: string) => this.used(code).length < (this.options[code]?.length ?? 0);

  async load() {
    this.status = 'loading';
    try {
      if (!this.term) {
        const s = await this.source.start();
        if (!s.term) { this.status = 'closed'; return; }
        this.term = s.term; this.catalogue = s.courses;
      }
      this.adopt(await this.source.plan(), ['subjects', 'main', 'spare']);
      await Promise.all(this.subjects.map((c) => this.fetch(c)));
      this.status = 'ready';
      await this.search();
    } catch (e) {
      // the failed screen says a plain failure itself; 'failed' is a save's line, and would lie over a friend's week
      this.status = 'failed'; const k = lineOf(e); if (k !== 'failed') this.say(k);
    }
  }
  /** the server's plan, its fields taken where `take` says (the others stay as this screen has them) */
  private adopt(p: SpringPlan, take: Field[]) {
    // a stream once gone stays gone here: a save no longer sends it, so the server stops naming it
    this.plan = p; this.agreed ||= p.consent; this.from = p.from; this.gone = [...new Set([...this.gone, ...p.invalid])];
    if (take.includes('subjects')) this.subjects = [...p.subjects];
    if (take.includes('main')) this.main = [...p.main];
    if (take.includes('spare')) this.spare = [...p.spare];
    for (const f of take) this.dirty.delete(f);
  }
  private async fetch(code: string) { if (!this.options[code]) this.options[code] = await this.source.options(code); }

  /** every week without a clash, from the streams in use; then the kept weeks follow a changed list of subjects */
  async search() {
    const run = ++this.run, codes = this.subjects;
    if (!codes.length) { this.main = []; this.spare = []; }
    if (!codes.length || codes.some((c) => !this.options[c])) { this.found = null; this.many = []; return; }
    const { search } = await loadSolver();
    if (run !== this.run) return;
    const subjects = codes.map((code) => ({ code, options: this.used(code).map((o) => ({ id: o.id, meetings: o.meetings })) }));
    this.many = subjects.filter((s) => s.options.length > 12).map((s) => s.code);
    try { this.found = this.many.length ? null : search(subjects); } catch { this.found = null; }
    // a subject taken away leaves a kept week without its stream; one added: the week that keeps every old stream, if one fits
    // a stream an official update moved into a clash is not kept; a week that cannot be completed keeps what it had
    const fit = (set: number[]): number[] => {
      if (!set.length) return set;
      const found = subjects.map((s) => set.find((id) => s.options.some((o) => o.id === id)));
      const w = this.week(found.filter((id): id is number => id !== undefined)), bad = w.filter((a) => w.some((b) => clash(a, b))).map((a) => a.id);
      const kept = found.map((id) => (id === undefined || bad.includes(id) ? undefined : id));
      if (kept.every((id) => id !== undefined)) return kept as number[];
      const left = set.filter((id) => kept.includes(id) || this.gone.includes(id));
      // a subject still too wide for the solver, or a gone stream the screen names: the week stays until it is fixed
      if (this.many.length || left.some((id) => this.gone.includes(id))) return left;
      try { return search(subjects.map((s, i) => ({ code: s.code, options: s.options.filter((o) => kept[i] === undefined || o.id === kept[i]) })), 1).sets[0] ?? left; } catch { return left; }
    };
    const main = fit(this.main), fitted = fit(this.spare), spare = same(main, fitted) ? [] : fitted; // one week is never both
    if (!same(main, this.main)) { this.main = main; this.dirty.add('main'); }
    if (!same(spare, this.spare)) { this.spare = spare; this.dirty.add('spare'); }
  }
  /** a week to apply or send: one live stream for each subject; else nothing yet */
  whole = (s: number[]) => (s.length === this.subjects.length && this.subjects.every((c) => s.some((id) => this.options[c]?.some((o) => o.id === id))) && !s.some((id) => this.gone.includes(id)) ? [...s] : []);
  /** what the server keeps of a week: its live streams of today's subjects (a part of a week is kept too) */
  private live = (s: number[]) => s.filter((id) => this.option(id) && !this.gone.includes(id));
  private save() {
    this.applied = false;
    // a subject whose streams are still on their way: its own addSubject saves once they are here
    if (!this.agreed || !this.plan || this.subjects.some((c) => !this.options[c])) return;
    this.queue = this.queue.then(async () => {
      if (!this.plan) return;
      const at = this.edits, done = () => { if (this.edits === at) this.dirty.clear(); };
      const send = () => this.source.save({ subjects: [...this.subjects], main: this.live(this.main), spare: this.live(this.spare), revision: this.plan!.revision, ...(this.plan!.consent ? {} : { consent: 'spring1' as const }) });
      try {
        this.adopt(await send(), []); done();
      } catch (e) {
        if (!refused(e, 'conflict', 'plan_revision')) { this.fail(e); return; }
        // another device saved first: its fields win where this screen changed nothing, mine where it did; then once more
        try {
          const theirs = await this.source.plan();
          this.adopt(theirs, (['subjects', 'main', 'spare'] as Field[]).filter((f) => !this.dirty.has(f)));
          await Promise.all(this.subjects.map((c) => this.fetch(c)));
          await this.search();
          this.adopt(await send(), []); done();
          this.say('merged');
        } catch (e2) { this.fail(e2); }
      }
    });
  }
  private fail(e: unknown) {
    if (refused(e, 'forbidden', 'spring_consent') && this.plan) { this.plan.consent = false; this.agreed = false; }
    this.say(lineOf(e));
  }

  agree() { this.agreed = true; if (this.subjects.length) this.save(); }
  private touched(...f: Field[]) { this.edits++; for (const x of f) this.dirty.add(x); }
  async addSubject(code: string) {
    if (this.subjects.length >= 8 || this.subjects.includes(code)) return;
    this.subjects = [...this.subjects, code]; this.touched('subjects');
    try { await this.fetch(code); } catch (e) { this.subjects = this.subjects.filter((c) => c !== code); this.say(lineOf(e)); }
    await this.search(); this.save();
  }
  async dropSubject(code: string) {
    this.subjects = this.subjects.filter((c) => c !== code); this.touched('subjects');
    await this.search(); this.save();
  }
  async toggle(id: number) {
    this.off = this.off.includes(id) ? this.off.filter((x) => x !== id) : [...this.off, id];
    const main = this.main, spare = this.spare;
    await this.search();
    if (this.main !== main || this.spare !== spare) { this.edits++; this.save(); } // set aside here only: no write unless a kept week moved
  }
  keep(kind: 'main' | 'spare', set: number[]) {
    const other = kind === 'main' ? 'spare' : 'main';
    if (same(this[other], set)) { this[other] = []; this.touched(other); }
    this[kind] = [...set]; this.touched(kind);
    this.save();
  }
  /** a stream the list lacks; throws the refusal for the sheet to say */
  async add(input: Pick<SpringOptionInput, 'code' | 'group' | 'meetings'>) {
    const o = await this.source.add({ ...input, term: this.term ?? '', subject: this.title(input.code), ...(this.plan?.consent ? {} : { consent: 'spring1' as const }) });
    if (this.plan) this.plan.consent = true;
    this.options[input.code] = [...(this.options[input.code] ?? []).filter((x) => x.id !== o.id), o];
    await this.search();
  }
  /** "this is wrong": told to the server, and out of my own weeks at once */
  async wrong(id: number) {
    await this.source.wrong(id);
    if (this.plan) this.plan.consent = true;
    if (!this.off.includes(id)) await this.toggle(id);
  }
  /** the main made my timetable. The plan is read again first (a save or another device may have changed what it
   *  reviews or replaces); a timetable there is replaced only after `ask` says yes, asked again whenever it changed.
   *  Gives whether it was applied. */
  async apply(ask: () => Promise<boolean>): Promise<boolean> {
    await this.queue;
    // edits a dropped save left here go first: the plan read below must not take them back
    if (this.dirty.size) { this.save(); await this.queue; if (this.dirty.size) return false; }
    let p: SpringPlan;
    try { p = await this.source.plan(); } catch (e) { this.say(lineOf(e)); return false; }
    this.adopt(p, []);
    if (p.from) { this.say('notYet'); return false; }
    if (!same(p.main, this.whole(this.main)) || !p.main.length) { await this.reread(); return false; }
    let replace = p.replace;
    if (replace != null && !(await ask())) return false;
    for (;;) {
      try {
        await this.source.apply({ review: p.review, replace });
        this.applied = true;
        return true;
      } catch (e) {
        if (refused(e, 'conflict', 'replace_week') && e instanceof ApiErr) {
          replace = (e.data.replace as string | null) ?? null;
          if (this.plan) this.plan.replace = replace;
          if (!(await ask())) return false;
        } else if (refused(e, 'spring_not_started') && e instanceof ApiErr) {
          this.from = (e.data.from as string) ?? null; this.say('notYet'); return false;
        } else if (refused(e, 'conflict', 'review_plan') || refused(e, 'conflict', 'unavailable_option') || refused(e, 'conflict', 'clash')) {
          await this.reread(); return false;
        } else { this.say(lineOf(e)); return false; }
      }
    }
  }
  /** what the server keeps now, over what this screen thought: said once */
  private async reread() {
    this.applied = false;
    try {
      this.options = {};
      this.adopt(await this.source.plan(), ['subjects', 'main', 'spare']);
      await Promise.all(this.subjects.map((c) => this.fetch(c)));
      await this.search();
    } catch { /* the line below says it */ }
    this.say('changed');
  }

  /** a week's classes in the order of the week */
  week = (set: number[]): Class[] => classes(set.map(this.option).filter((o): o is SpringOption => !!o), this.title);
  /** what a week is like: its days on campus, its free weekdays, the first bell, the last, the windows between classes */
  traits = (set: number[]): Traits => {
    const w = this.week(set), on = [...new Set(w.map((c) => c.weekday))];
    let gaps = 0;
    for (const d of on) { const day = w.filter((c) => c.weekday === d); for (let i = 1; i < day.length; i++) if (mins(day[i].begins) - mins(day[i - 1].ends) >= 50) gaps++; }
    return { days: on.length, free: [1, 2, 3, 4, 5].filter((d) => !on.includes(d)), first: w.reduce((m, c) => (c.begins < m ? c.begins : m), '23:59'), last: w.reduce((m, c) => (c.ends > m ? c.ends : m), '00:00'), gaps };
  };
}

/** groups as classes, in the order of the week */
export const classes = (os: SpringOption[], title: (code: string) => string): Class[] => os.flatMap((o) => o.meetings.map((m) => ({ ...m, id: o.id, code: o.code, title: title(o.code), group: o.group, official: o.official })))
  .sort((a, b) => a.weekday - b.weekday || a.begins.localeCompare(b.begins));
/** the hours a board needs for these classes: whole hours, 08:00 to 19:00 at least */
export const hours = (cs: { begins: string; ends: string }[]): [number, number] => [Math.min(480, ...cs.map((c) => Math.floor(mins(c.begins) / 60) * 60)), Math.max(1140, ...cs.map((c) => Math.ceil(mins(c.ends) / 60) * 60))];
/** a class's place on a day of those hours, in percent */
export const place = (m: { begins: string; ends: string }, [from, to]: [number, number]) => ({ top: (100 * (mins(m.begins) - from)) / (to - from), height: (100 * (mins(m.ends) - mins(m.begins))) / (to - from) });
export const clash = (a: Class, b: Class) => a.id !== b.id && a.weekday === b.weekday && a.begins < b.ends && b.begins < a.ends;
/** a weekday's name in the app's language (1 Monday): 2024-01-01 was a Monday */
export const dayTs = (wd: number) => Date.UTC(2024, 0, wd, 12) / 1000;
