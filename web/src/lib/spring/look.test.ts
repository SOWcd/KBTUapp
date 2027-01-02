import { describe, expect, it, vi } from 'vitest';
import { Builder, clash, lineOf, type Source } from './look.svelte';
import { ApiErr } from '../api/errors';
import type { SpringApplyInput, SpringOption, SpringOptionInput, SpringPlan, SpringPlanInput } from './types';

// The builder's state over a server kept in memory (invented courses), as /api/spring answers: what the screen shows
// follows from it. The real server's own rules are in server/tests/test_spring*.py.
const KIND = { L: 'lecture', P: 'practice', B: 'lab' } as const;
// code, then a stream each: "label  day begins ends kind, ..."
const RAW: [string, ...string[]][] = [
  ['MATH102', '01 1 09:00 10:50 L, 3 09:00 09:50 P', '02 2 11:00 12:50 L, 4 11:00 11:50 P'],
  ['PHYS102', '01 1 11:00 12:50 L, 3 14:00 15:50 B', '02 2 09:00 10:50 L, 4 14:00 15:50 B'],
  ['CSCI203', '01 3 11:00 12:50 L, 5 11:00 12:50 B', '02 4 09:00 10:50 L, 5 14:00 15:50 B'],
  ['STAT201', '01 1 11:00 12:50 L, 2 09:00 10:50 P'],
  ['HIST101', '01 5 16:00 17:50 L'],
];
let seq = 0;
const ALL: SpringOption[] = RAW.flatMap(([code, ...streams]) => streams.map((g) => {
  const [label, ...rest] = g.split(' ');
  const meetings = rest.join(' ').split(', ').map((m) => { const [wd, begins, ends, k] = m.split(' '); return { weekday: Number(wd), begins, ends, kind: KIND[k as keyof typeof KIND], room: '1' }; });
  return { id: ++seq, term: '2027-spring', code, subject: code, group: label, official: true, meetings };
}));
const id = (code: string, group: string) => ALL.find((o) => o.code === code && o.group === group)!.id;
const refuse = (code: string, message: string, data: Record<string, unknown> = {}) => new ApiErr(code as 'conflict', message, data, 409);

function server(start: Partial<SpringPlan> = {}) {
  const plan: SpringPlan = { term: '2027-spring', subjects: [], main: [], spare: [], options: [], invalid: [], revision: 0, review: 'r0', replace: null, from: null, consent: true, ...start };
  const applyReplies: (Error | null)[] = [];
  const s = {
    plan,
    applyReplies,
    source: {
      start: () => Promise.resolve({ term: '2027-spring', courses: RAW.map(([code]) => ({ code, title: code })) }),
      plan: vi.fn(() => Promise.resolve(structuredClone(plan))),
      options: (code: string) => Promise.resolve(ALL.filter((o) => o.code === code)),
      save: vi.fn((input: SpringPlanInput) => {
        if (input.revision !== plan.revision) return Promise.reject(refuse('conflict', 'plan_revision'));
        Object.assign(plan, { subjects: input.subjects, main: input.main, spare: input.spare, revision: plan.revision + 1, review: `r${plan.revision + 1}`, consent: true });
        return Promise.resolve(structuredClone(plan));
      }),
      add: (input: SpringOptionInput) => Promise.resolve({ ...input, id: ++seq, official: false }),
      wrong: () => Promise.resolve(),
      apply: vi.fn((_: SpringApplyInput): Promise<void> => { const e = applyReplies.shift(); return e ? Promise.reject(e) : Promise.resolve(); }),
    } satisfies Source,
  };
  return s;
}
const at = async (start: Partial<SpringPlan> = {}) => { const s = server(start); const b = new Builder(s.source); await b.ready; return { b, s }; };
const settle = () => new Promise((ok) => setTimeout(ok, 0));
const THREE = ['MATH102', 'PHYS102', 'CSCI203'];

describe('the spring builder', () => {
  it('finds weeks, and says what one is like', async () => {
    const { b } = await at({ subjects: THREE });
    expect(b.found?.status).toBe('ok');
    const t = b.traits(b.found!.sets[0]);
    expect(t.days).toBeGreaterThan(1);
    expect(t.first < t.last).toBe(true);
    expect(b.week(b.found!.sets[0]).map((c) => c.code)).toEqual(expect.arrayContaining(b.subjects));
  });
  it('names the pair that never fits', async () => {
    const { b } = await at({ subjects: ['PHYS102', 'STAT201'] });
    expect(b.found?.status).toBe('no_set');
    expect(b.found?.conflicts.find((c) => c.unavoidable)?.subjects).toEqual(['PHYS102', 'STAT201']);
  });
  it('keeps a kept week through a subject added or taken away, and shows the hole a gone stream left', async () => {
    const main = [id('MATH102', '02'), id('PHYS102', '01'), id('CSCI203', '02')];
    const { b } = await at({ subjects: THREE, main });
    await b.addSubject('HIST101');
    expect(b.main).toHaveLength(4);
    expect(b.main).toEqual(expect.arrayContaining(main));
    await b.dropSubject('CSCI203');
    expect(b.main).toHaveLength(3);
    const gone = (await at({ subjects: THREE, main: [...main.slice(0, 2), 999], invalid: [999] })).b;
    expect(gone.holes(gone.main)).toEqual(['CSCI203']);
  });
  it('saves a kept main and spare with the revision it was read at, and finds them on the next load', async () => {
    const { b, s } = await at({ subjects: THREE });
    b.keep('main', b.found!.sets[0]);
    b.keep('spare', b.found!.sets[1]);
    await b.apply(() => Promise.resolve(false)); // waits for the saves
    expect(s.source.save.mock.calls.map((c) => c[0].revision)).toEqual([0, 1]);
    const again = new Builder(s.source); await again.ready;
    expect(again.main).toEqual(b.main);
    expect(again.spare).toEqual(b.spare);
  });
  it('a spare made main leaves the spare empty', async () => {
    const { b } = await at({ subjects: THREE });
    b.keep('spare', b.found!.sets[0]);
    b.keep('main', b.found!.sets[0]);
    expect(b.spare).toEqual([]);
  });
  it('409 plan_revision: another device\'s subjects stay, my newer main stays, sent once more at the new revision', async () => {
    const { b, s } = await at({ subjects: THREE });
    Object.assign(s.plan, { subjects: [...THREE, 'HIST101'], revision: 4 }); // another phone added a subject
    const mine = [...b.found!.sets[0]];
    b.keep('main', mine);
    await b.apply(() => Promise.resolve(false));
    expect(s.source.save).toHaveBeenCalledTimes(2);
    expect(s.plan.revision).toBe(5);
    expect(s.plan.subjects).toEqual([...THREE, 'HIST101']);
    expect(s.plan.main).toHaveLength(4);
    expect(s.plan.main).toEqual(expect.arrayContaining(mine));
    expect(b.note?.key).toBe('merged');
  });
  it('409 plan_revision where both changed the subjects: mine win, theirs are not silently dropped into my main', async () => {
    const { b, s } = await at({ subjects: THREE });
    Object.assign(s.plan, { subjects: ['HIST101'], revision: 2 });
    await b.dropSubject('CSCI203');
    await settle(); await b.apply(() => Promise.resolve(false));
    expect(s.plan.subjects).toEqual(['MATH102', 'PHYS102']);
    expect(s.plan.revision).toBe(3);
    expect(s.plan.main).toEqual([]);
  });
  it('an edit made while a save is on its way survives that save, and wins over another device on a 409', async () => {
    const { b, s } = await at({ subjects: THREE });
    const [one, mine, theirs] = b.found!.sets;
    expect(theirs).toBeDefined();
    let open!: () => void;
    const gate = new Promise<void>((ok) => (open = ok)), real = s.source.save.getMockImplementation()!;
    let first = true;
    s.source.save.mockImplementation(async (input) => {
      if (!first) return real(input);
      first = false; await gate;
      const saved = await real(input);
      Object.assign(s.plan, { spare: theirs, revision: 7 }); // another phone saves right after
      return saved;
    });
    b.keep('main', one);
    await settle();
    b.keep('spare', mine);
    open();
    await b.apply(() => Promise.resolve(false));
    expect(s.plan.spare).toEqual(mine);
    expect(s.plan.main).toEqual(one);
  });
  it('a subject whose streams failed to load while another was added never wipes the kept week', async () => {
    const main = [id('MATH102', '02'), id('CSCI203', '02')];
    const { b, s } = await at({ subjects: ['MATH102', 'CSCI203'], main });
    let fail!: () => void;
    const real = s.source.options;
    s.source.options = (code: string) => (code === 'STAT201' ? new Promise((_, no) => (fail = () => no(new Error('offline')))) : real(code));
    const stat = b.addSubject('STAT201');
    await b.addSubject('HIST101');
    fail(); await stat;
    await b.apply(() => Promise.resolve(false));
    expect(s.plan.subjects).toEqual(['MATH102', 'CSCI203', 'HIST101']);
    expect(s.plan.main).toHaveLength(3);
    expect(s.plan.main).toEqual(expect.arrayContaining(main));
  });
  it('a subject with too many streams keeps the old main on screen, but it is not whole: not to be applied or sent', async () => {
    const main = [id('MATH102', '02'), id('CSCI203', '02')];
    const { b, s } = await at({ subjects: ['MATH102', 'CSCI203'], main });
    const real = s.source.options;
    s.source.options = async (code: string) => (code === 'HIST101' ? Array.from({ length: 13 }, (_, i) => ({ ...ALL.find((o) => o.code === code)!, id: 900 + i })) : real(code));
    expect(b.whole(b.main)).toEqual(main);
    await b.addSubject('HIST101');
    expect(b.many).toEqual(['HIST101']);
    expect(b.main).toEqual(main);
    expect(b.whole(b.main)).toEqual([]);
  });
  it('a subject added with no stream yet, or one that clashes, keeps the kept weeks, here and on the server', async () => {
    const main = [id('MATH102', '02'), id('PHYS102', '01'), id('CSCI203', '02')];
    const spare = [id('MATH102', '01'), id('PHYS102', '02'), id('CSCI203', '01')];
    const { b, s } = await at({ subjects: THREE, main, spare });
    await b.addSubject('ART100'); // nobody has added its streams yet
    await b.addSubject('STAT201'); // meets with PHYS102 in every stream
    await settle();
    expect(b.main).toEqual(main);
    expect(b.spare).toEqual(spare);
    expect(b.whole(b.main)).toEqual([]); // not whole: nothing to apply yet
    expect(s.plan.main).toEqual(main);
    expect(s.plan.spare).toEqual(spare);
    await b.dropSubject('ART100'); await b.dropSubject('STAT201');
    expect(b.whole(b.main)).toEqual(main);
  });
  it('a main and a spare that become the same week leave one: the tape never holds a week twice', async () => {
    const main = [id('MATH102', '01'), id('CSCI203', '02')];
    const spare = [id('MATH102', '02'), id('CSCI203', '02')];
    const dropped = await at({ subjects: ['MATH102', 'CSCI203'], main, spare });
    await dropped.b.dropSubject('MATH102');
    expect(dropped.b.main).toEqual([id('CSCI203', '02')]);
    expect(dropped.b.spare).toEqual([]);
    const { b } = await at({ subjects: ['MATH102', 'CSCI203'], main, spare });
    await b.toggle(id('MATH102', '01'));
    expect(b.main).toEqual(spare);
    expect(b.spare).toEqual([]);
  });
  it('a week whose subject was taken away is whole only when every subject left has its stream', async () => {
    const main = [id('MATH102', '02'), id('CSCI203', '02')];
    const { b, s } = await at({ subjects: ['MATH102', 'CSCI203'], main });
    const real = s.source.options;
    s.source.options = async (code: string) => (code === 'HIST101' ? Array.from({ length: 13 }, (_, i) => ({ ...ALL.find((o) => o.code === code)!, id: 900 + i })) : real(code));
    await b.addSubject('HIST101');
    await b.dropSubject('MATH102');
    expect(b.whole(b.main)).toEqual([]);
    await settle();
    expect(b.note).toBeNull(); // the server took the save
    expect(s.plan.main).toEqual([id('CSCI203', '02')]);
  });
  it('a gone stream stays named after another save, and leaves with its subject', async () => {
    const main = [id('MATH102', '02'), id('PHYS102', '01'), 999];
    const { b, s } = await at({ subjects: THREE, main, invalid: [999] });
    s.plan.invalid = []; // a save without the gone stream: the server no longer names it
    b.keep('spare', b.found!.sets[0]);
    await settle();
    expect(s.plan.main).toEqual(main.slice(0, 2));
    expect(b.holes(b.main)).toEqual(['CSCI203']);
    expect(b.whole(b.main)).toEqual([]);
    const { b: c } = await at({ subjects: ['MATH102', 'PHYS102'], main: [id('MATH102', '02'), 999], invalid: [999] });
    await c.dropSubject('PHYS102');
    expect(c.main).toEqual([id('MATH102', '02')]);
    expect(c.whole(c.main)).toEqual(c.main);
  });
  it('a kept week an official update moved into a clash is found again, not kept', async () => {
    const main = [id('MATH102', '01'), id('PHYS102', '01')];
    const { b, s } = await at({ subjects: ['MATH102', 'PHYS102'] });
    const real = s.source.options;
    // PHYS102 01 now starts at 09:00 on Monday, with MATH102 01
    s.source.options = async (code: string) => (await real(code)).map((o) => (o.id === main[1] ? { ...o, meetings: [{ ...o.meetings[0], begins: '09:00' }, o.meetings[1]] } : o));
    s.plan.main = main;
    const again = new Builder(s.source); await again.ready;
    expect(again.main).toHaveLength(2);
    expect(again.main).not.toEqual(main);
    expect(again.week(again.main).some((x) => again.week(again.main).some((y) => clash(x, y)))).toBe(false);
    expect(b.status).toBe('ready');
  });
  it('a subject whose streams are all unticked is not one without streams, and its clash is not "in every stream"', async () => {
    const { b } = await at({ subjects: ['MATH102', 'PHYS102'] });
    await b.toggle(id('PHYS102', '01')); await b.toggle(id('PHYS102', '02'));
    expect(b.found?.missing).toEqual(['PHYS102']);
    expect(b.unticked('PHYS102')).toBe(true);
    expect(b.unticked('MATH102')).toBe(false);
  });
  it('a main whose every stream is gone draws no classes (the screen then says no times for it)', async () => {
    const { b } = await at({ subjects: ['HIST101'], main: [999], invalid: [999] });
    expect(b.main).toEqual([999]);
    expect(b.week(b.main)).toEqual([]);
    expect(b.holes(b.main)).toEqual(['HIST101']);
  });
  it('a plan that does not load is the failed screen, without the "not saved" line', async () => {
    const s = server();
    s.source.plan.mockRejectedValueOnce(new Error('offline'));
    const b = new Builder(s.source); await b.ready;
    expect(b.status).toBe('failed');
    expect(b.note).toBeNull();
  });
  it('setting a stream aside writes nothing unless a kept week moved', async () => {
    const main = [id('MATH102', '02'), id('PHYS102', '01'), id('CSCI203', '02')];
    const { b, s } = await at({ subjects: THREE, main });
    await b.toggle(id('MATH102', '01'));
    expect(s.source.save).not.toHaveBeenCalled();
  });
  it('a save the network dropped goes first when applying: the edit is not taken back', async () => {
    const { b, s } = await at({ subjects: THREE });
    const set = b.found!.sets[0];
    s.source.save.mockRejectedValueOnce(new Error('offline'));
    b.keep('main', set);
    await settle(); await settle();
    expect(b.note?.key).toBe('failed');
    expect(await b.apply(() => Promise.resolve(true))).toBe(true);
    expect(s.plan.main).toEqual(set);
    expect(b.applied).toBe(true);
  });
  it('apply reads the plan again, asks before replacing, and asks again when the week changed (409 replace_week)', async () => {
    const main = [id('MATH102', '02'), id('PHYS102', '01'), id('CSCI203', '02')];
    const { b, s } = await at({ subjects: THREE, main, replace: 'a'.repeat(64) });
    s.applyReplies.push(refuse('conflict', 'replace_week', { replace: 'b'.repeat(64) }));
    const ask = vi.fn(() => Promise.resolve(true));
    expect(await b.apply(ask)).toBe(true);
    expect(ask).toHaveBeenCalledTimes(2);
    expect(s.source.apply.mock.calls.map((c) => c[0].replace)).toEqual(['a'.repeat(64), 'b'.repeat(64)]);
    expect(s.source.plan).toHaveBeenCalledTimes(2); // the load, then once more before applying
    expect(b.applied).toBe(true);
  });
  it('a second no to a changed week stops there: never a silent retry', async () => {
    const main = [id('MATH102', '02'), id('PHYS102', '01'), id('CSCI203', '02')];
    const { b, s } = await at({ subjects: THREE, main, replace: 'a'.repeat(64) });
    s.applyReplies.push(refuse('conflict', 'replace_week', { replace: 'b'.repeat(64) }));
    const ask = vi.fn().mockResolvedValueOnce(true).mockResolvedValueOnce(false);
    expect(await b.apply(ask)).toBe(false);
    expect(s.source.apply).toHaveBeenCalledTimes(1);
    expect(b.applied).toBe(false);
  });
  it('before my own first day nothing is sent; a changed review reloads the plan', async () => {
    const main = [id('MATH102', '02'), id('PHYS102', '01'), id('CSCI203', '02')];
    const early = await at({ subjects: THREE, main, from: '2027-01-08' });
    expect(await early.b.apply(() => Promise.resolve(true))).toBe(false);
    expect(early.s.source.apply).not.toHaveBeenCalled();
    expect(early.b.from).toBe('2027-01-08');
    const { b, s } = await at({ subjects: THREE, main });
    s.applyReplies.push(refuse('conflict', 'review_plan'));
    s.plan.subjects = [...THREE, 'HIST101']; // another phone added a subject: the reload takes it
    expect(await b.apply(() => Promise.resolve(true))).toBe(false);
    expect(b.note?.key).toBe('changed');
    expect(b.subjects).toEqual([...THREE, 'HIST101']);
  });
  it('says each refusal in its own line', () => {
    expect(lineOf(new ApiErr('rate_limited', 'spring_add'))).toBe('quotaAdd');
    expect(lineOf(new ApiErr('rate_limited', 'spring_wrong'))).toBe('quotaWrong');
    expect(lineOf(new ApiErr('need_student'))).toBe('signIn');
    expect(lineOf(new ApiErr('forbidden', 'consent'))).toBe('policy');
    expect(lineOf(new ApiErr('forbidden', 'spring_consent'))).toBe('agreeFirst');
    expect(lineOf(new ApiErr('bad_input', 'group'))).toBe('addBadLabel');
    expect(lineOf(new ApiErr('bad_input', 'own_option'))).toBe('ownStream');
    expect(lineOf(new ApiErr('conflict', 'term'))).toBe('termOver');
    expect(lineOf(new Error('x'))).toBe('failed');
  });
});
