import { afterEach, beforeEach, expect, it, vi } from 'vitest';

vi.mock('../lib/tg', () => ({ haptic: {} }));
import { eatClick } from './longpress';

let page: EventTarget;
beforeEach(() => {
  page = new EventTarget();
  vi.stubGlobal('addEventListener', page.addEventListener.bind(page));
  // Node's own reads no bare `true` as capture when it removes, as a browser does
  vi.stubGlobal('removeEventListener', (type: string, fn: EventListener, capture: boolean) => page.removeEventListener(type, fn, { capture }));
});
afterEach(() => { vi.unstubAllGlobals(); });
const eaten = () => !page.dispatchEvent(new Event('click', { cancelable: true }));

it('eats the click still to come, once', () => {
  eatClick();
  expect([eaten(), eaten()]).toEqual([true, false]);
});

it.each(['pointerdown', 'keydown'])('lets the next tap through when that click never came (%s)', (press) => {
  eatClick();
  page.dispatchEvent(new Event(press));
  expect(eaten()).toBe(false);
});

it('eats nothing once undone', () => {
  eatClick()();
  expect(eaten()).toBe(false);
});

it('lets a click no press made through (a screen reader\'s), and still eats the press\'s own', () => {
  eatClick();
  const click = (detail: number) => !page.dispatchEvent(Object.assign(new Event('click', { cancelable: true }), { detail }));
  expect([click(0), click(1)]).toEqual([false, true]);
});
