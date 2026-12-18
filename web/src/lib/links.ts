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

/** A public link to this deployment's app can use the same handler as a launch from Telegram. */
export function appStartParam(raw: string): string | undefined {
  let url: URL;
  try { url = new URL(raw); } catch { return; }
  if (url.username || url.password) return;
  const app = url.origin === publicBaseUrl && url.pathname === '/';
  const bot = url.origin === 'https://t.me' && url.pathname.toLowerCase() === `/${botUsername.toLowerCase()}`;
  if (!app && !bot) return;
  const [param, duplicate] = url.searchParams.getAll('startapp');
  if (duplicate === undefined && param && /^[\w-]{1,64}$/.test(param)) return param;
}
