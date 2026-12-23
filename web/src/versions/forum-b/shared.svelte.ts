// The Forum's second look (?forum=b): what its screens share. The feed itself, its paging, reactions, polls and live
// news are the app's own (lib/state/channel*.ts); here only what this look adds: who I write as, drafts, open threads.
import { api, type AlbumPhoto, type ChannelComment, type ChannelFeedPost, type Media } from '../../lib/api';
import { nickName } from '../../lib/i18n/nicks';
import { fw as t } from '../../lib/i18n/forumb';
import { session } from '../../lib/state/session.svelte';
import { openers } from '../../lib/state/openers';
import { pendingReactions, REACTIONS } from '../../lib/state/channelActions.svelte';

const get = (k: string) => { try { return localStorage.getItem(k); } catch { return null; } };
const put = (k: string, v: string | null) => { try { if (v) localStorage.setItem(k, v); else localStorage.removeItem(k); } catch { /* blocked: kept until the app closes */ } };

/** Who I write as: one choice for the post field and every answer field, kept on this phone. */
export const who = $state({ anon: get('kbtu.fb.anon') === '1' });
export function flip(): void { who.anon = !who.anon; put('kbtu.fb.anon', who.anon ? '1' : null); }

/** Words typed and not sent, per post (0: a new post): they come back when the field opens again.
 *  shortcut: a deleted post's draft stays in storage; sweep them if the keys ever pile up */
export const draft = {
  get: (id: number) => get(`kbtu.fb.draft.${id}`) ?? '',
  set: (id: number, text: string) => put(`kbtu.fb.draft.${id}`, text.trim() ? text : null),
};

/** The answers under each post opened this launch: a thread opened again shows them in the tap's frame. */
export const threads = $state<Record<number, ChannelComment[]>>({});

/** The line a post is signed with: a mask's nick in my language, else the channel's own line. Never whose mask. */
export const signOf = (p: ChannelFeedPost): string => (p.anon ? nickName(p.nick) ?? p.sign : p.person?.name ?? p.sign) || t('forumb.anon');
export const nameOf = (c: Pick<ChannelComment, 'anon' | 'nick' | 'name' | 'person'>): string =>
  (c.anon ? nickName(c.nick) : c.person?.name ?? c.name) ?? t('forumb.anon');

/** Me as a signed author (the stand-in for a post or an answer on its way). */
export const me = () => ({ id: session.me?.id ?? 0, name: session.me?.name ?? '', avatar: session.me?.avatar ?? null, founder: false });

/** A post's or an answer's photos full screen, from the one tapped, growing out of it. */
export function showPhotos(photos: Media[], start: number, from?: Element): void {
  const album: AlbumPhoto[] = photos.map((m, i) => ({ ...m, id: m.id ?? i, canDelete: false, by: null, mine: false }));
  void openers.photos(album, start, undefined, undefined, from);
}

const bare = (e: string) => e.replace(/\uFE0F/g, ''); // Telegram sends a heart without its variation mark
/** One row of reactions: the app's picks and Telegram's on the channel post, each emoji once, the most first. */
export function reactionsOf(p: ChannelFeedPost): { list: { emoji: string; n: number }[]; pick: string | null; total: number } {
  const mine = pendingReactions[p.id] ?? { picks: p.picks ?? [], pick: p.pick ?? null };
  const sum = new Map<string, number>();
  for (const r of [...mine.picks, ...p.reactions]) if (!/^(custom:|paid$)/.test(r.emoji)) sum.set(bare(r.emoji), (sum.get(bare(r.emoji)) ?? 0) + r.n);
  const list = [...sum].map(([emoji, n]) => ({ emoji, n })).filter((r) => r.n > 0).sort((a, b) => b.n - a.n);
  return { list, pick: mine.pick ? bare(mine.pick) : null, total: list.reduce((n, r) => n + r.n, 0) };
}
export const FIVE = REACTIONS.map((emoji) => ({ emoji, key: bare(emoji) }));

/** An answer's photo is behind my session: read through the API into a local address (kept for the launch). */
const blobs = new Map<string, Promise<string>>();
export const privatePhoto = (path: string): Promise<string> => {
  if (!path.startsWith('/api/forum-comment-photos/')) return Promise.resolve(path);
  let got = blobs.get(path);
  if (!got) { got = api.forumCommentPhoto(path); blobs.set(path, got); got.catch(() => blobs.delete(path)); }
  return got;
};
