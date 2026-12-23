/** One automatic reload per tab. Without a durable guard, leave the manual retry available. */
export function reloadExpiredSession(telegram: boolean, visible: boolean, reload: () => void): void {
  if (!telegram || !visible) return;
  try {
    if (sessionStorage.getItem('kb-expired-reloaded')) return;
    sessionStorage.setItem('kb-expired-reloaded', '1');
  } catch { return; }
  reload();
}
