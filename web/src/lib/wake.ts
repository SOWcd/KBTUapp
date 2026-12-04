// The screen stays on while a check-in QR is showing (a phone that dims and locks stops renewing its code); returns the
// release. A webview without the Wake Lock API, or one that refuses (battery saver), just dims as before.
export function keepAwake(): () => void {
  let lock: WakeLockSentinel | null = null, off = false;
  const take = () => {
    if (off || document.hidden || !('wakeLock' in navigator)) return;
    navigator.wakeLock.request('screen').then((l) => { if (off) void l.release(); else lock = l; }, () => { /* refused: nothing to fall back to */ });
  };
  document.addEventListener('visibilitychange', take); // the system drops the lock when the app goes to the background
  take();
  return () => { off = true; document.removeEventListener('visibilitychange', take); void lock?.release(); };
}
