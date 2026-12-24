// "Write to the creator": opens the owner's Telegram DM with a one-line draft, so he sees at once that the message
// comes from the app (one button, a short draft, no version line).
import { openLink } from './tg';

const OWNER = 'Sowers';
/** the app's open code (Profile's GitHub row, the end of Made together) */
export const CODE = 'https://github.com/SOWcd/KBTUapp';
/** the app's topics group in Telegram (BUGS / IDEAS / QUESTIONS) */
export const TALK = 'https://t.me/KBTUappTop';

/** the app's address, for the iPhone app: contact and reports with no other app and no student account (App Store 1.2) */
export const MAIL = 'kbtuapp@sow.kz';
/** a guest's report as a letter to the moderators */
export const reportMail = (target: string, id: number | string, about = ''): string =>
  `mailto:${MAIL}?subject=${encodeURIComponent(`Report: ${target} ${id}`)}&body=${encodeURIComponent(about.slice(0, 200))}`;

/** The same chat with a draft of the screen's own (e.g. DMP's list has me wrong). */
export function writeSupport(draft: string): void {
  openLink(`https://t.me/${OWNER}?text=${encodeURIComponent(draft)}`);
}
