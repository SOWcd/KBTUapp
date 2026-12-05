// The deployment's brand, fixed at build time: `BRAND=<id> npm run build` reads brands/<id>/brand.json (vite.config.ts
// `brand`). KBTU's own build has none: __BRAND__ is null there, and every branded branch folds away at build.
export type Brand = {
  botUsername?: string; // Telegram username, without @; defaults to KBTU's bot
  publicBaseUrl?: string; // public HTTPS origin, without a trailing slash
  name: string;   // the app's name: "KBTU App" in every string becomes it
  short: string;  // the organisation's short name: a bare "KBTU" becomes it
  mark: string;   // the mark: one filled path in KbtuMark's 28x24 box
  accent: string; accent2: string; accentText: { dark: string; light: string }; // six-digit hex
};

export type Links = { botUsername: string; publicBaseUrl: string };
export const DEFAULT_LINKS: Links = { botUsername: 'KBTUappBot', publicBaseUrl: 'https://kbtu.sow.kz' };

/** Build-time settings: environment overrides brand.json; absent values keep KBTU's links exactly. */
export function deploymentLinks(b: Pick<Brand, 'botUsername' | 'publicBaseUrl'> | null, env: Record<string, string> = {}): Links {
  const botUsername = (env.VITE_BOT_USERNAME || b?.botUsername || DEFAULT_LINKS.botUsername).trim().replace(/^@/, '');
  const publicBaseUrl = (env.VITE_PUBLIC_BASE_URL || b?.publicBaseUrl || DEFAULT_LINKS.publicBaseUrl).trim().replace(/\/+$/, '');
  if (!/^[A-Za-z0-9_]{5,32}$/.test(botUsername)) throw new Error('botUsername / VITE_BOT_USERNAME: expected a Telegram username');
  // These values also enter public HTML and scripts: only an HTTPS origin, never credentials, paths or markup.
  if (!/^https:\/\/[A-Za-z0-9.-]+(?::[0-9]+)?$/.test(publicBaseUrl)) throw new Error('publicBaseUrl / VITE_PUBLIC_BASE_URL: expected an HTTPS origin');
  return { botUsername, publicBaseUrl: new URL(publicBaseUrl).origin }; // also rejects invalid hosts and ports
}

/** A UI string in a brand's words: the app's name, then the university's wherever it stands alone (@KBTUevents stays). */
export const rebrand = (s: string, b: Pick<Brand, 'name' | 'short'>): string =>
  s.replace(/KBTU[ \u00a0]App/g, b.name).replace(/\bKBTU\b|[\u041a\u049a]\u0411\u0422\u0423/g, b.short);
