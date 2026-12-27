// "Join the chat": the bot's "you're in" (cj_<club>) and the club's page.
import { api, ApiErr, type Id } from './api';
import { t } from './i18n/index.svelte';
import { say } from './state/ui.svelte';
import { haptic, openLink } from './tg';

/** A link into the club's group made for this tap; out of the club since, there is none. */
export async function joinClubChat(org: Id): Promise<void> {
  try { openLink((await api.clubChatLink(org)).url); }
  catch (e) { haptic.error(); say(t(e instanceof ApiErr && e.code === 'forbidden' ? 'join.linkDead' : 'common.error'), 'pleading_face_3d'); }
}
