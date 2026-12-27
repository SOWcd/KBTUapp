// "Write to the creator": opens the owner's Telegram DM with a one-line draft, so he sees at once that the message
// comes from the app (one button, a short draft, no version line).
import { openLink } from './tg';

const OWNER = 'Sowers';
/** the app's open code (Profile's GitHub row, the end of Made together) */
export const CODE = 'https://github.com/SOWcd/KBTUapp';
/** the app's topics group in Telegram (BUGS / IDEAS / QUESTIONS) */
export const TALK = 'https://t.me/KBTUappTop';

/** the app's address, for the iPhone app: contact with no other app (App Store 1.2) */
export const MAIL = 'kbtuapp@sow.kz';

/** The same chat with a draft of the screen's own (e.g. DMP's list has me wrong). */
export function writeSupport(draft: string): void {
  openLink(`https://t.me/${OWNER}?text=${encodeURIComponent(draft)}`);
}
