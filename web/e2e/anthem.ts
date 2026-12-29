// A stand-in for the anthem's audio (the test browsers have no AAC): the element keeps the page's own time, silent, and
// the ring's draws are counted (__draws, __gl) and looked at: a band across the ring's middle after each draw (__band), and
// how much light is in it (__lum, one number a draw).
import type { Page } from '@playwright/test';

export const song = (page: Page) => page.addInitScript(() => {
  const w = window as unknown as { __draws: number; __gl?: WebGLRenderingContext; __lum: number[]; __band: number[] };
  w.__draws = 0; w.__lum = [];
  const draw = WebGLRenderingContext.prototype.drawArrays, band = new Uint8Array(640 * 16 * 4);
  WebGLRenderingContext.prototype.drawArrays = function (...a) {
    w.__draws++; w.__gl = this; draw.apply(this, a);
    this.readPixels(0, 248, 640, 16, this.RGBA, this.UNSIGNED_BYTE, band);
    let sum = 0;
    for (let i = 3; i < band.length; i += 4) sum += band[i];
    w.__lum.push(sum); w.__band = Array.from(band.filter((_, i) => i % 4 === 3));
  };
  const LENGTH = 211.487;
  type State = { from: number; at: number; on: boolean; timer: number };
  const all = new WeakMap<HTMLMediaElement, State>();
  const of = (m: HTMLMediaElement) => { let s = all.get(m); if (!s) all.set(m, (s = { from: 0, at: 0, on: false, timer: 0 })); return s; };
  const now = (s: State) => (s.on ? Math.min(LENGTH, s.from + (performance.now() - s.at) / 1000) : s.from);
  const tell = (m: HTMLMediaElement, ...events: string[]) => events.forEach((e) => m.dispatchEvent(new Event(e)));
  const M = HTMLMediaElement.prototype;
  Object.defineProperties(M, {
    paused: { get() { return !of(this).on; } }, duration: { get: () => LENGTH }, readyState: { get: () => 4 },
    currentTime: { get() { return now(of(this)); }, set(v: number) { const s = of(this); s.from = v; s.at = performance.now(); tell(this, 'seeked'); } },
  });
  M.load = () => {};
  M.play = function () {
    const s = of(this); s.at = performance.now(); s.on = true;
    tell(this, 'durationchange', 'play', 'playing');
    s.timer = window.setInterval(() => { if (now(s) >= LENGTH) { this.pause(); tell(this, 'ended'); } else tell(this, 'timeupdate'); }, 250);
    return Promise.resolve();
  };
  M.pause = function () { const s = of(this); if (!s.on) return; s.from = now(s); s.on = false; clearInterval(s.timer); tell(this, 'pause'); };
});
