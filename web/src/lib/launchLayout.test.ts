import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

describe('launch root observation', () => {
  let root: { top: number; bottom: number; left: number; right: number };
  let viewport: typeof root;
  let doc: EventTarget & { hidden: boolean; activeElement: { matches: () => boolean } | null };
  let win: EventTarget & { visualViewport: { scale: number } };
  let frames: Map<number, FrameRequestCallback>, serial: number, narrow: boolean;
  let probe: { remove: ReturnType<typeof vi.fn> };
  const report = vi.fn();
  const paint = () => {
    const pending = [...frames.values()];
    frames.clear();
    for (const callback of pending) callback(performance.now());
  };

  beforeEach(() => {
    vi.resetModules();
    vi.useFakeTimers();
    report.mockClear();
    frames = new Map(); serial = 0; narrow = true;
    root = { top: 0, bottom: 812, left: 0, right: 375 };
    viewport = { ...root };
    probe = { remove: vi.fn() };
    doc = Object.assign(new EventTarget(), {
      hidden: false, activeElement: null,
      getElementById: () => ({ getBoundingClientRect: () => root }),
      createElement: () => Object.assign(probe, { style: {}, setAttribute: vi.fn(), getBoundingClientRect: () => viewport }),
      body: { append: vi.fn() },
    });
    win = Object.assign(new EventTarget(), { visualViewport: { scale: 1 } });
    vi.stubGlobal('document', doc);
    vi.stubGlobal('window', win);
    vi.stubGlobal('addEventListener', win.addEventListener.bind(win));
    vi.stubGlobal('removeEventListener', win.removeEventListener.bind(win));
    vi.stubGlobal('matchMedia', () => ({ matches: narrow }));
    vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => { frames.set(++serial, callback); return serial; });
    vi.stubGlobal('cancelAnimationFrame', (id: number) => frames.delete(id));
  });
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it('counts a clean launch once, tolerates subpixel rounding, and removes its observer', async () => {
    const { watchLaunchLayout } = await import('./launchLayout');
    watchLaunchLayout(report);
    root.top = 0.5;
    paint(); paint();
    vi.advanceTimersByTime(1200);
    expect(report.mock.calls).toEqual([[false]]);
    expect(frames.size).toBe(0);
    expect(probe.remove).toHaveBeenCalledOnce();
    watchLaunchLayout(report);
    paint(); vi.advanceTimersByTime(5000);
    expect(report).toHaveBeenCalledOnce();
  });

  it('counts an upward transient immediately, before an exit can flush stats', async () => {
    const { watchLaunchLayout } = await import('./launchLayout');
    watchLaunchLayout(report);
    paint();
    root.top = -12; root.bottom -= 12;
    paint();
    expect(report.mock.calls).toEqual([[true]]);
    root = { ...viewport };
    doc.hidden = true;
    doc.dispatchEvent(new Event('visibilitychange'));
    win.dispatchEvent(new Event('pagehide'));
    paint(); vi.advanceTimersByTime(2000);
    expect(report).toHaveBeenCalledOnce();
    expect(frames.size).toBe(0);
  });

  it('compares against the current CSS viewport, not a stale JS height or an earlier size', async () => {
    const { watchLaunchLayout } = await import('./launchLayout');
    vi.stubGlobal('innerHeight', 753);
    watchLaunchLayout(report);
    paint();
    viewport.bottom = 753; root.bottom = 753;
    paint(); vi.advanceTimersByTime(1200);
    expect(report.mock.calls).toEqual([[false]]);
  });

  it('detects a short root even when its top stays at zero', async () => {
    const { watchLaunchLayout } = await import('./launchLayout');
    watchLaunchLayout(report);
    root.bottom = 753;
    paint();
    expect(report.mock.calls).toEqual([[true]]);
  });

  for (const interruption of ['hidden', 'keyboard', 'zoom', 'wide', 'pagehide']) {
    it(`does not certify an interrupted observation: ${interruption}`, async () => {
      const { watchLaunchLayout } = await import('./launchLayout');
      watchLaunchLayout(report);
      paint(); paint();
      if (interruption === 'hidden') { doc.hidden = true; doc.dispatchEvent(new Event('visibilitychange')); }
      if (interruption === 'keyboard') doc.activeElement = { matches: () => true };
      if (interruption === 'zoom') win.visualViewport.scale = 2;
      if (interruption === 'wide') narrow = false;
      if (interruption === 'pagehide') win.dispatchEvent(new Event('pagehide'));
      paint(); vi.advanceTimersByTime(1200);
      expect(report).not.toHaveBeenCalled();
      expect(probe.remove).toHaveBeenCalledOnce();
      expect(frames.size).toBe(0);
    });
  }
});
