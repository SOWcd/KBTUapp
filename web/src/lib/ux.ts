// The Afisha's first screen redone, for the owner to pick from: ?ux=a the marquee, ?ux=b the ticket under the week,
// ?ux=c the bento (screens/afisha/First.svelte), ?ux=26 the Today screen on the new design system
// (screens/afisha/Today26.svelte); all lazy chunks. No switch: the screen as it ships.
// Today's big card in three looks (ds/HeroCard): ?ux=26 the poster whole on its frost with a glass plate, ?ux=26b the
// poster edge to edge under a glass island, ?ux=26c the poster whole on a plain surface.
// The switch stays on this device until ?ux=0, and in Telegram it is the start link: ?startapp=ux26 (off: ux0).
// shortcut: a link switch, not a setting; once he picks, the winner moves into List.svelte and this file goes
import { tg } from './tg';

const LOOKS = ['a', 'b', 'c', '26'] as const;
// one switch per name: ?<name>=<look>, in Telegram the start link <name><look>; kept on this device (kbtu.<name>)
function read(name: string): string | null {
  if (typeof location === 'undefined') return null;
  const q = new URLSearchParams(location.search);
  const asked = q.get(name) ?? new RegExp(`^${name}(\\w+)$`).exec(tg.startParam)?.[1] ?? null;
  try {
    if (asked === null) return localStorage.getItem('kbtu.' + name);
    localStorage.setItem('kbtu.' + name, asked); // ux0 too: the old home stays on this device
  } catch { /* blocked: the link alone */ }
  return asked;
}
const v = read('ux');
// Dec 10 owner: the iOS 26 Today is everyone's home; ?ux=0 (startapp=ux0) brings the old one back on a device
const card = /^26([bc])$/.exec(v ?? '')?.[1];
export const ux = card ? '26' : LOOKS.find((k) => k === v) ?? (v === null ? '26' : null);
export const hero = card === 'b' ? 'bleed' : card === 'c' ? 'stage' : 'fit';

// The event's sheet in three looks, for the owner to pick from (screens/sheets/event/EventHero.svelte): ?look=poster the
// picture takes the sheet's whole top, ?look=ticket a calendar leaf and the words on the sheet itself, ?look=card the
// one before them. In Telegram: ?startapp=lookticket.
// shortcut: a link switch, not a setting; once he picks, the other two looks and this switch go
const EVENT_LOOKS = ['poster', 'ticket', 'card'] as const;
const l = read('look');
export const eventLook = EVENT_LOOKS.find((k) => k === l) ?? 'poster';

// The Forum post's comments sheet in three looks, for the owner to pick from (screens/forum/ChannelThread.svelte):
// ?fcom=1 the chat (bubbles under the post's card), ?fcom=2 the feed (the Forum feed's flat rows, Reply and ⋯ on each),
// ?fcom=3 the list (one grouped card, a tap opens the comment's actions under it). All three size to their talk and keep
// the pressed comment and my comments on their way in sight. In Telegram: ?startapp=fcom2 (off: fcom0).
// shortcut: a link switch, not a setting; once he picks, the other looks and this switch go
const f = read('fcom');
export const fcomLook: 0 | 1 | 2 | 3 = f === '1' ? 1 : f === '2' ? 2 : f === '3' ? 3 : 0;
