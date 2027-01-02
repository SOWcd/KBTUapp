<script lang="ts">
  // A post as the whole screen. It is not a window over the feed: the feed parts at the post (split.ts). The post goes
  // up to the top out of its own row with what stood above it, what stood under it goes down with the tab bar, and
  // this screen is what was between them: the answers under the post, the field at the screen's end, uncovered as the
  // lower piece leaves. One movement on one clock, every surface solid: nothing fades over another's words. Back is
  // the same film backwards: the post lands in its row. Only transforms move (the clip is two that cancel out).
  // The answers are the post's whole talk, the app's and the Telegram group's, oldest first. One person's in a row
  // read as one: the face and the name once, at the first. An answer is answered by the plain "Reply" under it, by a swipe
  // to the left, as in Telegram (ui/swipeReply.ts), or from its dots: the field then says whom. A tap on its words starts
  // nothing. While the keyboard is up, a tap anywhere over the field, or a drag down, only puts it away (hush); what was
  // typed and whom it answers stay. The talk rides with the keyboard: what was read stays over the field (fit). Mine go out one after another in the order
  // written while the field stays free and focused; each says where it stands until it is out. On my own anonymous post
  // I answer as its mask (the author's own route), the switch on each time; switched off, signed as anyone's comment.
  import { flushSync, onMount, tick, untrack } from 'svelte';
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import Copy from '@lucide/svelte/icons/copy';
  import Ban from '@lucide/svelte/icons/ban';
  import Flag from '@lucide/svelte/icons/flag';
  import Pencil from '@lucide/svelte/icons/pencil';
  import Reply from '@lucide/svelte/icons/reply';
  import KriIcon from '../../ui/KriIcon.svelte';
  import Trash2 from '@lucide/svelte/icons/trash-2';
  import UserRound from '@lucide/svelte/icons/user-round';
  import Linked from '../../ui/Linked.svelte';
  import DaysInRow from '../../ui/DaysInRow.svelte';
  import { menu, type MenuItem } from '../../ui/menu';
  import { copyText } from '../../ui/copy';
  import { calm } from '../../ui/fold';
  import { swipeReply } from '../../ui/swipeReply';
  import { wrapTab } from '../../ui/tabWrap';
  import { api, ApiErr, type ChannelComment, type ChannelFeedPost, type CommentKind, type Media } from '../../lib/api';
  import { i18n, t, type Key } from '../../lib/i18n/index.svelte';
  import { fw } from '../../lib/i18n/forumb';
  import { ago, nowTs } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { count, type ForumRoad } from '../../lib/stats';
  import { steady } from '../../lib/steady';
  import { askReplies } from '../../lib/state/going';
  import { close, hideChrome, overlays, removeOverlay, say, type Overlay } from '../../lib/state/ui.svelte';
  import { areaOn, guestHere, session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { KB_EASE, KB_MS, keyboard } from '../../lib/state/keyboard.svelte';
  import { motion } from '../../ui/motion';
  import { pages } from '../../lib/state/channel.svelte';
  import { data } from '../../lib/state/data.svelte';
  import { hear } from '../../lib/state/wire';
  import { withTerms } from '../../lib/state/terms';
  import { addressed, blockAuthor, confirmed, draft, lost, me, nameOf, noReply, privatePhoto, showPhotos, threads, translationKey, type PostTranslation, type ThreadTranslation } from './shared.svelte';
  import { ride } from './ride.svelte';
  import { slide, split } from './split';
  import Field, { type Message } from './Field.svelte';
  import Post from './Post.svelte';
  import Who from './Who.svelte';
  import { compose } from './Write.svelte';

  let { overlay, post: first, from = null, road, postTranslation }: { overlay: Overlay; post: ChannelFeedPost; from?: HTMLElement | null; postTranslation?: PostTranslation;
    /** opened by the row's answer button or empty field: the field here takes the focus at once */
    road?: ForumRoad } = $props();

  const id = untrack(() => first.id);
  // the feed's own row while it holds one (live news lands on it), else the one this screen was opened with, asked
  // again when it changes
  let fresh = $state<ChannelFeedPost | null>(null);
  const post = $derived(pages.new.posts?.find((p) => p.id === id) ?? fresh ?? first);
  const mask = $derived(post.mine && post.anon); // my anonymous post: I answer as its mask, or signed (a stranger's comment to everyone else)
  const live = $derived(post.status === 'live'); // my own hidden post, from the bot's link: the card alone, no answers to read or write
  const demo = $derived(!!session.me?.demo);
  let sending = $state<ChannelComment[]>([]); // mine on their way
  let offline = $state(false);
  const all = $derived(threads[id] ? [...threads[id], ...sending] : sending.length ? sending : null);
  // others' private answers to my masked post would tell whose it is: they wait behind its own menu
  let opened = $state(false);
  const letters = $derived(mask && !opened ? all?.filter((c) => c.private && !c.mine).length ?? 0 : 0);
  const list = $derived(all?.filter((c) => !(post.sensitive && !post.anon && c.assistant) && !(letters && c.private && !c.mine)) ?? null);
  let threadTranslation = $state<ThreadTranslation | null>(null);
  function translatedBody(c: ChannelComment): string {
    const batch = threadTranslation;
    if (!areaOn('translate') || c.state !== 'sent' || c.private || c.assistant || batch?.lang !== i18n.lang || batch.source !== post.body) return c.body;
    const item = batch.items[translationKey(c)];
    return item?.source === c.body ? item.text : c.body;
  }
  // a quote reads as its comment does; one older than the list keeps its own words
  function quoteBody(q: { id: number; tg: boolean; body: string }): string {
    const c = list?.find((c) => c.id === q.id && c.tg === q.tg && !c.private && !c.assistant);
    return c && translatedBody(c) !== c.body ? translatedBody(c) : q.body;
  }
  let to = $state<ChannelComment | null>(untrack(() => {
    const c = draft.get(id) && addressed.get(id); // a kept draft's own addressee; a letter behind the menu isn't named
    return c && !(mask && c.private && !c.mine) ? c : null;
  }));
  $effect(() => { if (to) addressed.set(id, to); else addressed.delete(id); });

  let root: HTMLElement, clip: HTMLElement, inner: HTMLElement, bg: HTMLElement, sc: HTMLElement, head: HTMLElement, rest: HTMLElement, bar: HTMLElement;
  let field = $state<Field>();
  let gone = false;
  let set = $state(false); // in place: the screen is the ground itself, the feed under it rests
  const lift = ride();
  /** how far the post's row in the feed is from the post here; null: no row to rise from or fall into */
  const gap = () => (from?.isConnected ? from.getBoundingClientRect().top - head.getBoundingClientRect().top : null);
  /** the movement fits: there is a row, motion is wanted, the tabs are a bar (not a wide window's rail), the row is near */
  const fits = (dy: number | null): dy is number => dy != null && !calm() && innerWidth < 800 && Math.abs(dy) <= innerHeight;

  // The one movement, forwards (opening) or backwards. The post and its answers travel `dy` on the ground they stand
  // on (bg, from the post's top down); the clip's lower edge is the lower piece's upper edge, so the answers and the
  // field show only where the feed has left; the feed's own parts and the bar travel with them (split.ts).
  let film: Animation[] = [], lifted: HTMLElement[] = [], undo: (() => void) | null = null;
  const clock = (back: boolean): KeyframeAnimationOptions => { const m = motion(); return { duration: back ? m.slow * 0.8 : m.slow, easing: m.easeSpring, fill: 'both' }; };
  function play(dy: number, back: boolean): Animation {
    const time = clock(back);
    const { down, parts } = split(from!, -dy);
    // Back with the answers read further down: the scroller cut the post off at its own upper edge on the way to its
    // row (the row was empty until the film's last frame). For the way back it stops being a scroller: what was
    // scrolled away is the first part of the path
    const s = back ? sc.scrollTop : 0;
    if (s) sc.style.overflow = 'visible';
    bg.style.top = `${head.getBoundingClientRect().top - root.getBoundingClientRect().top}px`;
    // the tab bar and the plus travel over this screen, as they lay over the feed: under it (a sheet's place) a post
    // that reached the screen's end hid them at once, and on Back they popped in after the film
    lifted = parts.map(([el]) => el).filter((el) => el.matches('.dock, .plus'));
    for (const el of lifted) el.style.zIndex = 'calc(var(--z-sheet) + 1)';
    // backwards is the same path on the same curve (split.ts slide); `o`: where it stands on its screen
    const run = (el: Element, f: Keyframe[]) => el.animate(back ? f.reverse() : f, time);
    const at = (el: Element, y: number, o = 0) => run(el, [{ transform: `translate3d(0,${y}px,0)` }, { transform: `translate3d(0,${o}px,0)` }]);
    // a row at the screen's very end leaves the field no feed to come out from under: it comes up the rest of the way
    film = [at(clip, -down), at(inner, down), at(sc, dy - s, -s), at(bg, dy - s, -s), at(bar, Math.max(0, 130 - down)),
      ...parts.map(([el, by, fade]) => slide(el, by, fade, back, time))];
    // the answerers' faces before the count are the row's alone (Post): they thin out as the post leaves its row (the
    // count itself ends the row and stays where it is)
    const faces = head.querySelector<HTMLElement>('.faces');
    if (faces) film.push(run(faces, [{ opacity: 1 }, { opacity: 0 }]));
    return film[0];
  }
  // Back while it still opens: every part goes home from where it is, on the way back's own clock and curve (the
  // opening run backwards crept off, then slammed into its row). Home is where its opening began.
  function turnBack(): Animation {
    const time = clock(true);
    const parts = film.map((a) => {
      const e = a.effect as KeyframeEffect, el = e.target!, now = getComputedStyle(el), home = e.getKeyframes()[0];
      return { el, way: [{ transform: now.transform, opacity: now.opacity }, { transform: (home.transform as string | undefined) ?? 'none', opacity: 1 }] };
    });
    film.forEach((a) => a.cancel());
    film = parts.map(({ el, way }) => el.animate(way, time));
    return film[0];
  }
  const rest0 = () => { film.forEach((a) => a.cancel()); film = []; for (const el of lifted) el.style.zIndex = ''; lifted = []; };

  // What comes after the screen comes in, never swaps in one frame: the answers fade in where the grey rows stood, and
  // mine rises into the talk's end in the tap's frame. Opacity and a transform; reduced motion: the fade alone, short.
  const arrive = (el: Element, rise = false) => {
    const m = motion(), still = calm();
    el.animate([{ opacity: 0, transform: rise && !still ? 'translate3d(0,8px,0)' : 'none' }, { opacity: 1, transform: 'none' }], { duration: still ? m.fast : m.base, easing: m.ease });
  };
  let read = untrack(() => !!list); // the answers were here when the screen opened: nothing to bring in
  $effect(() => { if (list && !read) { read = true; arrive(rest); } });
  const sent = (node: HTMLElement) => arrive(node, true);

  // read again until none of mine is on its way ("goes out in a few seconds"); never while one is being sent (its row
  // and its stand-in would both show)
  let again: ReturnType<typeof setTimeout> | undefined, closed = false, turn = 0, going = 0, missed = false;
  let loading = 0; // when the read on its way began: a later one waits for it, unless its line looks dead (iOS)
  let line: Promise<unknown> = Promise.resolve(); // mine go one after another, in the order written
  let cursor = $state<string | null>(null), paging = $state(0) /* when, as `loading` */, depth = 1, latestCount = 0;
  const commentKey = (c: ChannelComment) => `${c.private ? 'p' : c.assistant ? 's' : c.tg ? 't' : 'a'}${c.id}`;
  function prepend(older: ChannelComment[], newer: ChannelComment[]) {
    const ids = new Set(older.map(commentKey));
    return [...older, ...newer.filter((c) => !ids.has(commentKey(c)))];
  }
  // whoever moves the turn on drops the read on its way, so it also frees the line for the next one
  const drop = () => { if (loading) missed = true; loading = paging = 0; return ++turn; };
  const running = (at: number) => at && Date.now() - at < 15_000;
  async function load() {
    if (closed) return;
    if (going || running(paging) || running(loading)) { missed = true; return; }
    loading = Date.now(); paging = 0; missed = false;
    const n = ++turn;
    try {
      let page = await api.channelThread(id), items = page.items;
      const count = items.length;
      let read = 1;
      // Recheck only pages the reader has opened, so removals and block changes reach older rows too.
      for (; read < depth && page.cursor && !closed && n === turn && !going; read++) {
        loading = Date.now();
        page = await api.channelThread(id, page.cursor);
        items = prepend(page.items, items);
      }
      if (closed || n !== turn) return;
      if (going) { missed = true; return; }
      latestCount = count; depth = read;
      offline = false; threads[id] = items; cursor = page.cursor;
      clearTimeout(again);
      if (items.some((c) => c.mine && (c.state === 'soon' || c.state === 'checking'))) again = setTimeout(load, 12_000);
    } catch { if (!closed && n === turn) offline = true; }
    finally {
      if (n === turn) {
        loading = 0;
        if (missed && !going && !closed) void load();
      }
    }
  }

  onMount(() => {
    const opener = document.activeElement as HTMLElement | null; // the feed's reader comes back to the post they opened
    undo = hideChrome(false, true);
    const dy = gap();
    if (!fits(dy)) { set = true; root.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 160 }); }
    else {
      from!.style.visibility = 'hidden'; // the row itself is what moves: no second copy left behind
      play(dy, false).onfinish = () => { if (gone) return; set = true; flushSync(); rest0(); };
    }
    if (live) load();
    const deaf = hear((news) => {
      if (live && (news.reset || news.topics?.fc?.includes(id))) load();
      if (pages.new.posts?.some((p) => p.id === id) || !(news.reset || news.gone?.includes(id) || news.posts?.some((p) => p.id === id))) return;
      api.channelPost(id).then((p) => { fresh = p; }, (e) => { if (e instanceof ApiErr && e.code === 'not_found') close(overlay.id, false); });
    });
    const wrap = (e: KeyboardEvent) => wrapTab(e, root);
    root.addEventListener('keydown', wrap);
    // its author blocked in the iPhone app: the post leaves the screen too; a block undone: their answers are back
    const blocked = (e: Event) => {
      if (!post.anon && post.person?.id === (e as CustomEvent<number>).detail) close(overlay.id, false);
      else if (live) { drop(); void load(); }
    };
    const unblocked = () => { if (live) load(); };
    addEventListener('kb:blocked', blocked); addEventListener('kb:unblocked', unblocked);
    root.focus({ preventScroll: true });
    if (road) field?.focus();
    return () => { closed = true; clearTimeout(again); undo?.(); deaf(); removeEventListener('kb:blocked', blocked); removeEventListener('kb:unblocked', unblocked); rest0(); if (from) from.style.visibility = '';
      if (depth > 1) threads[id] = latestCount ? threads[id]?.slice(-latestCount) ?? [] : [];
      const at = document.activeElement; // nobody's, or still in here: not taken from a screen opened meanwhile
      if (opener?.isConnected && !opener.matches('input, textarea, [contenteditable]') && (!at || at === document.body || root.contains(at))) opener.focus({ preventScroll: true }); };
  });

  // ---- the keyboard: how it goes, and what stays in sight over the field while it is up
  /** the field lets go of the keyboard; its words and its addressee stay */
  function quiet() {
    const at = document.activeElement as HTMLElement | null;
    if (at && root.contains(at)) at.blur();
  }
  let finger = $state(false); // on the talk
  /** With the keyboard up a tap on the talk (a photo, a link or a name too) only puts it away, and so does a drag down,
   *  the scroll going on under it; "Reply" alone goes through, a swipe to the left is swipeReply's. With no keyboard
   *  nothing is held back: every link and photo has its first tap. */
  const hush = (node: HTMLElement) => {
    let x = 0, y = 0, up = false, spent = false; // spent: this press has put the keyboard away, its click is nobody's
    const down = (e: PointerEvent) => { finger = true; spent = false; up = e.isPrimary && !e.button && keyboard.h > 0; if (e.isPrimary) { x = e.clientX; y = e.clientY; } };
    const move = (px: number, py: number) => {
      if (!up) return;
      const dx = Math.abs(px - x), dy = py - y;
      if (dx > 10 && dx > Math.abs(dy)) up = false; // sideways: a swipe, the photos' strip
      else if (dy > 16) { up = false; quiet(); }
    };
    const point = (e: PointerEvent) => { if (e.pointerType === 'mouse' && !e.buttons) up = false; if (e.isPrimary) move(e.clientX, e.clientY); }; // (a mouse let go elsewhere drags nothing)
    const touch = (e: TouchEvent) => { if (e.touches.length === 1) move(e.touches[0].clientX, e.touches[0].clientY); else up = false; }; // goes on once the browser scrolls: the pointer's own moves end there
    const release = (e: PointerEvent) => {
      const was = up;
      finger = up = false; // a mouse moving on after its tap is no drag
      if (!was || Math.hypot(e.clientX - x, e.clientY - y) > 10 || (e.target as Element).closest('.reply')) return;
      spent = true;
      quiet();
    };
    const click = (e: MouseEvent) => { if (spent && e.detail) { e.stopPropagation(); e.preventDefault(); } spent = false; }; // (a screen reader's own click, detail 0, goes through)
    const end = () => { finger = up = false; };
    node.addEventListener('pointerdown', down); node.addEventListener('pointermove', point); node.addEventListener('pointerup', release);
    node.addEventListener('touchmove', touch, { passive: true }); node.addEventListener('touchend', end); node.addEventListener('touchcancel', end); node.addEventListener('click', click, true);
    return () => {
      node.removeEventListener('pointerdown', down); node.removeEventListener('pointermove', point); node.removeEventListener('pointerup', release);
      node.removeEventListener('touchmove', touch); node.removeEventListener('touchend', end); node.removeEventListener('touchcancel', end); node.removeEventListener('click', click, true);
    };
  };

  // The talk's room at its end is the keyboard and the field as it stands (its lines, whom it answers). As they rise the
  // talk goes up by as much, so the last answers in sight stay in sight; the one being answered comes to stand over the
  // field. As they go, a talk read to its end comes down with them. The place is set at once, the way there is a
  // transform on the keyboard's own clock: one movement with the field, and no layout on the way.
  let tall = $state(0), room = 0, field0 = 0, whom: string | null = null;
  $effect(() => {
    const h = lift.h, b = tall, k = to && keyOf(to);
    if (finger && h < room) return; // the finger still holds the talk: its room goes once it is let go
    untrack(() => fit(h, b, k));
  });
  function fit(h: number, b: number, k: string | null) {
    if (gone) return;
    const was = sc.scrollTop, more = field0 ? h + b - room - field0 : 0, picked = !!k && (k !== whom || h > room);
    room = h; field0 = b; whom = k;
    sc.style.setProperty('--room', `${h}px`); sc.style.setProperty('--tall', `${b}px`);
    if (!set) return; // it still opens: one movement at a time
    let y = was;
    const row = picked ? rest.querySelector<HTMLElement>(`[data-c="${k}"]`) : null;
    if (row) {
      const c = getComputedStyle(sc), top = rest.offsetTop + row.offsetTop;
      y = Math.max(Math.min(was, top - parseFloat(c.paddingTop)), top + row.offsetHeight - (sc.clientHeight - parseFloat(c.paddingBottom)));
    } else if (more > 0) y = was + more;
    y = Math.max(0, Math.min(y, sc.scrollHeight - sc.clientHeight));
    if (y !== sc.scrollTop) sc.scrollTop = y;
    const by = y - was;
    if (Math.abs(by) < 1 || calm()) return;
    for (const el of [head, rest]) el.animate([{ transform: `translate3d(0,${by}px,0)` }, { transform: 'translate3d(0,0,0)' }], { duration: KB_MS, easing: KB_EASE, composite: 'add' });
  }

  function leave() {
    if (gone) return;
    gone = true;
    quiet();
    // nor does it take the focus again: a double tap's second press, made into a mouse's by the iPhone, raised the
    // keyboard over the field on its way out. (Not `inert`: a swipe over it would latch the scroll, ui/Sheet)
    root.addEventListener('mousedown', (e) => e.preventDefault(), true);
    // and takes no taps, like a leaving Sheet: a tap right after Back met the post's photo on its way home and opened it
    root.addEventListener('click', (e) => { e.stopPropagation(); e.preventDefault(); }, true);
    const done = () => removeOverlay(overlay.id);
    // the tab bar comes back in the same movement, not after it
    undo?.(); undo = null;
    if (film.length && film[0].playState === 'running') { turnBack().onfinish = done; return; }
    const dy = gap();
    if (!fits(dy)) { root.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 160, fill: 'forwards' }).onfinish = done; return; }
    const first = play(dy, true);
    set = false; flushSync(); // the feed shows again where the film says, in the frame the film starts
    first.onfinish = done;
  }
  $effect(() => { if (overlay.closing) untrack(leave); });
  $effect(() => { overlay.title = t('fct.title'); overlay.icon = MessageCircle; }); // the capsule names the screen

  function reason(e: unknown): string {
    const why: Record<string, Key> = { links: 'fc.links', signature: 'fc.signature', short: 'fc.short', to: 'fct.gone', long: 'fc.long', twice: 'fct.twice' };
    return t(!(e instanceof ApiErr) ? 'common.error' : e.code === 'rate_limited' ? 'fct.slow' : why[e.message] ?? 'common.error');
  }

  // mine stands at the end in the tap's frame; the field is free at once for the next
  function send(m: Message) {
    const re = m.private ? null : to;
    const temp: ChannelComment = {
      id: -Date.now(), body: m.body, at: nowTs(), state: 'checking', mine: true, anon: m.anon, nick: null, name: m.anon ? null : m.org?.name ?? me().name, org: m.org, ours: !!m.org,
      person: m.anon || m.org ? null : me(), flame: m.anon || m.private || m.org ? undefined : data.myCard?.flame, tg: false, private: m.private || undefined, photos: m.photos.map((p) => p.media!),
      to: re ? { id: re.id, tg: re.tg, body: re.body.slice(0, 140), photo: !!re.photos?.length, kind: re.kind, mine: re.mine, anon: re.anon, nick: re.nick, name: re.name, org: re.org ?? undefined } : null,
    };
    drop(); going++; // a read from before it would land over it
    sending.push(temp);
    to = null;
    void tick().then(() => sc.scrollTo({ top: sc.scrollHeight, behavior: calm() ? 'auto' : 'smooth' }));
    line = line.then(() => deliver(temp, m, re));
  }
  async function deliver(temp: ChannelComment, m: Message, re: ChannelComment | null) {
    const target = re ? { id: re.id, tg: re.tg } : undefined, ids = m.photos.map((p) => String(p.id)), mark = `${id}:${m.body}`;
    const out = () => { sending = sending.filter((c) => c.id !== temp.id); };
    try {
      const r = m.private ? await api.newPrivateChannelAnswer(id, m.body, m.anon)
        : mask && m.anon ? await api.newChannelReply(id, m.body, '', target, ids, lost.has(mark)) : await api.newChannelComment(id, m.body, m.anon, target, ids, lost.has(mark), m.org?.id);
      lost.delete(mark);
      const placed: ChannelComment = { ...temp, id: r.id, at: r.at, state: r.state, body: r.body, photos: r.photos, nick: r.nick ?? null };
      threads[id] = [...(threads[id] ?? []).filter((c) => c.id !== r.id || !!c.private !== !!placed.private || c.tg || c.assistant), placed];
      out(); haptic.ok(); count('do.comment');
      if (!m.private && r.state !== 'held') askReplies('comment');
      if (road) count(`forum.${road}`); // which road brings answers: no post and no person in it
      if (r.state === 'held') say(t('fcr.heldSay'), 'thinking_face_3d');
      else if (!closed) { clearTimeout(again); again = setTimeout(load, m.private ? 0 : 22_000); }
    } catch (e) {
      out();
      // a resend of one that went in (its answer was lost): the thread shows it, the words aren't put back
      if (noReply(e)) lost.add(mark); else lost.delete(mark);
      if (e instanceof ApiErr && e.message === 'duplicate') { if (!closed) load(); }
      else if (!closed) { field?.giveBack(m, reason(e)); if (!m.private) to ??= re; }
      else { draft.add(id, { text: m.body, anon: m.anon, secret: m.private, shots: m.photos, poll: null, org: m.org }); if (re) addressed.set(id, re); } // the screen is gone: the words wait in its draft, under their face, for whom they were
    } finally {
      going--;
      if (missed && !going) { missed = false; if (!closed) load(); }
    }
  }

  // only one out in the group can be answered there: not a private answer, the assistant's, or one still on its way
  const canReply = (c: ChannelComment) => confirmed() && !demo && c.id > 0 && c.state === 'sent' && !c.private && !c.assistant;
  // who signs stays as the field's switch says; a swipe has already ticked
  function answer(c: ChannelComment, felt = false) { to = c; if (!felt) haptic.select(); field?.focus(); }
  const keyOf = (c: { id: number; tg: boolean }) => `${c.tg ? 't' : 'a'}${c.id}`;
  const isTo = (c: ChannelComment) => !!to && !c.private && !c.assistant && keyOf(to) === keyOf(c); // by its key: the talk read again is new objects
  // a tap on an answer's quote brings up the one it answers
  type CommentPointer = { id: number; tg: boolean };
  const rowOf = (c: CommentPointer) => rest.querySelector(`[data-c="${keyOf(c)}"]`);
  async function earlier(quote?: CommentPointer) {
    if (!cursor || running(paging) || going) return;
    const n = drop();
    try {
      while (cursor) {
        paging = Date.now() || 1; // (a test's clock starts at 0)
        const page = await api.channelThread(id, cursor);
        if (closed || n !== turn) return;
        const hold = !quote ? steady(sc, 'data-c', new Set((list ?? []).map(keyOf))) : null;
        threads[id] = prepend(page.items, threads[id] ?? []);
        cursor = page.cursor;
        depth++;
        if (hold) void tick().then(hold);
        if (!quote || threads[id].some((c) => !c.private && !c.assistant && keyOf(c) === keyOf(quote))) break;
      }
    } catch { if (!closed && n === turn) say(t('common.error'), 'warning_3d'); }
    finally {
      if (n === turn) {
        paging = 0;
        if (missed && !going && !closed) void load();
      }
    }
  }
  async function jump(c: CommentPointer) {
    if (!rowOf(c)) { await earlier(c); await tick(); }
    if (!closed) rowOf(c)?.scrollIntoView({ block: 'center', behavior: calm() ? 'auto' : 'smooth' });
  }

  const editing = new Set<number>();
  function edit(c: ChannelComment) {
    haptic.tap();
    compose({ body: c.body, anon: c.anon, org: c.org, edit: { id: c.id, was: c.body, ids: [], comment: {
      photo: !!c.photos?.length,
      active: () => !gone && overlays.filter((o) => !o.closing).at(-1)?.id === overlay.id,
      save: (body) => saveEdit(c, body),
    } } });
  }

  async function saveEdit(c: ChannelComment, body: string) {
    const same = (x: ChannelComment) => x.id === c.id && !x.tg && !x.private && !x.assistant;
    const show = (body: string, edited?: boolean) => {
      const quote = [...body].slice(0, 140).join('');
      if (threads[id]) threads[id] = threads[id].map((x) => {
        if (same(x)) return { ...x, body, edited };
        if (x.to && !('gone' in x.to) && !x.to.tg && x.to.id === c.id) return { ...x, to: { ...x.to, body: quote } };
        return x;
      });
      if (to && same(to)) to = { ...to, body, edited };
    };
    editing.add(c.id);
    going++; turn++; loading = 0; // reads started before the edit may still hold the old words
    show(body, true);
    try {
      const saved = await api.editChannelComment(c.id, body);
      show(saved.body, saved.edited);
    } catch (e) {
      show(c.body, c.edited);
      throw e;
    } finally {
      editing.delete(c.id);
      going--;
      load();
    }
  }

  async function remove(c: ChannelComment) {
    if (!await sheets.ask({ title: t('fcr.deleteAsk'), text: t(c.private ? 'fplus.deletePrivate' : 'fct.deleteText'), ok: t('fc.delete'), cancel: t('common.cancel'), danger: true })) return;
    const key = commentKey(c), before = threads[id] ?? [], at = before.findIndex((x) => commentKey(x) === key);
    if (at < 0) return;
    drop(); going++;
    threads[id] = before.filter((x) => commentKey(x) !== key);
    if (isTo(c)) to = null;
    haptic.ok();
    try { await api.deleteChannelComment(id, c); }
    catch {
      const current = threads[id] ?? [];
      threads[id] = [...current.slice(0, at), c, ...current.slice(at)];
      haptic.error(); say(t('common.error'), 'pleading_face_3d');
    } finally {
      going--;
      if (!closed) void load();
    }
  }
  const report = (c: ChannelComment) => sheets.reportChat({ heading: t('rep.ask.comment'), fact: t('rep.toMods'), go: t('cm.report'), run: async () => {
    try { await api.reportChannelComment(id, c); haptic.ok(); say(t('fct.reported'), 'locked_3d'); } catch { haptic.error(); say(t('common.error'), 'pleading_face_3d'); }
  } }, c.body.slice(0, 120) || holds(c));
  function more(e: MouseEvent, c: ChannelComment) {
    const items: MenuItem[] = [];
    if (canReply(c)) items.push({ label: t('fct.reply'), icon: Reply, onselect: () => answer(c) });
    if (confirmed() && live && c.mine && !c.tg && !c.private && !c.assistant && (c.state === 'sent' || c.state === 'soon') && !editing.has(c.id)) {
      items.push({ label: t('fc.editPost'), icon: Pencil, onselect: () => edit(c) });
    }
    if (c.body) items.push({ label: t('tgc.copy'), icon: Copy, onselect: () => void copyText(c.body, t('tgc.copied')) });
    const wrote = c.by; // a club's answer: who of the team wrote it (the server says so to that team alone)
    if (wrote) items.push({ label: fw('forumb.by', { name: wrote.name }), icon: UserRound, onselect: () => sheets.person(wrote.id) });
    if (c.org ? c.ours : c.mine) items.push({ label: t('fc.delete'), icon: Trash2, destructive: true, onselect: () => void remove(c) });
    else if (!c.mine && !c.private && !c.assistant && (confirmed() || guestHere())) {
      items.push({ label: t('cm.report'), icon: Flag, destructive: true, onselect: () => void report(c) });
      const by = c.anon ? null : c.person;
      if (by && guestHere()) items.push({ label: t('person.block'), icon: Ban, destructive: true, onselect: () => void blockAuthor(by) });
    }
    menu(e.currentTarget as Element, items, 'end');
  }
  async function photos(c: ChannelComment, i: number, el: Element) {
    const all: Media[] = await Promise.all((c.photos ?? []).map(async (m) => ({ ...m, url: await privatePhoto(m.url), thumb: await privatePhoto(m.thumb) })));
    if (!closed) showPhotos(all, i, el);
  }

  /** One person's answers in a row (within ten minutes of each other) read as one: the face and the name once, at the
   *  first. My mask is one under a post; another's is told by its nick alone. */
  const author = (c: ChannelComment) => c.assistant ? 's' : c.private ? `p${c.id}`
    : `${c.mine}${c.anon ? `m${c.mine ? '' : c.nick ?? c.id}` : c.org ? `o${c.org.id}` : c.person ? `u${c.person.id}` : `t${c.name}`}`;
  const together = (a: ChannelComment | undefined, b: ChannelComment | undefined) => !!a && !!b && b.at - a.at < 600 && author(a) === author(b);
  // what a wordless one is, in the app's language: the server sends the kind alone (none: one from before kinds were kept)
  const holds = (c: { tg: boolean; kind?: CommentKind | null }) => t(c.kind ? `fct.kind.${c.kind}` : c.tg ? 'fct.kind.other' : 'fc.photo');
  const labelled = (c: ChannelComment) => c.tg && (c.kind && c.kind !== 'photo' && c.kind !== 'sticker' || !c.body && !c.photos?.length);
  // where mine stands until it is out, said once under the last of a run in the same state
  const standing = (c: ChannelComment, next: ChannelComment | undefined) =>
    c.mine && c.state !== 'sent' && !(together(c, next) && next!.state === c.state) ? (c.why ? c.reason ?? t(`fc.hid.${c.why}` as Key) : t(`fcr.st.${c.state}` as Key)) : '';  // hidden by the AI: what for
</script>

<div class="thread" class:set role="dialog" aria-modal="true" aria-label={t('fct.title')} tabindex="-1" bind:this={root} style:--kb="{lift.h}px" style:--kb-ms="{KB_MS}ms" style:--kb-ease={KB_EASE}>
  <div class="clip" bind:this={clip}><div class="in" bind:this={inner}>
  <div class="bg" bind:this={bg}></div>
  <div class="sc scroll" bind:this={sc} {@attach hush}>
    <div class="edge" aria-hidden="true"></div>
    <div bind:this={head}><Post {post} full comments={list} {postTranslation} bind:threadTranslation letters={{ n: letters, show: () => (opened = true) }} onanswer={() => field?.focus()} ongone={() => close(overlay.id, false)} /></div>
    <div class="rest" bind:this={rest}>
      {#if !live}{:else if offline && !list?.length}
        <div class="none"><p>{t('common.offline')}</p><button onclick={load}>{t('common.retry')}</button></div>
      {:else if !list}
        {#each { length: Math.min(4, Math.max(1, post.comments)) } as _, i (i)}
          <div class="row sk" aria-hidden="true"><span class="dot"></span><span class="lines"><i></i><i></i></span></div>
        {/each}
      {:else if !list.length && !cursor}
        <div class="none"><p>{t('fct.empty')}</p></div>
      {:else}
        {#if cursor}<div class="none"><button disabled={!!paging} onclick={() => void earlier()}>{t('fc.earlier')}</button></div>{/if}
        {#each list as c, i (commentKey(c))}
          {@const next = together(list[i - 1], c)}
          {@const quote = c.to && !('gone' in c.to) ? c.to : null}
          {@const st = standing(c, list[i + 1])}
          <article class="row" class:next class:mine={c.mine} class:sending={c.id < 0} class:pending={c.mine && (c.state === 'checking' || c.state === 'soon')} class:picked={isTo(c)}
                   data-c={c.private || c.assistant ? undefined : keyOf(c)} {@attach c.id < 0 ? sent : null} {@attach swipeReply(() => (canReply(c) ? () => answer(c, true) : null))}>
            <div class="face">
              {#if next}<!-- the face stands at the first of them -->
              {:else if c.assistant}<span class="ai" aria-hidden="true"><KriIcon size={15} /></span>
              {:else}<Who org={c.org} person={c.anon ? null : c.person} name={c.anon ? '' : c.name ?? ''} size={28} />{/if}
            </div>
            <div class="main">
              {#if !next}<header>{#if c.org}<button class="name" tabindex="-1" onclick={() => { haptic.tap(); sheets.club(c.org!.id); }}>{nameOf(c)}</button>{:else if !c.anon && !c.assistant && c.person?.id}<button class="name" tabindex="-1" onclick={() => { haptic.tap(); sheets.person(c.person!.id); }}>{nameOf(c)}</button>{:else}<span class="name">{nameOf(c)}</span>{/if}{#if c.flame}<DaysInRow n={c.flame} />{/if}<span class="when">{ago(c.at)}</span></header>{/if}
              {#if c.private}<p class="mark">{t('fplus.privateLabel')}</p>{/if}
              {#if c.to}
                <button class="q" disabled={!quote} onclick={() => quote && jump(quote)}>
                  {#if quote}<b>{nameOf(quote)}</b><span>{quoteBody(quote) || (quote.photo || quote.tg ? holds(quote) : '')}</span>{:else}<i>{t('fct.gone')}</i>{/if}
                </button>
              {/if}
              {#if c.body}<div class="body"><Linked text={translatedBody(c)} /></div>{/if}
              {#if c.kind === 'sticker' && c.photos?.length}
                {@const m = c.photos[0]}
                <div class="sticker">{#await privatePhoto(calm() ? m.thumb : m.url) then src}<img {src} alt={holds(c)} decoding="async" draggable="false" />{:catch}{/await}</div>
              {:else if c.photos?.length}
                <div class="shots">
                  {#each c.photos as m, j (m.url)}
                    <button class="shot" aria-label={holds(c)} onclick={(e) => photos(c, j, e.currentTarget)}>
                      {#await privatePhoto(m.thumb) then src}<img {src} alt="" loading="lazy" decoding="async" />{:catch}{/await}
                    </button>
                  {/each}
                </div>
              {/if}
              {#if labelled(c)}<p class="mark">{holds(c)}</p>{/if}
              {#if c.edited}<p class="mark">{t('fc.edited')}</p>{/if}
              <!-- where mine stands, while it is not simply there -->
              {#if st}<p class="mark st" class:loud={c.state === 'held' || c.state === 'maybe'}>{st}</p>{/if}
            </div>
            {#if canReply(c)}<!-- a press moves no focus: with the keyboard up it stays up for the next one -->
              <button class="reply" aria-label="{t('fct.reply')}: {nameOf(c)}" onmousedown={(e) => e.preventDefault()} onclick={() => answer(c)}><Reply size={16} /></button>
            {/if}
            {#if c.id > 0}<button class="dots" aria-label={t('common.more')} aria-haspopup="menu" onclick={(e) => more(e, c)}><Ellipsis size={16} /></button>{/if}
          </article>
        {/each}
      {/if}
    </div>
  </div>
  <div class="bar" bind:this={bar}><div class="on" bind:offsetHeight={tall} {@attach lift.on}>
    {#if confirmed() && live}
      <Field bind:this={field} mode="answer" {id} myPost={mask} veil={post.anon} canPrivate={!!session.me?.forumPlus && post.topic !== 'team' && !post.org /* the daily question, a club's post: no one person to read it */} noPhotos={demo}
             to={to ? { name: nameOf(to), body: to.body || holds(to) } : null} onclearto={() => (to = null)} onsend={(m) => withTerms(() => send(m), () => field?.giveBack(m, ''))} />
    {/if}
  </div></div>
  </div></div>
</div>

<style>
  .thread { position: fixed; inset: 0; bottom: auto; height: var(--app-h, 100%); z-index: var(--z-sheet); overflow: hidden; }
  :global(:root[data-web='']) .thread { bottom: 0; height: auto; }
  .thread:focus { outline: none; }
  /* in place it is the ground itself; on the way only the post's own ground is solid (bg: from the post's top down,
     its top set by the film), what is above the post is still the feed's */
  .thread.set { background: var(--bg); }
  .clip, .in { position: absolute; inset: 0; }
  .clip { overflow: hidden; overflow: clip; }
  .bg { position: absolute; left: 0; right: 0; top: var(--page-top); height: 300%; background: var(--bg); }
  .set .bg, .thread:not(.set) .edge { visibility: hidden; }
  .sc { position: absolute; inset: 0; overflow-anchor: none; padding: var(--page-top) 0 calc(max(var(--room, 0px) + 8px, var(--float-bottom)) + var(--tall, 90px) + var(--s-5)); }
  /* the scroll edge: the words fade out under the capsule instead of running into it (a strip of the ground, no mask
     on the scroller) */
  .edge { position: sticky; top: calc(-1 * var(--page-top)); z-index: var(--z-sticky); height: var(--page-top); margin-top: calc(-1 * var(--page-top)); background: var(--bg);
    pointer-events: none; -webkit-mask-image: linear-gradient(black var(--edge-from), transparent var(--edge-to)); mask-image: linear-gradient(black var(--edge-from), transparent var(--edge-to)); }
  .rest { position: relative; isolation: isolate; border-top: 0.5px solid var(--separator); margin-top: var(--s-1); padding-top: var(--s-2); }

  .row { position: relative; display: flex; gap: var(--s-3); padding: var(--s-3) var(--gutter) var(--s-1); }
  /* one person's next answer sits close under the last: no face, no name */
  .row.next { padding-top: var(--s-1); }
  .row.pending .main { opacity: 0.55; transition: opacity var(--t-base); }
  .row.picked::before { content: ''; position: absolute; inset: 2px var(--s-2); border-radius: var(--r-m); background: var(--fill); }
  .face { position: relative; flex: none; width: 36px; display: flex; justify-content: center; }
  .main { position: relative; flex: 1; min-width: 0; }
  header { display: flex; align-items: baseline; gap: var(--s-2); padding-right: calc(var(--s-8) * 2); }
  .name { font: 600 var(--fs-body)/1.3 var(--font-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  button.name { position: relative; min-width: 0; padding: 0; border: 0; border-radius: 0; background: none; color: inherit; text-align: left; }
  .when { flex: none; font: var(--type-sub); color: var(--text-3); font-variant-numeric: tabular-nums; }
  .dots, .reply { position: absolute; top: var(--s-3); right: calc(var(--gutter) - 6px); width: 28px; height: 24px; display: grid; place-items: center; background: none; border: 0; padding: 0; color: var(--text-3); }
  .next :is(.dots, .reply) { top: 3px; }
  .dots::after { content: ''; position: absolute; inset: -8px; }
  /* the way to answer, by the dots. Its reach (44 px) goes under the links, quotes and photos beside it: their taps are theirs */
  .reply { right: calc(var(--gutter) + 34px); color: var(--text-2); }
  .reply::after { content: ''; position: absolute; inset: -10px -4px -10px -12px; }
  .ai { width: 28px; height: 28px; display: grid; place-items: center; border-radius: var(--r-full); background: var(--fill); color: var(--text-2); }
  .body { margin-top: 1px; padding-right: var(--s-8); font: 450 var(--fs-body)/1.42 var(--font-text); white-space: pre-wrap; overflow-wrap: anywhere; }
  .mark { margin: 1px 0 0; font: var(--type-sub); color: var(--text-3); }
  /* no name's line over it: its first line leaves the room for the arrow, the rest run on under it */
  .next .body::before { content: ''; float: right; width: var(--s-8); height: 1.42em; }
  .next .q { max-width: calc(100% - var(--s-8) * 2); }
  .body :global(a), .shot, .q { position: relative; z-index: 1; }
  .st.loud { color: var(--text); font-weight: 600; }
  /* what it answers: a bar, the name over one line of its words; a tap brings that answer up */
  .q { display: grid; gap: 1px; max-width: 100%; margin: 3px 0; padding: 3px var(--s-3); border: 0; border-left: 2px solid var(--text-3); border-radius: 0; background: none; color: var(--text-2); font: var(--type-sub); text-align: left; }
  .q > * { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .q b { color: var(--text); font-weight: 600; }
  .q:disabled { opacity: 1; color: var(--text-3); }
  .shots { display: flex; gap: var(--s-2); margin-top: var(--s-2); flex-wrap: wrap; }
  .shot { width: 120px; height: 120px; padding: 0; border: 0; border-radius: var(--r-s); overflow: hidden; background: var(--fill); }
  .shot img { display: block; width: 100%; height: 100%; object-fit: cover; }
  /* a sticker stands by itself, as in Telegram: no ground, no frame */
  .sticker { width: 120px; height: 120px; margin-top: var(--s-1); }
  .sticker img { display: block; width: 100%; height: 100%; object-fit: contain; object-position: left center; }
  .none { display: grid; justify-items: center; gap: var(--s-3); margin: var(--s-10) var(--gutter); text-align: center; font: var(--type-body); color: var(--text-3); }
  .none p { margin: 0; }
  .none button { height: 36px; padding: 0 var(--s-4); border: 0; border-radius: var(--r-full); background: var(--fill); color: var(--text); font: var(--type-label); }

  .sk .dot { flex: none; width: 28px; height: 28px; margin: 0 4px; border-radius: var(--r-full); background: var(--fill); }
  .lines { flex: 1; display: grid; gap: var(--s-2); padding-top: 4px; }
  .lines i { height: 10px; border-radius: var(--r-full); background: var(--fill); }
  .lines i:first-child { width: 34%; }
  .lines i:last-child { width: 78%; }
  .sk { animation: sk 1.6s ease-in-out infinite; }
  @keyframes sk { 50% { opacity: 0.45; } }

  /* the field: at the screen's end, where the tab bar stood, and 8 px over the keyboard while it is up. One transform
     says where (it rides with the keyboard); nothing else places it: a bottom that followed the home bar's safe area
     jumped when Telegram dropped that area under the keyboard. The film moves .bar, the keyboard .on. */
  .bar { position: absolute; left: var(--s-2); right: var(--s-2); bottom: 0; }
  .on { transform: translate3d(0, calc(-1 * max(var(--kb) + 8px, var(--float-bottom))), 0); transition: transform var(--kb-ms) var(--kb-ease); }
  @media (min-width: 800px) { .sc, .bar { width: min(100% - 32px, 600px); margin-inline: auto; left: 0; right: 0; } }
  @media (prefers-reduced-motion: reduce) { .sk { animation: none; } .on { transition-duration: 1ms; } }
</style>
