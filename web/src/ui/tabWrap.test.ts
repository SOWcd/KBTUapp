import { afterEach, expect, it, vi } from 'vitest';
import { wrapTab } from './tabWrap';

const el = (out = false) => ({ focus: vi.fn(), closest: () => (out ? {} : null) }) as unknown as HTMLElement;
const [first, middle, last] = [el(), el(), el()];
const panel = { querySelectorAll: () => [first, middle, last] } as unknown as HTMLElement;
const press = (shiftKey = false) => ({ key: 'Tab', shiftKey, preventDefault: vi.fn() }) as unknown as KeyboardEvent;
const focusOn = (at: unknown) => vi.stubGlobal('document', { activeElement: at });
afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });

it('Tab on the last control goes round to the first, Shift+Tab on the first (or the panel) to the last', () => {
  focusOn(last); let e = press(); wrapTab(e, panel);
  expect(first.focus).toHaveBeenCalled(); expect(e.preventDefault).toHaveBeenCalled();
  focusOn(first); e = press(true); wrapTab(e, panel);
  expect(last.focus).toHaveBeenCalled();
  focusOn(panel); wrapTab(press(true), panel);
  expect(last.focus).toHaveBeenCalledTimes(2);
});

it('passes over what is hidden or inert at the ends (a file input after the last button)', () => {
  const file = el(true), withFile = { querySelectorAll: () => [el(true), first, last, file] } as unknown as HTMLElement;
  focusOn(last); wrapTab(press(), withFile);
  expect(first.focus).toHaveBeenCalled();
  focusOn(first); wrapTab(press(true), withFile);
  expect(last.focus).toHaveBeenCalled(); expect(file.focus).not.toHaveBeenCalled();
});

it('keeps Tab in a panel with nothing to focus', () => {
  const e = press(); wrapTab(e, { querySelectorAll: () => [] } as unknown as HTMLElement);
  expect(e.preventDefault).toHaveBeenCalled();
});

it('leaves a Tab in the middle, another key, or no panel to the browser', () => {
  focusOn(middle); const e = press(); wrapTab(e, panel);
  wrapTab({ key: 'Enter', preventDefault: vi.fn() } as unknown as KeyboardEvent, panel);
  wrapTab(press(), undefined);
  expect(e.preventDefault).not.toHaveBeenCalled();
  expect([first, middle, last].some((x) => (x.focus as ReturnType<typeof vi.fn>).mock.calls.length)).toBe(false);
});
