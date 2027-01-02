// A phone clock set wrong must not end an event early (the ticket gone at the door): our server's clock, from its replies'
// Date header (lib/api/client.ts), in whole minutes, kept for a launch without the network. No imports: the API client
// and the launch's first modules read it (time.ts's i18n would be an import cycle)
const SKEW = 'kb-clock-skew';
let skew = 0;
// a kept skew only ever turns the clock back: a slow clock put right since would end an event early
try { skew = Math.min(0, Number(localStorage.getItem(SKEW)) || 0); } catch { /* no storage: the phone's clock */ }
export function serverDate(date: string | null): void {
  const off = Math.round((Date.parse(date ?? '') - Date.now()) / 60_000) * 60_000;
  if (!Number.isFinite(off) || off === skew) return;
  skew = off;
  try { localStorage.setItem(SKEW, String(off)); } catch { /* blocked */ }
}

/** Seconds since epoch, UTC, by the server's clock. */
export const nowTs = (): number => Math.floor((Date.now() + skew) / 1000);
