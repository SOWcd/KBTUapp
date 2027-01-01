import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it, vi } from 'vitest';
import { cityShown } from './notificationSettings';

it('restores city privacy after a failed save and serializes taps', async () => {
  const source = readFileSync(new URL('./SettingsSheet.svelte', import.meta.url), 'utf8');
  const flow = source.slice(source.indexOf('  let citySaving'), source.indexOf('  // what goes'));
  const me = { city: { name: 'Test city', hidden: false } };
  let reject!: (error: Error) => void;
  const h = {
    me, session: { me }, $state: <T>(v: T) => v,
    api: { updateMe: vi.fn(() => new Promise((_, no) => { reject = no; })) },
    loadMyCard: vi.fn(), haptic: { select: vi.fn() }, say: vi.fn(), t: (k: string) => k,
    save: (_on: boolean): Promise<void> => Promise.resolve(),
  };
  runInNewContext(transpileModule(flow + '\nglobalThis.save = cityHidden;', { compilerOptions: { target: ScriptTarget.ESNext } }).outputText, h);
  const pending = h.save(true);
  expect(me.city.hidden).toBe(true);
  await h.save(false);
  expect(h.api.updateMe).toHaveBeenCalledExactlyOnceWith({ cityHidden: true });
  reject(new Error('offline'));
  await pending;
  expect(me.city.hidden).toBe(false);
  expect(h.say).toHaveBeenCalledWith('common.error', 'warning_3d');
  for (const file of ['SettingsSheet.svelte', 'SettingsIdentity.svelte']) {
    expect(readFileSync(new URL(file, import.meta.url), 'utf8')).toContain('checked={cityShown(me.city)} disabled={citySaving} onchange={(on) => cityHidden(!on)}');
  }
});

it('the city switch says "shown" and never flips a saved choice', () => {
  // saved hidden: off; saved shown: on; never saved (a city with no choice yet): on, as the profile shows it
  expect(cityShown({ hidden: true })).toBe(false);
  expect(cityShown({ hidden: false })).toBe(true);
  expect(cityShown({})).toBe(true);
  expect(cityShown({ hidden: null })).toBe(true);
  // a tap sends the server its own word back: on -> hidden false, off -> hidden true (the Row calls cityHidden(!on))
  for (const hidden of [true, false]) expect(!cityShown({ hidden })).toBe(hidden);
});
