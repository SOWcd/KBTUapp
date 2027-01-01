import { expect, it, vi } from 'vitest';
import type { OrgRole } from './api';
import { canGive, canLeave, canManage, canPickOwnRole, isAbove, may, mayViceTeam, RIGHTS } from './perms';

vi.mock('./i18n/index.svelte', () => ({ i18n: { lang: 'en' }, t: (key: string) => key }));

const roles: OrgRole[] = ['member', 'head', 'vice', 'president'];

it('requires the specific right and a strictly higher rank for every pair of roles', () => {
  for (const [mine, role] of roles.entries()) for (const [theirs, target] of roles.entries()) {
    expect(canManage({ role, rights: ['team'] }, target)).toBe(mine > theirs);
    expect(isAbove({ role, rights: ['people'] }, target)).toBe(mine > theirs);
    expect(canManage({ role, rights: ['people'] }, target)).toBe(false);
    expect(isAbove({ role, rights: ['team'] }, target)).toBe(false);
    expect(canManage({ role }, target)).toBe(false);
  }
});

it('denies absent memberships and absent rights', () => {
  for (const membership of [null, undefined, {}, { rights: null }, { rights: [] }]) {
    expect(may(membership, 'team')).toBe(false);
  }
  expect(canManage(null, 'member')).toBe(false);
  expect(isAbove(undefined, 'member')).toBe(false);
});

it('uses server-granted Roster rights and requires Vice rank for reserved actions', () => {
  expect(RIGHTS.find((r) => r.key === 'team')?.level).toBe('head');
  expect(may({ rights: ['door'] }, 'team')).toBe(false);
  for (const role of roles) {
    expect(mayViceTeam({ role, rights: ['team'] })).toBe(role === 'vice' || role === 'president');
    expect(mayViceTeam({ role, rights: ['door'] })).toBe(false);
    expect(canPickOwnRole({ role, rights: ['team'] })).toBe(role !== 'head');
  }
  expect(canPickOwnRole({ role: 'head', rights: ['door'] })).toBe(true);
});

it.each([
  ['president', ['vice', 'head', 'member'], false],
  ['vice', ['head', 'member'], true], ['head', ['member'], true], ['member', [], true],
] as const)('%s can assign only lower roles and leave only without the presidency', (role, allowed, leave) => {
  expect(canGive(role)).toEqual(allowed);
  expect(canLeave({ role })).toBe(leave);
});

