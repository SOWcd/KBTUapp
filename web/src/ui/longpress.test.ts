import { afterEach, beforeEach, expect, it, vi } from 'vitest';

vi.mock('../lib/tg', () => ({ haptic: {} }));
import { eatClick } from './longpress';

let page: EventTarget;
beforeEach(() => {
  page = new EventTarget();
  vi.stubGlobal('addEventListener', page.addEventListener.bind(page));
  vi.stubGlobal('removeEventListener', page.removeEventListener.bind(page));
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
