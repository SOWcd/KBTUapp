import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

// Exercise the component's bot flow without mounting the whole app. The effect's teardown is explicit.
const source = readFileSync(new URL('./WebEntrance.svelte', import.meta.url), 'utf8');
const flow = source.slice(source.indexOf('  let botLogin ='), source.indexOf('  // limit:'));
const code = transpileModule(`${flow}\nglobalThis.byBot = byBot;`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;

beforeEach(() => vi.useFakeTimers({ now: 0 }));
afterEach(() => { vi.clearAllTimers(); vi.useRealTimers(); });

function setup() {
  let effect!: () => (() => void) | undefined;
  let cleanup: (() => void) | undefined;
  const tab = { opener: null, location: { replace: vi.fn() }, close: vi.fn() };
  const window = Object.assign(new EventTarget(), { open: vi.fn(() => tab) });
  const document = Object.assign(new EventTarget(), { visibilityState: 'visible' });
  const api = {
    webBotStart: vi.fn(async () => ({ nonce: 'test-nonce', url: 'https://t.me/example_bot?start=login_test-nonce' })),
    webBotStatus: vi.fn<() => Promise<boolean>>(),
  };
  const context = {
    Date, setTimeout, clearTimeout, window, document, api,
    busy: false, entered: false, loginFailed: false,
    enter: vi.fn(async () => { context.entered = true; }),
    $state: <T>(value: T) => value,
    $effect: (run: typeof effect) => { effect = run; },
    byBot: undefined as unknown as () => Promise<void>,
  };
  runInNewContext(code, context);
  return {
    ...context, tab,
    render() { cleanup?.(); cleanup = effect(); },
    destroy() { cleanup?.(); },
  };
}

it.each([false, true])('keeps a confirmation resolving during the deadline re-tap (effect cleaned up: %s)', async (cleanup) => {
  const page = setup();
  let confirm!: (confirmed: boolean) => void;
  page.api.webBotStatus.mockReturnValueOnce(new Promise((resolve) => { confirm = resolve; }));
  try {
    await page.byBot();
    page.render();
    vi.setSystemTime(299_999);
    page.window.dispatchEvent(new Event('focus'));
    expect(page.api.webBotStatus).toHaveBeenCalledExactlyOnceWith('test-nonce');

    vi.setSystemTime(300_000);
    const retap = page.byBot();
    expect(page.window.open).toHaveBeenLastCalledWith('about:blank', '_blank');
    if (cleanup) page.render();
    await page.byBot(); // a further tap while the old poll finishes cannot start a second sign-in
    expect(page.enter).not.toHaveBeenCalled();
    expect(page.api.webBotStart).toHaveBeenCalledTimes(1);

    confirm(true);
    await retap;
    expect(page.enter).toHaveBeenCalledTimes(1);
    expect(page.api.webBotStart).toHaveBeenCalledTimes(1);
    expect(page.tab.location.replace).toHaveBeenCalledTimes(1);
    expect(page.tab.close).toHaveBeenCalledTimes(1);
    page.window.dispatchEvent(new Event('focus'));
    await vi.advanceTimersByTimeAsync(2000);
    expect(page.enter).toHaveBeenCalledTimes(1);
  } finally { page.destroy(); }
});

it.each(['pending', 'failed'])('starts a fresh nonce after the old deadline poll is %s', async (result) => {
  const page = setup();
  let finish!: (confirmed: boolean) => void, fail!: (error: Error) => void;
  page.api.webBotStatus.mockReturnValueOnce(new Promise((resolve, reject) => { finish = resolve; fail = reject; }));
  try {
    await page.byBot();
    page.render();
    vi.setSystemTime(299_999);
    page.window.dispatchEvent(new Event('focus'));
    vi.setSystemTime(300_000);
    const retap = page.byBot();
    page.render();
    expect(page.api.webBotStart).toHaveBeenCalledTimes(1);

    if (result === 'failed') fail(new Error('offline'));
    else finish(false);
    await retap;
    expect(page.enter).not.toHaveBeenCalled();
    expect(page.api.webBotStart).toHaveBeenCalledTimes(2);
    expect(page.tab.location.replace).toHaveBeenCalledTimes(2);
    expect(page.tab.close).not.toHaveBeenCalled();
  } finally { page.destroy(); }
});
