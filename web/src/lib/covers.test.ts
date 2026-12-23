import { expect, it, vi } from 'vitest';

vi.mock('../ui/OrgLogo.svelte', () => ({ COVERS: ['plain'] }));
const { trim } = await import('./covers');

it("the phone's logo colours keep the newest ones only", () => {
  const kept: Record<string, string | null> = { a: '1', b: null, c: '3', d: '4' };
  trim(kept, 2);
  expect(Object.keys(kept)).toEqual(['c', 'd']);
  trim(kept, 5);
  expect(Object.keys(kept)).toEqual(['c', 'd']);
});
