// Fixed at build time by vite.config.ts; no request or startup work is needed for a link.
export const botUsername: string = __BOT_USERNAME__;
export const botUrl = `https://t.me/${botUsername}`;
export const publicBaseUrl: string = __PUBLIC_BASE_URL__;
export const publicHost = publicBaseUrl.slice('https://'.length);
export const telegramAppLink = (p = ''): string => `${botUrl}?startapp${p ? '=' + encodeURIComponent(p) : ''}`;

/** The scanner opens only this deployment's app links. Compare the username literally, case-insensitively. */
export function telegramAppParam(raw: string): string | undefined {
  const m = raw.trim().match(/^(?:https?:\/\/)?t\.me\/([A-Za-z0-9_]+)(?:\/\w+)?\?startapp=([\w-]{1,64})$/i);
  return m && m[1].toLowerCase() === botUsername.toLowerCase() ? m[2] : undefined;
}

/** An event's sign-up link that is this app's own (t.me/<bot>?startapp=X or https://<our host>/?startapp=X): its X,
 *  opened inside the app (deepLink) instead of leaving it. */
export function appParam(url: string): string | undefined {
  const m = url.trim().match(/^https:\/\/([^/?#]+)\/?\?startapp=([\w-]{1,64})$/i);
  return telegramAppParam(url) ?? (m && m[1].toLowerCase() === publicHost.toLowerCase() ? m[2] : undefined);
}

/** The words on an event's link button: a form (ours, or any site but a partner's), a ticket sold in a Telegram DM,
 *  a partner's site. */
export const signUpKey = (url: string, partner: boolean): 'event.form' | 'event.externalTg' | 'event.external' =>
  appParam(url) ? 'event.form' : url.startsWith('https://t.me/') ? 'event.externalTg' : partner ? 'event.external' : 'event.form';
