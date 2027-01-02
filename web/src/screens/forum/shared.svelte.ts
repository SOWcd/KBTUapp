// What the Forum's screens share (Feed, Post, Thread, Field, Write). The feed itself, its paging, reactions, polls and
// live news are the app's own (lib/state/channel*.ts); here: who I write as, drafts, open threads, my post on its way
// (a stand-in on top of the feed) and one the AI refused (it stays in my feed, to me alone, with its reason).
import { api, ApiErr, type AlbumPhoto, type ChannelComment, type ChannelFeedPost, type ChannelPollDraft, type ChannelTranslations, type ForumWhy, type Id, type Lang, type Media, type OrgRef } from '../../lib/api';
import { nickName } from '../../lib/i18n/nicks';
import { fw as t } from '../../lib/i18n/forumb';
import { data } from '../../lib/state/data.svelte';
import { asStudent, session } from '../../lib/state/session.svelte';
import { say } from '../../lib/state/ui.svelte';
import { haptic } from '../../lib/tg';
import { sheets } from '../../lib/state/sheets';
import { openers } from '../../lib/state/openers';
import { loadChannel, touched, updateChannelPosts } from '../../lib/state/channel.svelte';
import { pendingReactions, REACTIONS } from '../../lib/state/channelActions.svelte';
import { nowTs } from '../../lib/time';
import type { Spot } from '../../lib/build';
import { calm } from '../../ui/fold';
import { motion } from '../../ui/motion';

const get = (k: string) => { try { return localStorage.getItem(k); } catch { return null; } };
const put = (k: string, v: string | null) => { try { if (v) localStorage.setItem(k, v); else localStorage.removeItem(k); } catch { /* blocked: kept until the app closes */ } };

/** Who I write as: one choice for the post field and every answer field, kept on this phone. face: under masked posts,
 *  where everyone starts masked, I took the mask off once and it stays off; choosing it or sending under it anywhere puts it back. */
export const who = $state({ anon: get('kbtu.fb.anon') === '1', face: get('kbtu.fb.face') === '1' });
export function flip(): void { who.anon = !who.anon; put('kbtu.fb.anon', who.anon ? '1' : null); if (who.anon) face(false); }
export function face(on: boolean): void { who.face = on; put('kbtu.fb.face', on ? '1' : null); }

/** A photo in a field: the phone's own preview at once, the server's id once it is up (a post's: with its media). */
export type Shot = { key: number; url: string; id: Id | string | null; media: Media | null };
/** What a field holds unsent: the words, the face they were typed under, the lock (an answer for the author alone),
 *  the photos (one may still be on its way: it lands in this list) and the poll. */
export type Kept = { text: string; anon: boolean; secret: boolean; shots: Shot[]; poll: { options: string[]; days: 1 | 3 | 7 } | null; org?: OrgRef | null /* the club they were to be signed as */ };
/** Words typed and not sent, per post (0: a new post; 'sj:<id>': a subject's review; 'e:<id>': my live post's edit):
 *  they come back when the field opens again, as they were left. In memory alone and gone at sign-out: unsent words, an
 *  anonymous author's above all, are never left on a phone the next person may hold. */
const drafts = new Map<Id | string, Kept>();
/** Whom an answer under way is for, per post: kept with its draft, so words begun as a reply never go out to everyone. */
export const addressed = new Map<Id, ChannelComment>();
if (typeof window !== 'undefined') addEventListener('kb:signedOut', () => { drafts.clear(); addressed.clear(); lost.clear(); who.anon = false; put('kbtu.fb.anon', null); face(false); }); // nor the mask: it would tell the next person that this one writes under it
export const draft = {
  get: (id: Id | string) => drafts.get(id),
  set: (id: Id | string, d: Kept | null) => { if (d) drafts.set(id, d); else drafts.delete(id); },
  /** words given back to a field that is not open: before what it holds, under the more hidden face of the two */
  add: (id: Id | string, d: Kept) => {
    const was = drafts.get(id);
    drafts.set(id, was ? { text: [d.text, was.text].filter(Boolean).join('\n'), anon: d.anon || was.anon, secret: d.secret || was.secret, shots: [...d.shots, ...was.shots], poll: was.poll ?? d.poll,
      org: d.anon || was.anon ? null : d.org ?? was.org } : d);
  },
};

/** Answers whose send got no reply (post and words): the same words sent once more say so (`again`), and never go out twice */
export const lost = new Set<string>();
export const noReply = (e: unknown): boolean => !(e instanceof ApiErr) || e.code === 'unavailable';

/** The answers under each post opened this launch: a thread opened again shows them in the tap's frame. */
export const threads = $state<Record<number, ChannelComment[]>>({});
export class PostTranslation {
  current = $state<{ source: string; lang: Lang; text: string }>();
}
export type ThreadTranslation = { source: string; lang: Lang; items: ChannelTranslations };
export const translationKey = (c: ChannelComment): string => `${c.tg ? 'c' : 'r'}${c.id}`;
// blocked (PersonSheet): their signed comments leave the threads at once, an anonymous one never (it would tell whose)
if (typeof window !== 'undefined') addEventListener('kb:blocked', (e) => {
  const id = (e as CustomEvent<Id>).detail;
  for (const [k, list] of Object.entries(threads)) threads[+k] = list.filter((c) => c.anon || c.person?.id !== id);
  // the faces by the counts carry no id: all of them go, and the server's answer brings back the rest
  updateChannelPosts((posts) => posts.map((p) => (p.faces.length ? { ...p, faces: [] } : p)));
  void loadChannel();
});

/** The channel takes words, votes and reactions from KBTU-confirmed students only (a typed-in ID could be anyone's):
 *  a guest signs in first, then the tap goes on. */
export function gate(go: () => void): void {
  asStudent(() => { if (session.me?.student?.manual) sheets.login(); else go(); }, 'fp');
}
export const confirmed = (): boolean => !!session.me?.demo || (!!session.me?.student && !session.me.student.manual);

/** In the iPhone app a guest reports and blocks an author right here (App Store 1.2): a profile, with its own ⋯, opens
 *  to students alone. Undo in the toast; an anonymous author is only reported (a block would tell whose post it is). */
export async function blockAuthor(person: { id: Id; name: string }): Promise<void> {
  if (!await sheets.ask({ title: t('person.blockAsk', { name: person.name }), text: t('person.blockGuest', { name: person.name }), ok: t('person.block'), cancel: t('common.cancel'), danger: true })) return;
  try { await api.block(person.id, true); } catch { haptic.error(); say(t('common.error'), 'warning_3d'); return; }
  haptic.soft();
  updateChannelPosts((posts) => posts.filter((x) => x.anon || x.person?.id !== person.id));
  dispatchEvent(new CustomEvent('kb:blocked', { detail: person.id }));
  say(t('person.blocked'), 'waving_hand_3d_default', () => void api.block(person.id, false).then(() => { dispatchEvent(new Event('kb:unblocked')); void loadChannel(); }, () => say(t('common.error'), 'warning_3d')));
}

/** The line a post is signed with: a mask's nick in my language, else the channel's own line. Never whose mask. */
export const signOf = (p: ChannelFeedPost): string => (p.anon ? nickName(p.nick) : p.org?.name ?? p.person?.name ?? p.sign) || t('forumb.anon');
export const nameOf = (c: Pick<ChannelComment, 'anon' | 'nick' | 'name'> & { person?: ChannelComment['person']; org?: OrgRef | null; assistant?: boolean }): string =>
  c.assistant ? t('fplus.assistant') : (c.anon ? nickName(c.nick) : c.org?.name ?? c.person?.name ?? c.name) ?? t('forumb.anon');

/** Me as a signed author (the stand-in for a post or an answer on its way). */
export const me = () => ({ id: session.me?.id ?? 0, name: session.me?.name ?? '', avatar: session.me?.avatar ?? null, founder: false });
/** The bot's signature, as the server makes it: the real first name and the last initial. */
export function botSign(): string {
  const s = session.me?.student;
  return s ? `${s.firstName} ${s.lastName ? [...s.lastName][0] : ''}`.trim() : session.me?.name ?? '';
}

/** A photo picked for a post: the server's once uploaded (id). */
export type Pic = Media & { id?: Id };
/** my live post being edited: its id, its words and photos as they are now (an edit replaces photos one for one);
 *  head: a review's subject line, the server's */
export type Editing = { id: Id; was: string; ids: Id[]; head?: string;
  comment?: { photo: boolean; save: (body: string) => Promise<void>; active: () => boolean } };
/** What the writing field opens with. why: a refusal by the rules, said until I change the words; tip: the AI's reason
 *  and advice; topic: 'sj:<id>', a subject's review, or 'mc', a build
 *  (spot: its coordinates); replaces: the refused card these words come from */
export type Draft = { body?: string; anon?: boolean; photos?: Pic[]; why?: string; tip?: ForumWhy | null; poll?: ChannelPollDraft | null;
  edit?: Editing; org?: OrgRef | null; topic?: string | null; prefix?: string; spot?: Spot; replaces?: Id };

/** When the pace lets me post again (the server's word, from the last refusal or the field's opening). */
export const pace = $state({ next: null as number | null });

/** A stand-in on top of the feed while the server answers (a tap answers in the same frame). */
export function stand(text: string, anon: boolean, human = false, photos: Media[] = [], poll: ChannelPollDraft | null = null, topic: string | null = null, org: OrgRef | null = null): ChannelFeedPost {
  const temp: ChannelFeedPost = { id: -Date.now(), body: text, status: 'held', human, at: nowTs(), msg: null, anon, nick: null, sign: anon ? t('fc.nickSoon') : org?.name ?? botSign(), mine: true, topic, org, ours: !!org,
    person: anon || org || !session.me ? null : me(), flame: anon || org ? undefined : data.myCard?.flame, comments: 0, thread: null, faces: [], reactions: [], hearts: 0, hearted: false, hot: false, photos,
    ...(poll ? { poll: { ...poll, closes: null, closed: false, voted: false, total: 0, counts: null } } : {}) };
  updateChannelPosts((posts) => [temp, ...posts]);
  return temp;
}
// the feed's key for a post that was my stand-in: the stand-in's own, so the row stays the same row when the server's
// id comes (a new key swapped it for a twin, a blink at the top). shortcut: grows by one per post I send this launch
const born = new Map<Id, Id>();
export const keyOf = (p: ChannelFeedPost): Id => born.get(p.id) ?? p.id;
/** The stand-in becomes the real one (or just goes, if a refresh brought the real one already: no twin keys). */
export function land(temp: ChannelFeedPost, p: { id: Id; status: ChannelFeedPost['status']; at: number; nick: ChannelFeedPost['nick'] }, human = false, review?: ChannelFeedPost['review']): void {
  touched();
  born.set(p.id, temp.id);
  delete refused[temp.id];
  updateChannelPosts((posts) => posts.some((x) => x.id === p.id) ? posts.filter((x) => x.id !== temp.id)
    : posts.map((x) => x.id === temp.id ? { ...x, id: p.id, status: p.status, at: p.at, nick: p.nick, human, review } : x));
}
export function unstand(id: Id): void {
  delete refused[id];
  updateChannelPosts((posts) => posts.filter((x) => x.id !== id));
}

/** My post the AI refused, by its stand-in's id: the server's id for it, why, whether a moderator may still be asked;
 *  ex: the AI's own reason, once it comes (null: asked, none). The row stays in my feed until I edit, appeal or drop it. */
export type Refused = { post: Id; kind: 'noise' | 'ad'; appeal: boolean; ex?: ForumWhy | null; topic: string | null };
export const refused = $state<Record<number, Refused>>({});

/** A post's or an answer's photos full screen, from the one tapped, growing out of it. */
export function showPhotos(photos: Media[], start: number, from?: Element): void {
  const album: AlbumPhoto[] = photos.map((m, i) => ({ ...m, id: i + 1, canDelete: false, by: null, mine: false }));
  void openers.photos(album, start, undefined, undefined, from);
}

const bare = (e: string) => e.replace(/\uFE0F/g, ''); // Telegram sends a heart without its variation mark
const glyph = (e: string) => (e.startsWith('custom:') ? '✨' : e === 'paid' ? '⭐' : bare(e)); // a custom emoji (only its id comes) and a paid star as their nearest
/** One row of reactions: the app's picks and Telegram's on the channel post, each emoji once, the most first. */
export function reactionsOf(p: ChannelFeedPost): { list: { emoji: string; n: number }[]; pick: string | null; total: number } {
  const mine = pendingReactions[p.id] ?? { picks: p.picks ?? [], pick: p.pick ?? null };
  const sum = new Map<string, number>();
  for (const r of [...mine.picks, ...p.reactions]) sum.set(glyph(r.emoji), (sum.get(glyph(r.emoji)) ?? 0) + r.n);
  const list = [...sum].map(([emoji, n]) => ({ emoji, n })).filter((r) => r.n > 0).sort((a, b) => b.n - a.n);
  return { list, pick: mine.pick ? bare(mine.pick) : null, total: list.reduce((n, r) => n + r.n, 0) };
}
export const FIVE = REACTIONS.map((emoji) => ({ emoji, key: bare(emoji) }));

/** The Forum's public channel in Telegram; a client's build has no channel of ours to send its people to. */
export const CHANNEL = __BRAND__ ? null : 'https://t.me/KBTUappForum';

/** A double tap's heart, where the finger was: on the screen itself, over everything, so the row under it may be on
 *  its way home meanwhile. Still motion wanted off: the reaction's chip alone says it. */
export function heartAt(x: number, y: number): void {
  if (calm()) return;
  const el = document.createElement('span');
  el.textContent = REACTIONS[0];
  el.setAttribute('aria-hidden', 'true');
  el.style.cssText = `position:fixed;left:${x}px;top:${y}px;z-index:var(--z-toast);margin:-32px 0 0 -32px;width:64px;height:64px;display:grid;place-items:center;font-size:calc(var(--fs-t1) * 1.8);line-height:1;pointer-events:none`;
  document.body.append(el);
  el.animate([{ transform: 'scale(0.3)', opacity: 0 }, { transform: 'scale(1.15)', opacity: 1, offset: 0.3 }, { transform: 'scale(1) translateY(-8px)', opacity: 1, offset: 0.7 },
    { transform: 'scale(1) translateY(-28px)', opacity: 0 }], { duration: 700, easing: motion().easeBounce, fill: 'forwards' });
  setTimeout(() => el.remove(), 1000); // by the clock: a webview hidden meanwhile can lose the animation's end (ui.svelte.ts sweep)
}

/** An answer's photo is behind my session: read through the API into a local address (kept for the launch). */
const blobs = new Map<string, Promise<string>>();
export const privatePhoto = (path: string): Promise<string> => {
  if (!path.startsWith('/api/forum-comment-photos/')) return Promise.resolve(path);
  let got = blobs.get(path);
  if (!got) { got = api.forumCommentPhoto(path); blobs.set(path, got); got.catch(() => blobs.delete(path)); }
  return got;
};
