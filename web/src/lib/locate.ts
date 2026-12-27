// Where the phone is, asked once (the "Sunday at KBTU" award): Telegram's own location, else the browser's. Android's
// Telegram answers with the last known place, maybe an old one from the street: there the browser is asked, for a fresh one.
import { onAndroid, tg, tgTry } from './tg';

export type Fix = { lat: number; lon: number; acc: number | null };
/** denied: the person (or the phone's settings) said no; none: no answer this time */
export type NoFix = 'denied' | 'none';

const web = () => new Promise<Fix | NoFix>((ok) => {
  if (!navigator.geolocation) return ok('none');
  setTimeout(() => ok('none'), 60_000); // its own timeout waits for the permission question, maybe forever
  navigator.geolocation.getCurrentPosition(
    ({ coords: c }) => ok({ lat: c.latitude, lon: c.longitude, acc: c.accuracy }),
    (e) => ok(e.code === e.PERMISSION_DENIED ? 'denied' : 'none'),
    { enableHighAccuracy: true, maximumAge: 0, timeout: 20_000 });
});

export async function locate(): Promise<Fix | NoFix> {
  if (onAndroid) return web();
  // null: this client has no location of its own, the browser's is asked
  const own = !tg.can('8.0') ? null : await new Promise<Fix | NoFix | null>((ok) => {
    setTimeout(() => ok('none'), 60_000); // Telegram may never answer; long enough to read its permission question
    let there = false;
    tgTry((w) => {
      const m = w.LocationManager;
      if (!m) return;
      const ask = () => tgTry(() => {
        if (!m.isLocationAvailable) return ok(null);
        // asked every time: the flags are only read again by the request itself, so a yes given in the settings counts
        const refused = m.isAccessRequested && !m.isAccessGranted;
        m.getLocation((d) => {
          if (d) return ok({ lat: d.latitude, lon: d.longitude, acc: d.horizontal_accuracy ?? null });
          if (m.isAccessGranted) return ok('none');
          if (refused) tgTry(() => m.openSettings()); // not right after a first no
          ok('denied');
        });
      });
      if (m.isInited) ask(); else m.init(ask);
      there = true;
    });
    if (!there) ok(null);
  });
  return own ?? web();
}
