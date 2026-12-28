import { describe, expect, it } from 'vitest';
import { Builder } from './look.svelte';
import { fake } from './fake';

// the builder's state over the harness's invented data: what the screen shows follows from it
const at = async (preset: string) => { const b = new Builder(fake(preset)); await b.load(); return b; };

describe('the spring builder', () => {
  it('finds weeks, and says what one is like', async () => {
    const b = await at('some');
    expect(b.found?.status).toBe('ok');
    const t = b.traits(b.found!.sets[0]);
    expect(t.days).toBeGreaterThan(1);
    expect(t.first < t.last).toBe(true);
    expect(b.week(b.found!.sets[0]).map((c) => c.code)).toEqual(expect.arrayContaining(b.subjects));
  });
  it('names the pair that never fits', async () => {
    const b = await at('none');
    expect(b.found?.status).toBe('no_set');
    expect(b.found?.conflicts.find((c) => c.unavoidable)?.subjects).toEqual(['PHYS102', 'STAT201']);
  });
  it('keeps a kept week through a subject added or taken away, and shows the hole a gone group left', async () => {
    const b = await at('kept'), main = [...b.main];
    expect(main).toHaveLength(5);
    await b.addSubject('HIST101');
    expect(b.main).toHaveLength(6);
    expect(b.main).toEqual(expect.arrayContaining(main));
    await b.dropSubject('LANG112');
    expect(b.main).toHaveLength(5);
    expect((await at('gone')).holes((await at('gone')).main)).toEqual(['LANG112']);
  });
  it('keeps one week in one place: a spare made main leaves the spare empty', async () => {
    const b = await at('kept');
    b.keep('main', b.spare);
    expect(b.spare).toEqual([]);
  });
});
