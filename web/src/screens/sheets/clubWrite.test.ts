import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it, vi } from 'vitest';

// "Message the club" in the club's page and in the interview sheet, run alone: the @username is asked at the tap, so a
// block since the page was read (the server then answers no contact) or no answer at all never opens the old one
const cut = (file: string, from: string, to: string) => {
  const s = readFileSync(new URL(file, import.meta.url), 'utf8');
  return transpileModule(s.slice(s.indexOf(from), s.indexOf(to, s.indexOf(from))), { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;
};
const clubSheet = cut('./ClubSheet.svelte', '  function write() {', '  // in the footer while');
const roundApply = cut('./RoundApply.svelte', '  function nothingFits() {', '  function cancelEdit()');

it.each([
  ['a fresh answer', () => Promise.resolve({ id: 1, name: 'Club', contact: 'pres_new' }), 'pres_new'],
  ['no one to write to now', () => Promise.resolve({ id: 1, name: 'Club', contact: null }), null],
  ['no answer', () => Promise.reject(new Error('offline')), null],
])('%s: the club page opens only what the server says at the tap', async (_, answer, to) => {
  const ctx = { id: 1, o: { id: 1, name: 'Club', contact: 'pres_old' }, page: { org: { contact: 'pres_old' } } as { org: unknown } | null,
    api: { org: answer }, dm: vi.fn(), say: vi.fn(), t: (k: string) => k, haptic: { tap: () => {} } };
  runInNewContext(`${clubSheet}\nwrite();`, ctx);
  await new Promise((r) => setTimeout(r));
  expect(ctx.dm.mock.calls.map((c) => c[0])).toEqual(to ? [to] : []);
});

it.each([
  ['no one to write to now', () => Promise.resolve({ id: 1, name: 'Club', contact: null }), 'cast.ivWrite'],
  ['no answer', () => Promise.reject(new Error('offline')), 'common.error'],
])('%s: the interview sheet opens no old @username', async (_, answer, said) => {
  const ctx = { org: 1, api: { org: answer }, openLink: vi.fn(), clubDm: (c: string) => c, session: { me: null }, say: vi.fn(), cw: (k: string) => k, t: (k: string) => k };
  runInNewContext(`${roundApply}\nnothingFits();`, ctx);
  await new Promise((r) => setTimeout(r));
  expect(ctx.openLink).not.toHaveBeenCalled();
  expect(ctx.say.mock.calls[0][0]).toBe(said);
});
