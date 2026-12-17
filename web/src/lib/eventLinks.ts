// The event page's link buttons come from the addresses organizers type in the description.
import { linked } from './social';

interface EventLink { url: string; host: string }

const MAX = 6; // a description that is mostly links still gives a short group

/** `skip`: addresses the page already shows in an action of their own (the meeting, the sign-up, the chat). */
export function eventLinks(description: string | null | undefined, skip: (string | null | undefined)[] = []): EventLink[] {
  const shown = new Set(skip.filter((s): s is string => !!s).map(key));
  const out: EventLink[] = [];
  for (const p of linked(description ?? '')) {
    if (!p.url || out.length >= MAX) continue;
    let u: URL;
    try { u = new URL(p.url); } catch { continue; }
    if (u.protocol !== 'https:' && u.protocol !== 'http:') continue;
    if (u.username || u.password) continue; // user:pass@host hides the real host
    const k = key(p.url);
    if (shown.has(k)) continue;
    shown.add(k);
    out.push({ url: p.url, host: u.hostname.replace(/^www\./, '') });
  }
  return out;
}

/** Keep the prose and any links that have no dedicated button. */
export function eventDescription(text: string, buttons: readonly string[]): string {
  if (!buttons.length) return text;
  const shown = new Set(buttons.map(key));
  return linked(text).map((p) => p.url && shown.has(key(p.url)) ? '' : p.s).join('')
    .replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
}

// the same address however typed: no scheme, www or trailing slash, the host in lower case
function key(url: string): string {
  return url.replace(/^https?:\/\//i, '').replace(/^www\./i, '').replace(/\/+$/, '').replace(/^[^/?#]+/, (h) => h.toLowerCase());
}
