import { expect, it, vi } from 'vitest';

vi.mock('../lib/state/ui.svelte', () => ({ close: vi.fn() }));
vi.mock('../lib/state/sheets', () => ({ sheets: {} }));
vi.mock('../lib/i18n/index.svelte', () => ({ t: (k: string) => k }));
import { singleAction, unsent } from './guard';
import { close } from '../lib/state/ui.svelte';
import { sheets } from '../lib/state/sheets';

it('allows only one photo confirmation and deletion at a time, and releases the guard after failure', async () => {
  let confirm!: (yes: boolean) => void, fail!: (error: Error) => void;
  const ask = vi.fn(() => new Promise<boolean>((done) => { confirm = done; }));
  const remove = vi.fn(() => new Promise<void>((_, reject) => { fail = reject; }));
  const tap = singleAction(async () => { if (await ask()) await remove(); });
  const pending = tap();
  await tap();
  expect(ask).toHaveBeenCalledTimes(1);
  confirm(true);
  await Promise.resolve();
  await tap();
  expect(ask).toHaveBeenCalledTimes(1);
  expect(remove).toHaveBeenCalledTimes(1);
  const rejected = expect(pending).rejects.toThrow('offline');
  fail(new Error('offline'));
  await rejected;
  const retry = tap();
  expect(ask).toHaveBeenCalledTimes(2);
  confirm(false);
  await retry;
  expect(remove).toHaveBeenCalledTimes(1);
});

it('guards words typed during a lazy load, but treats ordinary prefills as the baseline', () => {
  class Textarea {
    value = 'typed before mount';
    isConnected = true;
    constructor(public transferred: boolean) {}
    hasAttribute(name: string) { return name === 'data-unsent' && this.transferred; }
  }
  vi.stubGlobal('HTMLTextAreaElement', Textarea);
  vi.stubGlobal('HTMLInputElement', class {});
  try {
    for (const transferred of [false, true]) {
      const field = new Textarea(transferred);
      const overlay = { byUser: false };
      const guard = unsent(() => overlay as never, () => undefined);
      guard.focusin({ target: field } as unknown as FocusEvent);
      expect(guard.typed()).toBe(false);
      overlay.byUser = true;
      expect(guard.typed()).toBe(transferred);
      field.value = '';
      expect(guard.typed()).toBe(!transferred);
      field.isConnected = false;
      expect(guard.typed()).toBe(false);
    }
  } finally { vi.unstubAllGlobals(); }
});

it('asks about typed words once: the close it was told to go on with is still my own', async () => {
  class Textarea { value = ''; isConnected = true; hasAttribute() { return false; } }
  vi.stubGlobal('HTMLTextAreaElement', Textarea);
  vi.stubGlobal('HTMLInputElement', class {});
  try {
    const field = new Textarea(), guard = unsent(() => ({ id: 7, byUser: true }) as never, () => undefined);
    guard.focusin({ target: field } as unknown as FocusEvent);
    field.value = 'typed';
    expect(guard.typed()).toBe(true);
    sheets.ask = () => Promise.resolve(true);
    await guard.ask();
    expect(close).toHaveBeenCalledWith(7, true);
    expect(guard.typed()).toBe(false);
  } finally { vi.unstubAllGlobals(); }
});

it('asks about a kept draft or dictated words no focus ever touched, and about words still on their way', async () => {
  let marked: { value?: string }[] = [];
  const guard = unsent(() => ({ id: 8, byUser: true }) as never, () => ({ querySelectorAll: () => marked }) as never);
  expect(guard.typed()).toBe(false);
  marked = [{ value: ' ' }];
  expect(guard.typed()).toBe(false);
  marked = [{ value: 'and the library' }];
  expect(guard.typed()).toBe(true);
  marked = [{ value: '' }, {}]; // the bar says a recording is being read
  expect(guard.typed()).toBe(true);
  sheets.ask = () => Promise.resolve(false);
  await guard.ask();
  expect(guard.typed()).toBe(true);
  sheets.ask = () => Promise.resolve(true);
  await guard.ask();
  expect(guard.typed()).toBe(false); // the words are still there, asked about once
});
