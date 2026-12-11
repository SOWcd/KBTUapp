// The Afisha's first screen redone, for the owner to pick from: ?ux=a the marquee, ?ux=b the ticket under the week,
// ?ux=c the bento (screens/afisha/First.svelte), ?ux=26 the Today screen on the new design system
// (screens/afisha/Today26.svelte); all lazy chunks. No switch: the screen as it ships.
// Today's big card in three looks (ds/HeroCard): ?ux=26 the poster whole on its frost with a glass plate, ?ux=26b the
// poster edge to edge under a glass island, ?ux=26c the poster whole on a plain surface.
// The switch stays on this device until ?ux=0, and in Telegram it is the start link: ?startapp=ux26 (off: ux0).
// shortcut: a link switch, not a setting; once he picks, the winner moves into List.svelte and this file goes
import { tg } from './tg';

const LOOKS = ['a', 'b', 'c', '26'] as const;
const KEY = 'kbtu.ux';
function read(): string | null {
  if (typeof location === 'undefined') return null;
  const q = new URLSearchParams(location.search);
  const asked = q.get('ux') ?? /^ux(\w+)$/.exec(tg.startParam)?.[1] ?? null;
  try {
    if (asked === null) return localStorage.getItem(KEY);
    localStorage.setItem(KEY, asked); // ux0 too: the old home stays on this device
  } catch { /* blocked: the link alone */ }
  return asked;
}
const v = read();
// Dec 10 owner: the iOS 26 Today is everyone's home; ?ux=0 (startapp=ux0) brings the old one back on a device
const card = /^26([bc])$/.exec(v ?? '')?.[1];
export const ux = card ? '26' : LOOKS.find((k) => k === v) ?? (v === null ? '26' : null);
export const hero = card === 'b' ? 'bleed' : card === 'c' ? 'stage' : 'fit';
