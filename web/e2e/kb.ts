// An iPhone's on-screen keyboard, for browsers that have none: a slab with its strip of arrows and a check slides up
// when a field takes the focus and down when none has it, in the keyboard's own quarter of a second, and the page
// learns of it the way Telegram's webview tells it: late (the visual viewport shrinks once the keyboard stands, and
// the home bar's safe area goes with it). A person can also put it away while the field keeps the focus (Android's
// Back; `__kbAway`), or press its check, which takes the focus off the field (`__kbDone`).
// Call before the app opens (an init script).
import type { Page } from '@playwright/test';

export type Kb = { h: number; late: number };

export async function iosKeyboard(page: Page, kb: Kb = { h: 336, late: 400 }): Promise<void> {
  await page.addInitScript(({ h, late }) => {
    const real = window.visualViewport!, ev = new EventTarget();
    const w = window as unknown as { __kbAway: () => void; __kbDone: () => void; __kbUp: () => boolean };
    let told = 0, up = false, timer = 0, slab: HTMLElement | null = null;
    const fake = {
      get width() { return real.width; }, get height() { return innerHeight - told; }, offsetTop: 0, offsetLeft: 0,
      get pageTop() { return scrollY; }, pageLeft: 0, scale: 1,
      addEventListener: ev.addEventListener.bind(ev), removeEventListener: ev.removeEventListener.bind(ev),
    };
    Object.defineProperty(window, 'visualViewport', { get: () => fake, configurable: true });
    // told the way Telegram tells it: its event, from which its own script writes the variable (the app listens too)
    const home = (px: number) => {
      const tell = (window as unknown as { Telegram?: { WebView?: { receiveEvent?: (e: string, d: unknown) => void } } }).Telegram?.WebView?.receiveEvent;
      if (tell) tell('safe_area_changed', { bottom: px }); else document.documentElement.style.setProperty('--tg-safe-area-inset-bottom', `${px}px`);
    };
    const editing = () => !!document.activeElement?.matches('textarea, input:not([type]), input[type=text], input[type=search]');
    function draw() {
      if (slab || !document.body) return;
      slab = document.createElement('div');
      slab.id = 'kb-slab'; slab.setAttribute('aria-hidden', 'true');
      const light = document.documentElement.dataset.theme === 'light';
      slab.style.cssText = `position:fixed;left:0;right:0;bottom:0;height:${h}px;z-index:2147483647;pointer-events:none;transform:translateY(100%);`
        + `transition:transform 250ms cubic-bezier(.17,.59,.4,.97);background:${light ? '#d2d5db' : '#2b2b2d'};color:${light ? '#1c1c1e' : '#f2f2f7'};font:22px/44px system-ui`;
      slab.innerHTML = `<div style="height:44px;padding:0 16px;display:flex;gap:22px;background:${light ? '#c3c6cc' : '#3a3a3c'}"><span>&#8249;</span><span>&#8250;</span><span style="margin-left:auto">&#10003;</span></div>`;
      document.body.append(slab);
      void slab.offsetHeight;
    }
    function set(next: boolean) {
      if (next === up) return;
      up = next;
      draw();
      if (slab) slab.style.transform = up ? 'none' : 'translateY(100%)';
      clearTimeout(timer);
      timer = window.setTimeout(() => { told = up ? h : 0; home(up ? 0 : 34); ev.dispatchEvent(new Event('resize')); }, late);
    }
    // one focusout and one focusin in a task (field to field) is no change
    const look = () => queueMicrotask(() => set(editing()));
    addEventListener('focusin', look, true);
    addEventListener('focusout', look, true);
    addEventListener('DOMContentLoaded', () => home(34));
    w.__kbAway = () => set(false);
    w.__kbDone = () => (document.activeElement as HTMLElement | null)?.blur();
    w.__kbUp = () => up;
  }, kb);
}
export const kbAway = (page: Page) => page.evaluate(() => (window as unknown as { __kbAway: () => void }).__kbAway());
export const kbDone = (page: Page) => page.evaluate(() => (window as unknown as { __kbDone: () => void }).__kbDone());
export const kbUp = (page: Page) => page.evaluate(() => (window as unknown as { __kbUp: () => boolean }).__kbUp());
