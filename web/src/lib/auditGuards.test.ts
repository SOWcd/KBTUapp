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
