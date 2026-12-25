// Uninet's own pages (the student portal), opened in one tap; signed in there already or not is the portal's matter.
// Paths from its public bundle's routes (Dec 23, 2026).
import { haptic, openLink } from './tg';

export const UNINET = { schedule: 'https://uninet.kbtu.kz/student/schedule', finals: 'https://uninet.kbtu.kz/student/exam-schedule' } as const;
/** My finals, the one way to them from every "Finals" row (shown while lib/classes `myFinals`). Today the portal's page;
 *  finals read into the app open here instead, and the rows stay as they are. */
export const openFinals = (): void => { haptic.tap(); openLink(UNINET.finals); };
