import { beforeEach, expect, it, vi } from 'vitest';

const { session } = vi.hoisted(() => ({ session: { me: null as { role: string } | null } }));
vi.mock('./session.svelte', () => ({ session }));
beforeEach(() => { vi.resetModules(); session.me = null; });

it.each([['admin', true, true], ['moderator', false, true], ['user', false, false], [null, false, false]] as const)(
  'requires the requested staff level for %s', async (role, admin, staff) => {
    session.me = role ? { role } : null;
    const { staffStill } = await import('./staffAccess.svelte');
    expect(staffStill()()).toBe(admin);
    expect(staffStill('staff')()).toBe(staff);
  });

it('invalidates every old request on demotion, even after the role is restored', async () => {
  const { staffStill, onStaffLoss } = await import('./staffAccess.svelte');
  session.me = { role: 'admin' };
  const admin = staffStill(), staff = staffStill('staff'), remaining: boolean[][] = [];
  onStaffLoss((has) => { remaining.push([has('admin'), has('staff')]); staffStill('staff')(); });
  session.me.role = 'moderator';
  expect(admin()).toBe(false);
  expect(staff()).toBe(false);
  expect(remaining).toEqual([[false, true]]); // A reentrant store clear fires once.
  expect(staffStill('staff')()).toBe(true);
  session.me.role = 'admin';
  expect(admin()).toBe(false);
  expect(staffStill()()).toBe(true);
  session.me = null;
  expect(staffStill('staff')()).toBe(false);
  expect(remaining).toEqual([[false, true], [false, false]]);
});

it('keeps an authorized moderator request valid across a promotion', async () => {
  const { staffStill, onStaffLoss } = await import('./staffAccess.svelte');
  session.me = { role: 'moderator' };
  const staff = staffStill('staff'), lost = vi.fn();
  onStaffLoss(lost);
  session.me.role = 'admin';
  expect(staff()).toBe(true);
  expect(lost).not.toHaveBeenCalled();
});
