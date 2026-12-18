import { expect, it, vi } from 'vitest';

vi.mock('./state/keyboard.svelte', () => ({ editing: () => false }));
vi.mock('./stats', () => ({ count: () => {} }));
vi.mock('./tg', () => ({ on: () => () => {} }));
const { shouldScroll } = await import('./unstick');

it('a swipe counts as frozen only where the page has room that way', () => {
  expect(shouldScroll(-80, 0, 800, 2000)).toBe(true);     // at the top, the finger up: there is more below
  expect(shouldScroll(80, 0, 800, 2000)).toBe(false);     // pulled at the top
  expect(shouldScroll(80, 400, 800, 2000)).toBe(true);
  expect(shouldScroll(-80, 1200, 800, 2000)).toBe(false); // at the end
  expect(shouldScroll(-80, 0, 800, 800)).toBe(false);     // a short page
});
