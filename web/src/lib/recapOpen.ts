// Whether the semester recap is open to me: the server's switch (`admin recap on`), and only over the winter break. It
// leaves by itself on Jan 5, 2027, 00:00 in Almaty: from then students save the spring timetable, and a saved week has
// no date (lib/recap.ts would count spring's classes as autumn's).
// shortcut: the phone's own clock, so a phone set back keeps the door a little longer; the server's switch is the lock.
import { session } from './state/session.svelte';

const UNTIL = Date.UTC(2027, 0, 4, 19);
export const recapOpen = (): boolean => session.recap && Date.now() < UNTIL;
/** The last launch had it and the server hasn't answered this one yet: the door's place is kept empty, so nothing jumps. */
export const recapHeld = (): boolean => !session.boardKnown && !session.failed && !!session.me?.recap && Date.now() < UNTIL;
