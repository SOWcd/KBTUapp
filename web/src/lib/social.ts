// A club's link → which network it is, for the icon and the label on the club sheet.
export type SocialKind = 'instagram' | 'tiktok' | 'youtube' | 'telegram' | 'github' | 'web';

const KNOWN: [RegExp, SocialKind, string][] = [
  [/(^|\.)instagram\.com$/, 'instagram', 'Instagram'],
  [/(^|\.)tiktok\.com$/, 'tiktok', 'TikTok'],
  [/(^|\.)(youtube\.com|youtu\.be)$/, 'youtube', 'YouTube'],
  [/^(t\.me|telegram\.me)$/, 'telegram', 'Telegram'],
  [/(^|\.)github\.com$/, 'github', 'GitHub'],
];

export function social(url: string): { kind: SocialKind; label: string } {
  let host = '';
  try { host = new URL(url).hostname.replace(/^www\./, ''); } catch { /* not a URL: shown as a site */ }
  const hit = KNOWN.find(([re]) => re.test(host));
  return hit ? { kind: hit[1], label: hit[2] } : { kind: 'web', label: host || url };
}

/** The server's rule for a saved link. */
export const LINK = /^https:\/\/[A-Za-z0-9.-]+\.[a-z]{2,}(\/\S*)?$/;
/** Telegram is no social: a club's chats go in its Chats, "Message the club" writes to its President. */
export const TG_LINK = /^(?:https?:\/\/)?(?:www\.)?(?:t|telegram)\.(?:me|dog)(?:\/|$)|^tg:/i;

// The club's editor: pick a network and type the username, or paste a
// whole link, https:// optional. Saved as full links, as before.
export const NETS = [
  { kind: 'instagram', label: 'Instagram', base: 'instagram.com/' },
  { kind: 'tiktok', label: 'TikTok', base: 'tiktok.com/@' },
  { kind: 'youtube', label: 'YouTube', base: 'youtube.com/@' },
] as const;
export type LinkDraft = { kind: (typeof NETS)[number]['kind'] | 'web'; v: string };

const HANDLE = /^@?([A-Za-z0-9_.-]{1,64})$/;
/** A username in a network's row (not a pasted address). */
export const isHandle = (d: LinkDraft) => d.kind !== 'web' && HANDLE.test(d.v.trim());

/** What the club typed → the link saved; null while it isn't one. */
export function linkUrl(d: LinkDraft): string | null {
  const v = d.v.trim();
  const net = NETS.find((n) => n.kind === d.kind);
  const h = net && HANDLE.exec(v);
  if (h) return `https://${net.base}${h[1]}`;
  const u = /^https?:\/\//i.test(v) ? v.replace(/^http:/i, 'https:') : `https://${v}`;
  return v && LINK.test(u) && !TG_LINK.test(u) ? u : null;
}

/** A saved link → its row: a network's username when the link is just that, else the address without https://. */
export function linkDraft(url: string): LinkDraft {
  const net = NETS.find((n) => n.kind === social(url).kind);
  const m = net && /^https:\/\/[^/]+\/@?([A-Za-z0-9_.-]{1,64})\/?$/.exec(url);
  return m ? { kind: net.kind, v: m[1] } : { kind: 'web', v: url.replace(/^https:\/\//, '') };
}

// Addresses inside a text (a club's post: "our new TikTok: tiktok.com/@club/video/1"), for tapping. A bare
// common social and document addresses count without a scheme; a trailing dot or bracket stays text.
const IN_TEXT = /(?:https?:\/\/|(?:www\.)?(?:t\.me|instagram\.com|tiktok\.com|youtube\.com|youtu\.be|discord\.gg|discord\.com|docs\.google\.com)\/)[^\s<>"«»]+/gi;
export function linked(text: string): { s: string; url?: string }[] {
  const out: { s: string; url?: string }[] = [];
  let i = 0;
  for (const m of text.matchAll(IN_TEXT)) {
    const s = m[0].replace(/[.,;:!?)\]'’»]+$/, '');
    const url = /^https?:/i.test(s) ? s : `https://${s}`;
    try {
      const u = new URL(url);
      if (!['http:', 'https:'].includes(u.protocol) || u.username || u.password) continue;
    } catch { continue; } // malformed addresses remain plain text
    out.push({ s: text.slice(i, m.index) }, { s, url });
    i = m.index + s.length;
  }
  out.push({ s: text.slice(i) });
  return out.filter((p) => p.s);
}
/** the text's Instagram, TikTok and YouTube links, at most two: a button each under the post */
export const videoLinks = (text: string) =>
  [...new Set(linked(text).flatMap((p) => (p.url ? [p.url] : [])))]
    .map((url) => ({ url, ...social(url) })).filter((x) => ['instagram', 'tiktok', 'youtube'].includes(x.kind)).slice(0, 2);
/** a post's links as buttons (a bare invite link in a story looked broken): each address once, at most
 *  two, a Telegram group's invite "join" and any other t.me "open"; `rest` is the text with those addresses taken out */
export function linkButtons(text: string): { buttons: { url: string; kind: SocialKind; join: boolean }[]; rest: string } {
  const parts = linked(text);
  const urls = [...new Set(parts.flatMap((p) => (p.url ? [p.url] : [])))].slice(0, 2);
  return { buttons: urls.map((url) => ({ url, kind: social(url).kind, join: /t\.me\/(\+|joinchat\/)/i.test(url) })),
    rest: parts.map((p) => (p.url && urls.includes(p.url) ? '' : p.s)).join('').replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim() };
}
