<script lang="ts">
  // One post, the same in the feed's column and at the top of its own screen (so it can rise out of its row with
  // nothing changing under the eye): the author's face, the line "name · when", the words, photos, a poll, an ask for
  // help, then one quiet row: the reactions at its left, the answers (the faces of those who wrote, then the count) at
  // its right; Share waits behind the dots in the feed and stands by the answers on the post's own screen (one tap). In the feed the whole post is one tap (it opens at once); a double tap is a
  // heart, in the feed and on the post's own screen. A tap on the reactions offers the five, the heart one of them: no
  // "like" apart from the rest (a helper, Dec 24); with mine among them the chip wears a grey outline, and a tap on mine
  // takes it back.
  // My own post says where it stands while only I see it (on its way, with a moderator and why, removed, not sent);
  // one the AI refused stays in my feed, to me alone, with the reason, Edit and the way to a moderator. Once in the
  // channel it is a row like anyone's: "mine" by a mask would out its author to whoever looks at the screen, so every
  // post wears the same dots and what they hold is seen only once they are open.
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import Flame from '@lucide/svelte/icons/flame';
  import SmilePlus from '@lucide/svelte/icons/smile-plus';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import MessageCircleReply from '@lucide/svelte/icons/message-circle-reply';
  import Hand from '@lucide/svelte/icons/hand';
  import Check from '@lucide/svelte/icons/check';
  import LifeBuoy from '@lucide/svelte/icons/life-buoy';
  import BookOpen from '@lucide/svelte/icons/book-open';
  import Lightbulb from '@lucide/svelte/icons/lightbulb';
  import Vote from '@lucide/svelte/icons/vote';
  import Copy from '@lucide/svelte/icons/copy';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import Ban from '@lucide/svelte/icons/ban';
  import Lock from '@lucide/svelte/icons/lock';
  import Flag from '@lucide/svelte/icons/flag';
  import Pencil from '@lucide/svelte/icons/pencil';
  import Share from '@lucide/svelte/icons/share';
  import HeartHandshake from '@lucide/svelte/icons/heart-handshake';
  import Trash2 from '@lucide/svelte/icons/trash-2';
  import UserRound from '@lucide/svelte/icons/user-round';
  import Linked from '../../ui/Linked.svelte';
  import DaysInRow from '../../ui/DaysInRow.svelte';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import { cubicIn } from 'svelte/easing';
  import { menu, type MenuItem } from '../../ui/menu';
  import Button from '../../ui/Button.svelte';
  import { calm } from '../../ui/fold';
  import { motion } from '../../ui/motion';
  import { copyText } from '../../ui/copy';
  import { eatClick } from '../../ui/longpress';
  import { api, ApiErr, type ChannelComment, type ChannelFeedPost } from '../../lib/api';
  import { fw as t } from '../../lib/i18n/forumb';
  import { i18n, t as text, tn, type Key } from '../../lib/i18n/index.svelte';
  import { ago, dayMonthShort, nowTs, time } from '../../lib/time';
  import { haptic, openLink, shareCard } from '../../lib/tg';
  import { count, type ForumDrop, type ForumRoad } from '../../lib/stats';
  import { nameOf as subjectTitle, reviewText } from '../../lib/subjects';
  import { BUILD, spotOf, spotText } from '../../lib/build';
  import { subj } from '../../lib/state/subjects.svelte';
  import { phrase } from '../../lib/state/data.svelte';
  import { close, overlays, say } from '../../lib/state/ui.svelte';
  import { areaOn, guestHere, session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { channel, loadChannel, touched, updateChannelPosts } from '../../lib/state/channel.svelte';
  import { discardUnsent, pendingVotes, removeChannelPost, toggleComing, toggleReaction, unsent, votePoll } from '../../lib/state/channelActions.svelte';
  import { blockAuthor, CHANNEL, confirmed, FIVE, gate, heartAt, land, PostTranslation, reactionsOf, refused, showPhotos, signOf, translationKey, unstand, type Pic, type ThreadTranslation } from './shared.svelte';
  import { compose } from './Write.svelte';
  import Marked from './Marked.svelte';
  import Who from './Who.svelte';

  let { post, full = false, clock = nowTs(), letters, comments, postTranslation, threadTranslation = $bindable(null), onopen, onanswer, ongone }: {
    /** the private answers to my masked post: shown from its menu alone (Thread) */
    letters?: { n: number; show: () => void };
    post: ChannelFeedPost; full?: boolean; clock?: number; comments?: ChannelComment[] | null;
    postTranslation?: PostTranslation; threadTranslation?: ThreadTranslation | null;
    onopen?: (row: HTMLElement, road?: ForumRoad, translation?: PostTranslation) => number | void; onanswer?: () => void; ongone?: () => void;
  } = $props();

  let el: HTMLElement;
  const demo = $derived(!!session.me?.demo);
  const live = $derived(post.id > 0 && post.status === 'live' && ((post.msg ?? 0) > 0 || demo));
  const rx = $derived(reactionsOf(post));
  let shown = $state(false); // a sensitive post's words, once asked for
  const veiled = $derived(!!post.sensitive && !shown && !post.mine);
  function fail(e?: unknown) { haptic.error(); say(t(e instanceof ApiErr && e.code === 'rate_limited' ? 'fc.slow' : 'common.error'), 'pleading_face_3d'); }

  // ---- where my own post stands, while only I see it
  const rf = $derived(refused[post.id]);
  const mark = $derived.by((): { key: Key; loud?: boolean } | null => {
    if (!post.mine) return null;
    return rf ? { key: 'fc.refused', loud: true } : unsent[post.id] ? { key: 'fc.unsent', loud: true } : post.id < 0 ? { key: 'fc.checking' }
      : post.status === 'held' ? (post.human ? { key: 'fc.human', loud: true } : { key: 'fc.checking' })
      : post.status === 'hidden' ? { key: 'fc.hidden' } : !post.msg && !demo ? { key: 'fc.publishing' }
      : post.anon ? null // out under a mask: a row like anyone's, its edit's state is in the menu
      : post.edit === 'held' ? { key: 'fc.editHeld', loud: true } : post.edit === 'declined' ? { key: 'fc.editDeclined' } : null;
  });
  // the AI hid it after it went out (a threat, sexual words about a person, someone's private data), not disputed yet
  const harm = $derived(post.mine && post.status === 'hidden' && (['threat', 'sexual', 'private'] as const).find((k) => k === post.review?.kind) || null);
  // why it waits for a moderator: I sent it there, it has photos and a mask, Telegram refused it, or the AI's own words
  const said = $derived(channel.why[post.id] ?? post.review?.explain ?? null);
  const why = $derived.by((): { reason: string; fix: string | null } | null => {
    if (rf) return { reason: rf.ex?.reason ?? t(rf.kind === 'ad' ? 'fc.ad' : 'fc.noise'), fix: rf.ex?.fix ?? null };
    if (!post.mine || !post.human) return null;
    const kind = post.review?.kind;
    return kind === 'appeal' ? { reason: t('fc.appealedWhy'), fix: null } : kind === 'photo' ? { reason: t('fc.photoWhy'), fix: null }
      : kind === 'tg' ? { reason: t('fc.tgWhy'), fix: null } : harm ? { reason: said?.reason ?? t(`fc.hid.${harm}` as Key), fix: said?.fix ?? null }
      : { reason: said?.reason ?? t('fc.humanWhy'), fix: said?.fix ?? null };
  });
  const quote = $derived(rf ? rf.ex?.quote : post.mine && post.human ? said?.quote : null);
  const busy = $derived(post.mine && !rf && !unsent[post.id] && (post.id < 0 || (post.status === 'live' && !post.msg && !demo)));

  // a review: its subject over the words (in my language once the list is here), the way to that subject's card
  const sid = $derived(session.me?.subjects && post.topic?.startsWith('sj:') ? post.topic.slice(3) : null);
  const subject = $derived.by(() => {
    const s = sid ? subj.all?.subjects.find((x) => x.id === sid) : null;
    return s ? subjectTitle(s, i18n.lang) : /^\u{1F4DA}\s*([^\n]*)/u.exec(post.body)?.[1] ?? '';
  });
  // a build on the Minecraft server: its place over the words (the server's first line), one tap copies it for the game
  const build = $derived(post.topic === BUILD ? spotOf(post.body) : null);
  const words = $derived(build ? build.words : sid ? reviewText(post.body) : post.body);

  // The post at the top of a thread keeps the feed row's words during the transition.
  const localTranslation = new PostTranslation();
  const translation = $derived(postTranslation ?? localTranslation);
  const canTranslate = $derived(live && !demo && confirmed() && areaOn('translate'));
  const foreignComments = $derived(comments?.some((c) => c.lang && c.lang !== i18n.lang && c.state === 'sent' && !c.private && !c.assistant));
  const translatedPost = $derived(canTranslate && translation.current?.lang === i18n.lang && translation.current.source === post.body ? translation.current.text : null);
  const translatedThread = $derived(threadTranslation?.lang === i18n.lang && threadTranslation.source === post.body);
  const showOriginal = $derived(translatedThread || (!!translatedPost && !foreignComments));
  const offerTranslation = $derived(canTranslate && (showOriginal || foreignComments || (post.lang && post.lang !== i18n.lang)));
  const display = $derived(translatedPost === null ? words : build ? spotOf(translatedPost)?.words ?? translatedPost : sid ? reviewText(translatedPost) : translatedPost);
  let translating = $state(false), trError = $state<'fch.trCap' | 'fch.trBusy' | null>(null);

  async function translate() {
    trError = null;
    if (showOriginal) { translation.current = undefined; threadTranslation = null; return; }
    if (translating) return;
    const { id, body, lang: sourceLang } = post, lang = i18n.lang, account = session.me?.id;
    const loaded = new Map(comments?.filter((c) => c.state === 'sent' && !c.private && !c.assistant).map((c) => [translationKey(c), c.body] as const));
    const current = () => canTranslate && post.id === id && post.body === body && i18n.lang === lang && session.me?.id === account;
    translating = true;
    try {
      const result = await api.translateChannel(id, lang, full);
      if (!current()) return;
      if (sourceLang && sourceLang !== lang && result.p?.source === body) translation.current = { source: body, lang, text: result.p.text };
      const items = Object.fromEntries(Object.entries(result).filter(([key, entry]) => loaded.get(key) === entry.source));
      if (full && (result.p?.source === body || Object.keys(items).length)) threadTranslation = { source: body, lang, items };
    } catch (e) {
      if (current()) trError = e instanceof ApiErr && e.code === 'rate_limited' ? 'fch.trCap' : 'fch.trBusy';
    } finally { translating = false; }
  }

  // ---- reactions
  let five = $state(false), rxw = $state<HTMLElement>();
  let was = false; // the emoji under the finger was mine as it went down: what the tap means, whatever the server's answer changes before the finger lifts
  function react({ emoji, key }: { emoji: string; key: string }, mine = rx.pick === key) {
    five = false;
    if (!live) return;
    haptic.soft();
    gate(() => {
      if ((rx.pick === key) !== mine) return; // it is so already (signing in showed it was mine, a failed change came back): never the other way round
      count('do.heart');
      if (!mine) felt = true;
      void toggleReaction(post, emoji).catch((e) => { fail(e); void loadChannel(); });
    });
  }
  // the five go the way they came, quicker (never out in one frame); a tap on the counter meanwhile brings them back
  const shut = (_: Element) => { const still = calm(); return { duration: motion().fast, easing: cubicIn, css: (k: number) => `opacity:${k}${still ? '' : `;transform:scale(${0.4 + 0.6 * k})`}` }; };
  // mine from before the set changed keeps a place among them, so it can still be taken back
  const picks = $derived(rx.pick && !FIVE.some((f) => f.key === rx.pick) ? [...FIVE.slice(0, -1), { emoji: rx.pick, key: rx.pick }] : FIVE);
  $effect(() => {
    if (!five) return;
    const off = (e: Event) => { if (!rxw?.contains(e.target as Node)) five = false; };
    addEventListener('pointerdown', off, true);
    return () => removeEventListener('pointerdown', off, true);
  });

  // ---- from a heart to a word: the row's answer button says it in words, and its tap opens the post with the field
  // already under the thumb. A post nobody answered holds an empty field; one I have just reacted to, an ink "Reply";
  // both at once are the one field, its own button lit. Never by whose post it is (a mask's must look like anyone's,
  // to me too), and never on an ask for help or my signed post I marked as sensitive: those are answered
  // unprompted. My masked one keeps the prompt: a row without it would tell whose it is, and only I know of the mark.
  let felt = $state(false); // my reaction went on in this row, this visit
  const lit = $derived(felt && !!rx.pick);
  const asks = $derived(!full && !!onopen && !(post.sensitive && !post.anon) && !post.help && (lit || !post.comments));
  function answer() {
    haptic.tap();
    gate(() => {
      onopen?.(el, post.comments ? 'button' : 'field', translation);
      felt = false; // offered once, answered or not: a row that kept quiet only after an answer would tell of a masked one
    });
  }

  // the three shown: mine among them, first, so the outline is round my own
  const trio = $derived([...rx.list].sort((a, b) => Number(b.emoji === rx.pick) - Number(a.emoji === rx.pick)).slice(0, 3));

  // a double tap: a heart where the finger was (never taken back by a second double tap)
  function heart(e: PointerEvent) {
    if (confirmed()) heartAt(e.clientX, e.clientY); // the rest sign in first: no heart yet
    if (rx.pick !== FIVE[0].key) react(FIVE[0]); else haptic.soft();
  }
  const near = (a: { clientX: number; clientY: number }, b: { clientX: number; clientY: number }, r: number) => Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY) < r;
  // In the feed the first tap opens the post in its own frame: it never waits to learn whether a second is coming. A
  // second tap at the same place within 300 ms says a heart was meant: the post, still on its way, goes home to its
  // row (Thread turns back mid-film) and the tap does nothing else. Only a finger's tap on the post's own ground
  // starts it (a link, a photo, a poll, a name, a button never reach here; a keyboard's or a screen reader's press
  // has no place: their heart is the reactions' button), and only a finger put down and lifted in place ends it: a
  // swipe (the photos' strip, the scroll) is cancelled by the browser or ends elsewhere.
  // A press anywhere else, the post gone, or its screen already closing or covered calls it off.
  let untap = () => {};
  $effect(() => () => untap());
  function tap(e: MouseEvent) {
    const id = onopen!(el, undefined, translation);
    if (!e.detail || id == null || !live) return;
    let down: PointerEvent | null = null;
    const top = () => [...overlays].reverse().find((o) => !o.closing)?.id === id;
    const ondown = (p: PointerEvent) => {
      if (p.button || !near(p, e, 28) || !top()) return off();
      down = p; p.preventDefault(); // no focus for what now lies under the finger
    };
    const onup = (p: PointerEvent) => {
      const from = down;
      if (p.pointerId !== from?.pointerId) return;
      off();
      if (p.type !== 'pointerup' || !near(p, from, 10) || !top()) return;
      setTimeout(eatClick(), 400); // the second tap's own click, on whatever the film brought there
      close(id, false);
      heart(p);
    };
    const off = () => { clearTimeout(over); removeEventListener('pointerdown', ondown, true); removeEventListener('pointerup', onup, true); removeEventListener('pointercancel', onup, true); };
    const over = setTimeout(off, 300);
    untap = off;
    addEventListener('pointerdown', ondown, true); addEventListener('pointerup', onup, true); addEventListener('pointercancel', onup, true);
  }
  // on the post's own screen nothing opens: two taps in place, off its buttons and links; a drag, a scroll or a press
  // on one of those between them starts the count again
  const doubleTap = (node: HTMLElement) => {
    let from: PointerEvent | null = null, last: PointerEvent | null = null;
    const down = (e: PointerEvent) => {
      from = !live || e.button || (e.target as Element).closest('button, a') ? null : e;
      if (!from) last = null;
    };
    const up = (e: PointerEvent) => {
      const tapped = e.type === 'pointerup' && from?.pointerId === e.pointerId && near(e, from, 10);
      from = null;
      if (tapped && last && e.timeStamp - last.timeStamp < 300 && near(e, last, 28)) { last = null; heart(e); }
      else last = tapped ? e : null;
    };
    node.addEventListener('pointerdown', down); node.addEventListener('pointerup', up); node.addEventListener('pointercancel', up);
    return () => { node.removeEventListener('pointerdown', down); node.removeEventListener('pointerup', up); node.removeEventListener('pointercancel', up); };
  };

  // ---- a poll: one final vote; the results once I voted and five did, or when it closes
  const poll = $derived(pendingVotes[post.id] ?? post.poll);
  const pollWaits = $derived(!live || poll?.closes == null);
  const pollClosed = $derived(!!poll && (poll.closed || (poll.closes != null && poll.closes <= clock)));
  const canVote = $derived(!!poll && !pollWaits && !pollClosed && !poll.voted);
  const most = $derived(Math.max(1, ...(poll?.counts ?? [])));
  function vote(i: number) { haptic.select(); gate(() => void votePoll(post, i).catch(fail)); }

  // ---- an ask for help: "I'm coming" (my name goes to its author alone), the time it has left
  const left = $derived.by(() => {
    if (!post.help) return '';
    const min = Math.max(1, Math.ceil((post.help.until - clock) / 60));
    return min < 60 ? t('fc.leftM', { n: min }) : t('fc.leftH', { n: Math.round(min / 60) });
  });
  function coming() { haptic.tap(); count('do.coming'); gate(() => void toggleComing(post).catch(fail)); }

  // ---- pass it on (the feed: behind the dots; its own screen: by the answers): our bot's card (its opening words, a button into it by id only: never whose)
  function share() {
    haptic.tap(); count('do.share');
    shareCard({ kind: 'fp', id: String(post.id) }).then((sent) => { if (sent) say(phrase('say.shared'), 'party_popper_3d'); }).catch(() => fail());
  }

  // ---- the menu behind the dots
  let kept = $state(false); // asked for here: the sheet offers it no more, whatever card it reads
  async function keep() {
    kept = true;
    try {
      const { until } = await api.keepChannelPost(post.id);
      touched(); haptic.ok();
      say(text('fc.keepUntil', { until: `${dayMonthShort(until)} ${time(until)}` }));
    } catch (e) { kept = false; fail(e); }
    void loadChannel();
  }
  async function remove() {
    let reason: ForumDrop | '' = '';
    if (!await sheets.ask({ title: post.mine ? text('fc.deleteWhy') : t('fc.deleteAsk'),
      text: post.mine ? text('fc.deleteWhyText') : t('fc.deleteText'),
      ok: t('fc.delete'), cancel: t('common.cancel'), danger: true,
      choices: post.mine ? { label: text('fc.deleteWhy'), items: (['unanswered', 'changed', 'recognised', 'other'] as const).map((value) =>
        ({ value, label: text(`fc.deleteReason.${value}`) })), done: (value) => { reason = value as ForumDrop | ''; } } : undefined,
      alternative: post.mine && live && post.canKeep && !kept ? { label: text('fc.keepDay'), run: () => void keep() } : undefined,
    })) return;
    const undo = removeChannelPost(post.id);
    haptic.ok(); ongone?.();
    try { await api.deleteChannelPost(post.id); touched(); if (reason) count(`forum.drop.${reason}`); } catch (e) { undo(); fail(e); }
  }
  // my live post's words (and photos) again, in the writing field: the same checks as a new post
  function edit() {
    haptic.tap();
    compose({ body: words, anon: post.anon, org: post.org, photos: post.photos.map((x): Pic => ({ ...x })),
      edit: { id: post.id, was: words, ids: post.photos.map((x) => x.id ?? 0), head: post.body.slice(0, post.body.length - words.length) } });
  }
  async function sensitive(value: boolean) {
    const set = (v: boolean) => { touched(); updateChannelPosts((posts) => posts.map((p) => (p.id === post.id ? { ...p, sensitive: v } : p))); };
    set(value); haptic.select();
    try { await api.setChannelSensitive(post.id, value); if (value) say(t('fplus.sensitiveHint')); } catch { set(!value); fail(); }
  }
  function more(e: MouseEvent) {
    const items: MenuItem[] = [{ label: t('tgc.copy'), icon: Copy, onselect: () => void copyText(post.body, t('tgc.copied')) }];
    if (live && !demo && !full) items.push({ label: t('event.share'), icon: Share, onselect: share });
    const wrote = post.by; // a club's post: who of the team wrote it (the server says so to that team alone)
    if (wrote) items.push({ label: t('forumb.by', { name: wrote.name }), icon: UserRound, onselect: () => sheets.person(wrote.id) });
    const rules = post.org ? !!post.ours : post.mine; // a club's words: whoever may write as it now, never a writer who lost that right
    if (post.mine) {
      if (live && post.anon && !demo) items.push({ label: t('fcr.entry'), icon: MessageCircleReply, onselect: () => sheets.channelReply({ id: post.id, body: post.body }) });
      if (letters?.n) items.push({ label: t('fplus.privateAll', { n: letters.n }), icon: Lock, onselect: letters.show });
      if (rules && live && !post.poll) items.push({ label: post.anon && post.edit ? `${t('fc.editPost')} · ${t(post.edit === 'held' ? 'fc.editHeld' : 'fc.editDeclined')}` : t('fc.editPost'), icon: Pencil, onselect: edit }); // votes keep their question and options
      if (rules && live && session.me?.forumPlus) items.push({ label: t('fplus.sensitive'), icon: HeartHandshake, checked: !!post.sensitive, onselect: () => void sensitive(!post.sensitive) });
    } else if (live && !rules) {
      items.push({ label: t('cm.report'), icon: Flag, destructive: true, onselect: () => sheets.report('fpost', post.id, post.body.slice(0, 120)) });
      const by = post.anon ? null : post.person;
      if (by && guestHere()) items.push({ label: t('person.block'), icon: Ban, destructive: true, onselect: () => void blockAuthor(by) });
    }
    if (rules) items.push({ label: t('fc.delete'), icon: Trash2, destructive: true, onselect: () => void remove() });
    menu(e.currentTarget as Element, items, 'end');
  }

  // ---- refused by the AI: its words again in the field with the reason and advice, or a human decides
  function rewrite() {
    haptic.tap();
    compose({ body: words, anon: post.anon, org: post.org, photos: post.photos, topic: rf?.topic, prefix: post.body.slice(0, post.body.length - words.length), spot: build?.spot, tip: rf?.ex ?? null, replaces: post.id });
  }
  // hidden by the AI and I disagree: a moderator decides (three a day)
  async function appealHidden() {
    const id = post.id, put = (review: ChannelFeedPost['review']) => updateChannelPosts((posts) => posts.map((p) => (p.id === id ? { ...p, review } : p)));
    const was = post.review;
    put({ kind: 'appeal', explain: null }); haptic.select();
    try { await api.appealChannelPost(id); touched(); haptic.ok(); say(t('fc.appealedSay'), 'thinking_face_3d'); }
    catch (e) { put(was); haptic.error(); say(t(e instanceof ApiErr && e.code === 'rate_limited' ? 'fc.appealsOut' : 'common.error'), 'pleading_face_3d'); }
  }
  async function appeal() {
    const r = rf, id = post.id;
    if (!r) return;
    const held = (human: boolean) => updateChannelPosts((posts) => posts.map((p) => (p.id === id ? { ...p, human, review: human ? { kind: 'appeal', explain: null } : undefined } : p)));
    delete refused[id]; held(true); haptic.select();
    try {
      const p = await api.appealChannelPost(r.post, post.body, post.photos.map((x) => x.id!)); // the refusal gave its photos back: named again
      land(post, p, true, { kind: 'appeal', explain: null }); haptic.ok(); say(t('fc.appealedSay'), 'thinking_face_3d');
    } catch (e) {
      const out = e instanceof ApiErr && e.code === 'rate_limited';
      held(false); haptic.error(); say(t(out ? 'fc.appealsOut' : 'common.error'), 'pleading_face_3d');
      refused[id] = { ...r, appeal: !out && !(e instanceof ApiErr && e.code === 'not_found') };
    }
  }
</script>

<article class="post" class:full class:off={post.status === 'hidden'} bind:this={el} {@attach full ? doubleTap : undefined}>
  {#if onopen && live}<button class="open" aria-label="{signOf(post)}: {post.body.slice(0, 80)}" onclick={tap}></button>{/if}
  <div class="face"><Who org={post.org} person={post.anon ? null : post.person} name={post.anon ? '' : post.sign} size={36} /></div>
  <div class="main">
    <header>
      {#if post.org}{@const o = post.org}<button class="name" tabindex="-1" onclick={() => { haptic.tap(); sheets.club(o.id); }}>{signOf(post)}</button>
      {:else if post.flame && !mark}<span class="name lit"><span class="sg">{signOf(post)}</span><DaysInRow n={post.flame} /></span>
      {:else}<span class="name">{signOf(post)}</span>{/if}
      <span class="when">{#if mark}<span class:loud={mark.loud}>{t(mark.key)}</span>{' · '}{/if}{ago(post.at)}{#if post.edited}{' · '}{t('fc.edited')}{/if}</span>
      {#if post.hot && live && !mark}<span class="hot" role="img" aria-label={t('fc.hot')}><Flame size={14} strokeWidth={2.2} /></span>{/if}
      {#if full && live && post.msg && !demo && CHANNEL}<button class="dots tg" aria-label={t('fct.tg')} onclick={() => { haptic.tap(); openLink(`${CHANNEL}/${post.msg}${post.thread ? `?comment=${post.thread}` : ''}`); }}><TelegramMark size={18} /></button>{/if}
      {#if post.id > 0}<button class="dots" aria-label={t('common.more')} aria-haspopup="menu" onclick={more}><Ellipsis size={18} /></button>{/if}
    </header>

    {#if post.help}<p class="tag"><LifeBuoy size={14} aria-hidden="true" />{t('fc.help')} · {left}</p>{/if}
    {#if sid}<button class="tag subj" onclick={() => { haptic.tap(); sheets.subject(sid); }}><BookOpen size={14} aria-hidden="true" /><span>{subject}</span></button>{/if}
    {#if build}
      <button class="tag spot" aria-label="{t('forumb.mc.copy')}: {spotText(build.spot)}" onclick={() => { haptic.tap(); void copyText(spotText(build.spot), t('forumb.mc.copied')); }}>
        <MapPin size={14} aria-hidden="true" /><span class="num">{spotText(build.spot)}</span>{#if build.spot.world !== 'overworld'}<span class="world">{t(`forumb.mc.${build.spot.world}`)}</span>{/if}<Copy size={13} aria-hidden="true" />
      </button>
    {/if}

    {#if veiled}
      <button class="veil" onclick={() => (shown = true)}>{t('forumb.show')}</button>
    {:else}
      {#if display}<div class="body" class:clamp={!full} class:translating>
        {#if translating}<span class="waiting" aria-hidden="true">{display}</span><span class="ellipsis" role="status">…</span>
        {:else if quote && !translatedPost}<Marked text={display} {quote} />{:else}<Linked text={display} />{/if}
      </div>{/if}
      {#if offerTranslation}
        <div class="translate"><Button kind="plain" disabled={translating} onclick={translate}>{text(showOriginal ? 'fch.trOrig' : 'fch.tr')}</Button></div>
        {#if trError}<p class="translate-error" role="status">{text(trError)}</p>{/if}
      {/if}
      {#if post.photos.length}
        <div class="shots" class:one={post.photos.length === 1}>
          {#each post.photos as m, i (m.url)}
            <button class="shot" style:--ar={Math.max(m.w / m.h || 1, post.photos.length === 1 ? 0.8 : 0.56)} style:background-color={m.color ?? null} aria-label="{t('fc.photo')} {i + 1}"
                    onclick={(e) => showPhotos(post.photos, i, e.currentTarget)}>
              <img src={post.photos.length === 1 ? m.url : m.thumb} alt="" loading="lazy" decoding="async" width={m.w} height={m.h} />
            </button>
          {/each}
        </div>
      {/if}
    {/if}

    {#if poll}
      <div class="poll" role="group" aria-label={t('fc.poll')}>
        {#each poll.options as o, i (i)}
          <button class="opt" disabled={!canVote} onclick={() => vote(i)}>
            {#if poll.counts}<span class="bar" class:top={poll.counts[i] === most} style:transform="scaleX({poll.total ? poll.counts[i] / poll.total : 0})"></span>{/if}
            <span class="o">{o}</span>
            {#if poll.counts}<span class="pc">{poll.counts[i]} · {poll.total ? Math.round(poll.counts[i] / poll.total * 100) : 0}%</span>{/if}
          </button>
        {/each}
        <div class="meta tally" role="status"><Vote size={14} aria-hidden="true" /><p>
          <span>{t('fc.pollTotal', { n: poll.total })}</span>
          <span>{t(pollWaits ? 'fc.pollWaiting' : pollClosed ? 'fc.pollClosed' : poll.voted ? 'fc.pollVoted' : 'fc.pollChoose')}</span>
          {#if !pollWaits && !pollClosed && poll.closes}<span>{t('fc.pollUntil', { when: `${dayMonthShort(poll.closes)}, ${time(poll.closes)}` })}</span>{/if}
        </p></div>
        {#if full && !pollWaits && !pollClosed}<p class="meta">{t(poll.voted ? 'fc.pollResultsNote' : 'fc.pollVoteNote')}</p>{/if}
      </div>
    {/if}

    <!-- my post that waits or was refused: why, in one quiet line (to me alone), the AI's tip under it -->
    {#if why}
      <div class="why">
        <p>{why.reason}</p>
        {#if rf && rf.ex === undefined}<p class="pulse">{t('fc.whyLoading')}</p>{/if}
        {#if why.fix}<p class="fix"><Lightbulb size={15} aria-hidden="true" /><span>{why.fix}</span></p>{/if}
      </div>
    {/if}
    {#if rf}
      <div class="again">
        <button class="on" onclick={rewrite}>{t('fc.edit')}</button>
        {#if rf.appeal}<button onclick={appeal}>{t('fc.appeal')}</button>{/if}
        <button onclick={() => unstand(post.id)}>{t('forumb.remove')}</button>
      </div>
    {:else if harm}
      <div class="again"><button class="on" onclick={appealHidden}>{t('fc.appeal')}</button></div>
    {:else if unsent[post.id]}
      <div class="again">
        <button class="on" onclick={() => { haptic.tap(); unsent[post.id]?.(); }}>{t('common.retry')}</button>
        <button onclick={() => discardUnsent(post.id)}>{t('forumb.remove')}</button>
      </div>
    {:else if busy}
      <div class="chk" role="progressbar" aria-label={t(post.id < 0 ? 'fc.checking' : 'fc.publishing')}><span></span></div>
    {/if}

    {#if post.help && live}
      {@const h = post.help}
      <div class="come">
        {#if post.mine}
          {#if h.who?.length}
            <span class="came">{#each h.who.slice(0, 4) as w (w.id)}<Avatar person={w} size={28} />{/each}</span>
            <span class="cn">{t('fc.comingWho', { who: h.who.map((w) => w.name).join(', ') })}</span>
          {:else}<span class="cn">{t('fc.comingNone')}</span>{/if}
        {:else}
          <button class="coming" class:on={h.me} aria-pressed={h.me} onclick={coming}>
            {#if h.me}<Check size={16} strokeWidth={2.6} />{:else}<Hand size={16} />{/if} {t(h.me ? 'fc.comingOn' : 'fc.coming')}
          </button>
          {#if h.coming}<span class="cn">{tn('fc.comingN', h.coming)}</span>{/if}
        {/if}
      </div>
      <!-- said before the tap: my name goes to the author (the count is all anyone else sees) -->
      {#if !post.mine && full}<p class="meta">{t('fc.comingNote')}</p>{/if}
    {/if}

    {#if live}
      <footer>
        <div class="rxw" bind:this={rxw}>
          <button class="act rx" class:has={rx.total > 0} class:on={!!rx.pick} aria-label="{t('fc.appHearts')}: {rx.total}" aria-pressed={!!rx.pick} aria-expanded={five}
                  onclick={() => { haptic.tap(); five = !five; }}>
            {#if rx.list.length}<span class="emo">{#each trio as r (r.emoji)}<span>{r.emoji}</span>{/each}</span>{:else}<SmilePlus size={19} />{/if}
            {#if rx.total}<span class="n">{rx.total}</span>{/if}
          </button>
          {#if five}
            <div class="five" role="group" aria-label={t('fc.reactChoose')} out:shut>
              {#each picks as f (f.key)}<button class:on={rx.pick === f.key} aria-pressed={rx.pick === f.key} onpointerdown={() => (was = rx.pick === f.key)} onclick={(e) => react(f, e.detail ? was : undefined)}>{f.emoji}</button>{/each}
            </div>
          {/if}
        </div>
        {#if asks}
          <button class="act say" class:blank={!post.comments} class:lit onclick={answer}>
            <span class="w">{t(post.comments ? 'forumb.reply' : 'forumb.first')}</span>
            <span class="go"><MessageCircle size={17} aria-hidden="true" /></span>
            {#if post.comments}<span class="n">{post.comments}</span>{/if}
          </button>
        {:else}
        {#if full && !demo}<button class="act sh" aria-label={t('event.share')} onclick={share}><Share size={19} /></button>{/if}
        <button class="act talk" aria-label="{t('fc.comments')}: {post.comments}" onclick={() => (onanswer ? onanswer() : onopen?.(el, undefined, translation))}>
          {#if post.faces.length}
            <span class="faces" aria-hidden={full || undefined}>{#each post.faces.slice(0, 3) as f, i (i)}<Who name={f.name} person={f.avatar ? { name: f.name, avatar: f.avatar } : null} size={20} tappable={false} />{/each}</span>
          {/if}
          <MessageCircle size={19} />
          {#if post.comments}<span class="n">{post.comments}</span>{/if}
        </button>
        {/if}
      </footer>
    {/if}
  </div>
</article>

<style>
  .post { position: relative; display: flex; gap: var(--s-3); padding: var(--s-4) var(--gutter) var(--s-3); }
  .post:not(.full) { border-bottom: 0.5px solid var(--separator); }
  /* the whole post is the tap (the feed): its words lie over the button and let the finger through; what has a tap of
     its own stays above it */
  .open { position: absolute; inset: 0; background: none; border: 0; padding: 0; border-radius: 0; }
  .open:active ~ .main, .open:active ~ .face { opacity: 0.6; }
  .face, .main { position: relative; pointer-events: none; transition: opacity var(--t-fast); }
  .face :global(button), .main :global(:is(button, a)) { pointer-events: auto; }
  .full .face, .full .main { pointer-events: auto; }
  .main { flex: 1; min-width: 0; }

  header { display: flex; align-items: baseline; gap: var(--s-2); min-height: 20px; }
  .name { flex: none; max-width: 55%; font: 600 var(--fs-body)/1.3 var(--font-text); color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  button.name { padding: 0; border: 0; border-radius: 0; background: none; text-align: left; }
  .lit { display: flex; align-items: baseline; gap: 5px; } /* the flame stands in the name's own share of the line: a long name ends sooner, the row never grows */
  .sg { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
  /* my post's state comes first: on a narrow phone the line gives up the time, never the name or the state */
  .when { min-width: 0; font: var(--type-sub); color: var(--text-3); font-variant-numeric: tabular-nums; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  header:has(.loud) { position: relative; flex-wrap: wrap; row-gap: 0; padding-right: 36px; } /* large text: my post's state goes under the name whole, never cut */
  header:has(.loud) .when { white-space: normal; }
  /* being talked about now: a small flame after the time, drawn in the icons' own line (never an emoji: the reactions have a fire of their own) */
  .hot { flex: none; align-self: center; display: grid; color: var(--danger); }
  .hot :global(svg) { fill: var(--danger-soft); }
  @keyframes hot { 50% { opacity: 0.35; } }
  .dots { position: relative; flex: none; align-self: center; margin-left: auto; width: 28px; height: 24px; display: grid; place-items: center;
    background: none; border: 0; padding: 0; color: var(--text-3); }
  .dots::after { content: ''; position: absolute; inset: -12px -8px; }
  .tg { margin-right: var(--s-2); } /* two fingers' width between their middles */
  .tg + .dots { margin-left: 0; }
  header:has(.tg) .name { max-width: 45%; } /* on a narrow phone the time keeps its place */
  header:has(.loud):has(.tg) { padding-right: 80px; }
  header:has(.loud) .dots { position: absolute; top: 0; right: 0; } /* the wrapped state never takes the dots down with it */
  header:has(.loud) .dots.tg { right: 44px; margin: 0; }

  .body { margin-top: 2px; font: 450 var(--fs-body)/1.42 var(--font-text); color: var(--text); white-space: pre-wrap; overflow-wrap: anywhere; }
  .translating { position: relative; }
  .waiting { visibility: hidden; }
  .ellipsis { position: absolute; inset: 0 auto auto 0; }
  .translate { --plain-ink: var(--text-3); }
  .translate :global(.btn.k-plain) { min-width: var(--ctl-m); padding: 0; font: var(--type-sub); justify-content: flex-start; }
  .translate-error { margin: 0 0 var(--s-2); color: var(--text-3); font: var(--type-sub); }
  .clamp { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 8; line-clamp: 8; overflow: hidden; }
  .veil { margin-top: var(--s-2); height: 36px; padding: 0 var(--s-4); border: 0; border-radius: var(--r-full); background: var(--fill); color: var(--text); font: var(--type-label); }

  /* one photo whole (as tall as 4:5 at most); several side by side, sliding out to the screen's edge */
  .shots { display: flex; gap: var(--s-2); margin: var(--s-3) calc(-1 * var(--gutter)) 0 0; padding-right: var(--gutter); overflow-x: auto; scrollbar-width: none;
    scroll-snap-type: x proximity; overscroll-behavior-x: contain; pointer-events: auto; } /* .main gives its touches to the post's button; an iPhone then never slides the strip */
  .shots::-webkit-scrollbar { display: none; }
  .shot { flex: none; height: 220px; aspect-ratio: var(--ar); max-width: 78%; padding: 0; border: 0; border-radius: var(--r-s); overflow: hidden; background: var(--fill);
    scroll-snap-align: start; box-shadow: inset 0 0 0 0.5px var(--separator); }
  .one { margin-right: 0; padding-right: 0; overflow: visible; }
  .one .shot { width: 100%; max-width: none; height: auto; aspect-ratio: var(--ar); }
  .shot img { display: block; width: 100%; height: 100%; object-fit: cover; }

  .poll { display: grid; gap: var(--s-2); margin-top: var(--s-3); }
  .opt { position: relative; display: flex; align-items: center; gap: var(--s-3); min-height: var(--tap); padding: var(--s-2) var(--s-4); border: 0; border-radius: var(--r-s);
    background: var(--fill); color: var(--text); font: var(--type-body); text-align: left; overflow: hidden; isolation: isolate; }
  .opt:disabled { opacity: 1; }
  .bar { position: absolute; inset: 0; z-index: -1; background: var(--fill); transform-origin: 0 50%; transition: transform var(--t-slow) var(--ease); }
  .bar.top { background: var(--fill-2); }
  .o { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .pc { flex: none; font: var(--type-label); color: var(--text-2); font-variant-numeric: tabular-nums; }
  .meta { margin: var(--s-1) 0 0; font: var(--type-sub); color: var(--text-3); font-variant-numeric: tabular-nums; }
  /* the poll's line: whole facts, each with its dot before it; the line starts a dot's width to the left and is cut there,
     so a dot shows only between two facts on one line */
  .tally { display: flex; gap: var(--s-1); }
  .tally :global(svg) { flex: none; height: 1lh; }
  .tally p { display: flex; flex-wrap: wrap; min-width: 0; margin: 0 0 0 -1em; clip-path: inset(0 0 0 1em); }
  .tally span::before { content: '\00B7'; display: inline-block; width: 1em; text-align: center; }

  .coming { position: relative; flex: none; display: inline-flex; align-items: center; gap: var(--s-2); height: 36px; padding: 0 var(--s-4); border: 0; border-radius: var(--r-full);
    background: var(--fill); color: var(--text); font: var(--type-label); font-variant-numeric: tabular-nums; }
  .coming.on { background: var(--text); color: var(--bg); }
  .coming::after { content: ''; position: absolute; inset: -4px 0; }

  /* a line over the words: an ask for help with the time it has left, a review's subject (a tap opens its card) */
  .tag { display: flex; align-items: center; gap: 5px; max-width: 100%; margin: 2px 0 0; padding: 0; border: 0; background: none; font: 600 var(--fs-cap)/1.3 var(--font-text); color: var(--text-2); text-align: left; }
  .tag :global(svg) { flex: none; }
  .subj { position: relative; }
  .subj span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-decoration: underline; text-underline-offset: 2px; }
  .subj::after { content: ''; position: absolute; inset: -12px 0; }
  /* a build's place: a quiet pill whose whole face copies it (the numbers as the game takes them) */
  .spot { position: relative; gap: 6px; width: fit-content; margin: 6px 0 4px; padding: 6px 10px; border-radius: var(--r-full); background: var(--fill); color: var(--text); pointer-events: auto; }
  .spot:active { background: var(--fill-2); }
  .spot::after { content: ''; position: absolute; inset: -8px 0; }
  .spot .num { font-variant-numeric: tabular-nums; letter-spacing: 0.01em; white-space: nowrap; }
  .spot .world { color: var(--text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .spot .world::before { content: '· '; }
  .spot :global(svg) { color: var(--text-2); }
  .loud { color: var(--text); font-weight: 600; }
  .post.off .body, .post.off .shots { opacity: 0.55; }

  /* why my post waits or was refused: a quiet line under the words, the tip beside a bulb */
  .why { display: grid; gap: var(--s-1); margin-top: var(--s-2); padding-left: var(--s-3); border-left: 2px solid var(--fill-2); font: var(--type-sub); color: var(--text-2); }
  .why p { margin: 0; }
  .why .fix { display: flex; gap: 6px; color: var(--text); }
  .why .fix :global(svg) { flex: none; margin-top: 1px; }
  .pulse { color: var(--text-3); animation: hot 1.4s ease-in-out infinite; }
  .again { display: flex; flex-wrap: wrap; gap: var(--s-2); margin-top: var(--s-3); }
  .again button { position: relative; height: 34px; padding: 0 var(--s-4); border: 0; border-radius: var(--r-full); background: var(--fill); color: var(--text); font: var(--type-label); }
  .again button::after { content: ''; position: absolute; inset: -5px 0; }
  .again button.on { background: var(--text); color: var(--bg); }
  /* on its way: a thin line running under the words, not just a word */
  .chk { position: relative; height: 2px; margin-top: var(--s-3); border-radius: var(--r-full); background: var(--fill); overflow: hidden; }
  .chk span { position: absolute; inset: 0 auto 0 0; width: 40%; border-radius: inherit; background: var(--text); animation: chk 1.1s ease-in-out infinite; }
  @keyframes chk { from { transform: translateX(-100%); } to { transform: translateX(250%); } }

  .come { display: flex; align-items: center; gap: var(--s-3); margin-top: var(--s-3); }
  .came { flex: none; display: flex; }
  .came > :global(* + *) { margin-left: -8px; }
  .cn { min-width: 0; font: var(--type-sub); color: var(--text-2); }

  /* one row, two ends: what people felt at the left, what they said at the right (the counter's glyph and number end
     where the words do) */
  footer { display: flex; align-items: center; justify-content: space-between; margin: var(--s-2) -8px 0 0; min-height: 36px; }
  .rxw { position: relative; }
  .act { position: relative; display: inline-flex; align-items: center; gap: 6px; height: 36px; padding: 0 8px; border: 0; border-radius: var(--r-full); background: none;
    color: var(--text-2); font: var(--type-sub); font-variant-numeric: tabular-nums; -webkit-touch-callout: none; user-select: none; }
  .act::after { content: ''; position: absolute; inset: -4px 0; }
  .act:active { background: var(--fill); }
  .sh { margin-left: auto; } /* by the answers at the row's right end, never in the middle */
  .sh::after { inset: -4px -5px; } /* 45 x 44: the glyph's chip is narrower than a finger */
  /* the reactions: a bare glyph while there are none (it stands where the words begin), a quiet chip once there are;
     with mine among them the chip wears a grey outline */
  .rx:not(.has) { margin-left: -8px; }
  .rx.has { height: 30px; padding: 0 10px 0 8px; background: var(--fill); color: var(--text); }
  .rx.has::after { inset: -7px 0; }
  .rx.has:active { background: var(--fill-2); }
  .rx.on { box-shadow: inset 0 0 0 1.5px var(--text-3); }
  .emo { display: inline-flex; font-size: var(--fs-row); line-height: 1; }
  .emo span + span { margin-left: -3px; }
  .faces { display: inline-flex; margin-right: 2px; }
  .faces :global(*) { pointer-events: none; }
  /* each cut out of the one before it by a ring of the ground; a mask's fill is see-through, so it brings the ground along */
  .faces > :global(*) { box-shadow: 0 0 0 1.5px var(--bg); }
  .faces > :global(* + *) { margin-left: -3px; }
  .faces > :global(.mask) { background: linear-gradient(var(--fill), var(--fill)), var(--bg); }
  /* on the post's own screen they are not shown (the answerers stand right under it), but they are there, out of the
     flow at the very place they have in the row: the film (Thread) thins them out and brings them back, so nothing
     appears or goes in one frame as the row becomes the screen */
  .full .faces { position: absolute; right: calc(100% - 2px); top: 50%; margin: -10px 0 0; opacity: 0; pointer-events: none; }

  /* the answer button in words, in the row's own line (no row grows by it): ink after my reaction, the next thing to do */
  .say { flex: 0 1 auto; min-width: 0; height: 32px; margin-right: 8px; padding: 0 var(--s-3); background: var(--text); color: var(--bg); font: var(--type-label);
    transform-origin: 100% 50%; animation: say var(--t-spring) var(--ease-bounce) backwards; }
  .say::after { inset: -6px 0; }
  .say:active { background: var(--text); opacity: 0.7; }
  .w { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .go { flex: none; display: grid; place-items: center; }
  .say:not(.blank) .go { order: -1; }
  /* nobody answered: the answer field itself, empty, from the reactions to the words' end. My reaction lights it where
     it stands: the words darken, the round at its end turns to ink, as Send does once there is something to send */
  .say.blank { flex: 1; justify-content: space-between; margin-left: var(--s-3); padding: 0 3px 0 var(--s-4); background: var(--fill); color: var(--text-3); font: var(--type-body); animation: none; transition: color var(--t-fast); }
  .say.blank:active { background: var(--fill-2); opacity: 1; }
  .blank .go { width: 26px; height: 26px; border-radius: var(--r-full); transition: background-color var(--t-fast), color var(--t-fast); }
  .blank.lit { color: var(--text); }
  .blank.lit .go { background: var(--text); color: var(--bg); }
  @keyframes say { from { transform: scale(0.6); opacity: 0; } }

  /* the five, over the counter the finger is on: a solid pill (no blur over the list), growing from that corner */
  .five { position: absolute; left: 0; bottom: calc(100% + 6px); z-index: var(--z-sticky); display: flex; gap: 2px; padding: 4px; border-radius: var(--r-full);
    background: var(--glass-solid); box-shadow: var(--elev-3), inset 0 0 0 0.5px var(--separator); transform-origin: 18px 100%;
    animation: five var(--t-base) var(--ease-bounce) backwards; }
  .five button { display: grid; place-items: center; width: 44px; height: 44px; border: 0; border-radius: var(--r-full); background: none; font-size: var(--fs-sec); line-height: 1; padding: 0; }
  .five button.on { background: var(--fill-2); }
  @keyframes five { from { transform: scale(0.4); opacity: 0; } }

  @media (prefers-reduced-motion: reduce) { .five, .say { animation-duration: 1ms; } .pulse { animation: none; } .chk span { animation: none; width: 100%; opacity: 0.4; } }
</style>
