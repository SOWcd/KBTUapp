// The spring builder's state, for its lazy screen only (screens/spring): the plan as the server keeps it, each
// subject's groups, the weeks the solver finds, and the main and the spare. A Source is the server's six calls
// (docs/spring-builder.md, "API handoff"); the look's harness passes an invented one (fake.ts).
import { loadSolver, type SearchResult } from './index';
import type { SpringApplyInput, SpringMeeting, SpringOption, SpringOptionInput, SpringPlan, SpringPlanInput } from './types';

export type Course = { code: string; title: string };
export type Source = {
  catalogue: Course[];
  /** the latest line the Forum has on a subject (drawn: the server has no call for it yet) */
  says?: (code: string) => string | undefined;
  /** my own switch day (YYYY-MM-DD) while it is still ahead, else null */
  from: string | null;
  plan(): Promise<SpringPlan>;
  options(code: string): Promise<SpringOption[]>;
  /** gives the new revision */
  save(input: SpringPlanInput): Promise<number>;
  add(input: SpringOptionInput): Promise<SpringOption>;
  wrong(id: number): Promise<void>;
  apply(input: SpringApplyInput): Promise<void>;
};
export type Class = SpringMeeting & { id: number; code: string; title: string; group: string; official: boolean };
export type Traits = { days: number; free: number[]; first: string; last: string; gaps: number };

const mins = (hm: string) => Number(hm.slice(0, 2)) * 60 + Number(hm.slice(3));
const same = (a: number[], b: number[]) => a.length === b.length && a.every((id) => b.includes(id));

export class Builder {
  status = $state<'loading' | 'ready' | 'failed'>('loading');
  /** the feature's own consent: said on the first screen, sent with the first write; nothing is stored before it */
  agreed = $state(false);
  subjects = $state<string[]>([]);
  options = $state<Record<string, SpringOption[]>>({});
  // shortcut: groups set aside are kept on this phone's screen only, the plan has no field for them; store them once it has
  off = $state<number[]>([]);
  main = $state<number[]>([]);
  spare = $state<number[]>([]);
  /** saved groups that were hidden or deleted since */
  gone = $state<number[]>([]);
  found = $state<SearchResult | null>(null);
  /** subjects with more than the solver's 12 groups left: the student narrows them first */
  many = $state<string[]>([]);
  applied = $state(false);
  /** a write the server refused: the screen says so once per count */
  failed = $state(0);
  private plan: SpringPlan | null = null;
  private run = 0;
  private queue: Promise<void> = Promise.resolve();

  constructor(readonly source: Source) { void this.load(); }

  get from() { return this.source.from; }
  get replaces() { return this.plan?.replace != null; }
  title = (code: string) => this.source.catalogue.find((c) => c.code === code)?.title ?? this.options[code]?.[0]?.subject ?? code;
  option = (id: number) => { for (const code of this.subjects) { const o = this.options[code]?.find((x) => x.id === id); if (o) return o; } };
  /** the groups of a subject the weeks may use */
  used = (code: string) => (this.options[code] ?? []).filter((o) => !this.off.includes(o.id));
  /** a kept week whose group is gone: the subjects it no longer covers */
  holes = (set: number[]) => (set.length && set.some((id) => this.gone.includes(id)) ? this.subjects.filter((c) => !set.some((id) => this.options[c]?.some((o) => o.id === id))) : []);
  is = (set: number[], kind: 'main' | 'spare') => same(set, this[kind]) && set.length > 0;

  async load() {
    this.status = 'loading';
    try {
      const p = await this.source.plan();
      this.plan = p; this.agreed = p.consent; this.subjects = [...p.subjects]; this.main = [...p.main]; this.spare = [...p.spare]; this.gone = [...p.invalid];
      await Promise.all(p.subjects.map((c) => this.fetch(c)));
      this.status = 'ready';
      await this.search();
    } catch { this.status = 'failed'; }
  }
  private async fetch(code: string) { this.options[code] = await this.source.options(code); }

  /** every week without a clash, from the groups in use; then the kept weeks follow a changed list of subjects */
  async search() {
    const run = ++this.run, codes = this.subjects;
    if (!codes.length) { this.main = []; this.spare = []; }
    if (!codes.length || codes.some((c) => !this.options[c])) { this.found = null; this.many = []; return; }
    const { search } = await loadSolver();
    if (run !== this.run) return;
    const subjects = codes.map((code) => ({ code, options: this.used(code).map((o) => ({ id: o.id, meetings: o.meetings })) }));
    this.many = subjects.filter((s) => s.options.length > 12).map((s) => s.code);
    try { this.found = this.many.length ? null : search(subjects); } catch { this.found = null; }
    // a subject taken away leaves a kept week without its group; one added: the week that keeps every old group, if one fits
    const fit = (set: number[]): number[] => {
      if (!set.length || set.some((id) => this.gone.includes(id))) return set;
      const kept = subjects.map((s) => set.find((id) => s.options.some((o) => o.id === id)));
      if (kept.every((id) => id !== undefined)) return kept as number[];
      try { return search(subjects.map((s, i) => ({ code: s.code, options: s.options.filter((o) => kept[i] === undefined || o.id === kept[i]) })), 1).sets[0] ?? []; } catch { return []; }
    };
    this.main = fit(this.main); this.spare = fit(this.spare);
  }
  private save() {
    if (!this.agreed || !this.plan) return;
    const plan = this.plan, whole = (s: number[]) => (s.length === this.subjects.length && !s.some((id) => this.gone.includes(id)) ? s : []);
    this.queue = this.queue.then(async () => {
      try {
        plan.revision = await this.source.save({ subjects: this.subjects, main: whole(this.main), spare: whole(this.spare), revision: plan.revision, ...(plan.consent ? {} : { consent: 'spring1' as const }) });
        plan.consent = true;
      } catch { this.failed++; }
    });
  }

  agree() { this.agreed = true; if (this.subjects.length) this.save(); }
  async addSubject(code: string) {
    if (this.subjects.length >= 8 || this.subjects.includes(code)) return;
    this.subjects = [...this.subjects, code];
    try { await this.fetch(code); } catch { this.subjects = this.subjects.filter((c) => c !== code); this.failed++; return; }
    await this.search(); this.save();
  }
  async dropSubject(code: string) {
    this.subjects = this.subjects.filter((c) => c !== code);
    await this.search(); this.save();
  }
  async toggle(id: number) {
    this.off = this.off.includes(id) ? this.off.filter((x) => x !== id) : [...this.off, id];
    await this.search(); this.save();
  }
  keep(kind: 'main' | 'spare', set: number[]) {
    const other = kind === 'main' ? 'spare' : 'main';
    if (same(this[other], set)) this[other] = [];
    this[kind] = [...set];
    this.save();
  }
  async add(input: Pick<SpringOptionInput, 'code' | 'group' | 'meetings'>) {
    const o = await this.source.add({ ...input, term: this.plan?.term ?? '', subject: this.title(input.code), ...(this.plan?.consent ? {} : { consent: 'spring1' as const }) });
    if (this.plan) this.plan.consent = true;
    this.options[input.code] = [...(this.options[input.code] ?? []).filter((x) => x.id !== o.id), o];
    await this.search();
  }
  /** "this is wrong": told to the server, and out of my own weeks at once */
  async wrong(id: number) {
    await this.source.wrong(id);
    if (!this.off.includes(id)) await this.toggle(id);
  }
  async apply() {
    if (!this.plan) return;
    await this.queue;
    await this.source.apply({ review: this.plan.review, replace: this.plan.replace });
    this.applied = true;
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
