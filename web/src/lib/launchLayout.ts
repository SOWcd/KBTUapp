// A bounded, read-only check across the splash handoff. A separate fixed box is the reference: innerHeight can be
// stale at iOS launch, and a real viewport resize should not count as an app shift. No measurements leave this file.
let started = false;

export function watchLaunchLayout(report: (shifted: boolean) => void): void {
  if (started) return;
  started = true;
  const app = document.getElementById('app');
  if (!app || document.hidden || !matchMedia('(max-width: 599.98px)').matches) return;
  const probe = document.createElement('div');
  probe.setAttribute('aria-hidden', 'true');
  probe.style.cssText = 'position:fixed;inset:0;visibility:hidden;pointer-events:none';
  document.body.append(probe);
  let frame = 0, samples = 0, shifted = false, finished = false;
  const interrupted = () => document.hidden || !matchMedia('(max-width: 599.98px)').matches || (window.visualViewport?.scale ?? 1) !== 1
    || !!document.activeElement?.matches('input, textarea, [contenteditable=""], [contenteditable="true"]');
  const finish = (complete: boolean) => {
    if (finished) return;
    finished = true;
    cancelAnimationFrame(frame);
    clearTimeout(timer);
    document.removeEventListener('visibilitychange', abort);
    removeEventListener('pagehide', abort);
    probe.remove();
    // An interrupted observation cannot certify a clean launch; a shift already seen remains a shift.
    if (shifted || (complete && samples > 1 && !interrupted())) report(shifted);
  };
  const abort = () => finish(false);
  const sample = () => {
    if (interrupted()) { abort(); return; }
    const actual = app.getBoundingClientRect(), expected = probe.getBoundingClientRect();
    samples++;
    shifted ||= Math.abs(actual.top - expected.top) > 1 || Math.abs(actual.bottom - expected.bottom) > 1
      || Math.abs(actual.left - expected.left) > 1 || Math.abs(actual.right - expected.right) > 1;
    // Count immediately, before visibilitychange/pagehide can flush the batch on a quick exit.
    if (shifted) { finish(false); return; }
    frame = requestAnimationFrame(sample);
  };
  // Includes the minimum splash time, its 300 ms fade, removal, and the frames after it. Never a permanent frame loop.
  const timer = setTimeout(() => finish(true), 1200);
  document.addEventListener('visibilitychange', abort);
  addEventListener('pagehide', abort);
  frame = requestAnimationFrame(sample);
}
