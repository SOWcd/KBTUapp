<script lang="ts">
  // The Forum tab: the public channel's posts, the newest first, one list. On top one solid card, the
  // desk: the way to write (my face, a quiet prompt) with the tab's other places behind its ⋯, the subjects' and
  // teachers' reviews first. Under it, only with FORUM_TAGS=1, a row of topic chips (named by the AI's look at each post): one
  // picked shows that topic's posts at once (those already here), its own pages filling in under them. A review in the feed wears its subject as a chip that opens the subject's card.
  // Under it each post is a card: the face (an accent dot on it: new since my last visit), the name over the time, the
  // words, a poll if there is one, then one row: the app's emoji reactions, Telegram's reactions as bare counts (read-only: they are Telegram's), who
  // replied, Share, and the comments (a grey button with the count): they open in the app (ChannelThread: the app's and
  // the Telegram group's, written here and posted there by the bot); the words stay selectable and open nothing. Telegram
  // only from the thread's own quiet "Open in Telegram". My own posts are marked (on their way, under review, removed).
  // Live (lib/state/wire.ts), and nothing jumps: new posts never come above the one I'm reading, they wait behind an "N new" pill.
  // Under the 50th, "Show earlier" brings the next 50. A signed post shows its author as the app does (his profile on
  // a tap); an anonymous one a mask, nobody behind it (the API sends no one). Every tap answers at once (a new post
  // stands at the top "checking"; a delete leaves the list before the server says so). It looks the same for every
  // viewer, staff too: the channel's moderation lives in Admin alone.
  import { tick, untrack } from 'svelte';
  import { flip } from 'svelte/animate';
  import { cubicOut } from 'svelte/easing';
  import type { TransitionConfig } from 'svelte/transition';
  import { calm } from '../../ui/fold';
  import ArrowUp from '@lucide/svelte/icons/arrow-up';
  import Lightbulb from '@lucide/svelte/icons/lightbulb';
  import Trash2 from '@lucide/svelte/icons/trash-2';
  import Pencil from '@lucide/svelte/icons/pencil';
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import Flag from '@lucide/svelte/icons/flag';
  import MessageCircleReply from '@lucide/svelte/icons/message-circle-reply';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import Share from '@lucide/svelte/icons/share';
  import Copy from '@lucide/svelte/icons/copy';
  import { copyText } from '../../ui/copy';
  import type { MenuItem } from '../../ui/menu';
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import ChartNoAxesColumn from '@lucide/svelte/icons/chart-no-axes-column';
  import BookOpen from '@lucide/svelte/icons/book-open';
  import LifeBuoy from '@lucide/svelte/icons/life-buoy';
  import Check from '@lucide/svelte/icons/check';
  import Footprints from '@lucide/svelte/icons/footprints';
  import Avatar from '../../ui/Avatar.svelte';
  import { initials } from '../../ui/OrgLogo.svelte';
  import { api, ApiErr, FORUM_TAGS, type ChannelFeedPost, type ForumTag } from '../../lib/api';
  import { session, asStudent } from '../../lib/state/session.svelte';
  import { channel, pages, markChannelSeen, refreshChannel, touched, stamp } from '../../lib/state/channel.svelte';
  import { discardUnsent, loadOlder, pendingReactions, pendingVotes, removeChannelPost, toggleComing, unsent } from '../../lib/state/channelActions.svelte';
  import { hear } from '../../lib/state/wire';
  import { steady } from '../../lib/steady';
  import { ui, say, overlays } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { i18n, t, tn, type Key } from '../../lib/i18n/index.svelte';
  import { nickName } from '../../lib/i18n/nicks';
  import { haptic, shareCard } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { phrase, loadResearch } from '../../lib/state/data.svelte';
  import { subj } from '../../lib/state/subjects.svelte';
  import { ago, nowTs } from '../../lib/time';
  import { compact } from '../../lib/chats';
  import { TAB_ICON } from '../../ui/icons';
  import EmptyState from '../../ui/EmptyState.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Button from '../../ui/Button.svelte';
  import Chip from '../../ui/Chip.svelte';
  import Marked from './Marked.svelte';
  import ChannelReactions from './ChannelReactions.svelte';
  import ChannelPoll from './ChannelPoll.svelte';
  import PullSearch, { PULL } from '../../ui/PullSearch.svelte';
  const TOP = $derived(ui.pills ? 0 : PULL); // the pull-down search field above the feed: not where the bar has the search (PullSearch)
  import { hit } from '../../lib/search';
  import { nameOf, reviewText } from '../../lib/subjects';
  import { compose, kept, keyOf, type Pic } from './ChannelCompose.svelte';

  // A card (or the "N new" line, the pill) comes and goes in place by opacity and a touch of scale, the compositor's
  // work; the others glide to their new places (flip). A height slide relaid the whole feed every frame and, with
  // flip on the same rows, moved them twice. scale, not transform: flip's translate and the leaving card's own
  // (Svelte pins it where it was) stay untouched.
  function card(_: Element, _p?: unknown, o?: { direction?: 'in' | 'out' | 'both' }): TransitionConfig {
    if (calm()) return { duration: 0 };
    const away = o?.direction === 'out';
    return { duration: away ? 200 : 280, delay: away ? 0 : 60, easing: cubicOut, css: (t) => `opacity: ${t}; scale: ${0.96 + 0.04 * t}` };
  }

  const CHANNEL = 'https://t.me/KBTUappForum';
  const me = $derived(session.me);
  const here = $derived(ui.tab === 'forum');
  let visibility = $state<DocumentVisibilityState>();
  const visible = $derived(here && visibility === 'visible' && !overlays.length && !ui.gate && !session.banned);
  let since = $state<number | null>(null);
  const fresh = (p: ChannelFeedPost) => !!since && p.status === 'live' && (p.msg ?? 0) > since && (!p.mine || p.anon);

  // A held post may be published much later. Admit new public messages in channel order, whoever wrote them.
  let through = $state(0), atTop = $state(true), scroller = $state<HTMLElement>();
  let focusedPost = $state<ChannelFeedPost | null>(null);
  let focusRequest = 0;
  const feed = $derived(focusedPost && !channel.feed?.some((p) => p.id === focusedPost?.id)
    ? [focusedPost, ...(channel.feed ?? [])] : (channel.feed ?? []));
  const latestMsg = (posts: ChannelFeedPost[]) => posts.reduce((max, p) => p.status === 'live' ? Math.max(max, p.msg ?? 0) : max, 0);
  const latest = $derived(latestMsg(feed));
  // an ask for help leaves on its minute, before the next refresh says so (clock: a tick a minute while here)
  let clock = $state(nowTs());
  $effect(() => { if (!here) return; clock = nowTs(); const every = setInterval(() => { clock = nowTs(); }, 60_000); return () => clearInterval(every); });
  const up = (p: ChannelFeedPost) => !p.help || p.help.until > clock;
  const shown = (p: ChannelFeedPost) => up(p) && (p.status !== 'live' || (p.msg ?? 0) <= through);
  const list = $derived(feed.filter(shown));
  const waiting = $derived(feed.filter((p) => up(p) && !shown(p)).length);
  let going = false; // a tap is taking me to a post: the scroll is its, not steady()'s
  const showAll = () => { going = true; through = latest; void tick().then(() => { going = false; }); };
  $effect(() => { if ((atTop || !through) && latest > through) through = latest; });
  function seeNew() { haptic.tap(); showAll(); scroller?.scrollTo({ top: TOP, behavior: 'smooth' }); }
  // the pull-down search, over the posts held, by their words only (never a signature: an anonymous post has none to match)
  // ponytail: the loaded pages only; a server search when the channel outgrows them
  let q = $state('');
  const searching = $derived(!!q.trim());
  const matched = $derived(searching ? list.filter((p) => hit(q, [p.body])) : list);

  // the line stands above the first post seen before, when some new one is above it: "N new", how many
  const cut = $derived.by(() => {
    if (focusedPost) return null;
    const i = list.findIndex((p) => p.status === 'live' && !!p.msg && p.msg <= (since ?? 0)), n = i > 0 ? list.slice(0, i).filter(fresh).length : 0;
    return n ? { id: list[i].id, n } : null;
  });
  // the rows: the posts, and the line a row of its own above its post (inside the post's row it pushed that card down
  // in one step as it came)
  const rows = $derived(matched.flatMap((p): (ChannelFeedPost | 'nw')[] => (!searching && cut?.id === p.id ? ['nw', p] : [p])));
  // a change above what I'm reading (a post edited, deleted, grown by a row) leaves the text where it is
  $effect.pre(() => {
    const stays = new Set(matched.map((p) => String(p.id)));
    untrack(() => { if (scroller && !atTop && !going) void tick().then(steady(scroller, 'data-post', stays)); });
  });
  // the first screen settles top down (rise); later cards come by their own transition only
  let settled = $state(false);
  $effect(() => { if (channel.feed?.length && !settled) { const t = setTimeout(() => (settled = true), 900); return () => clearTimeout(t); } });

  // older posts: the next page under the last one (they come in under it, nothing above moves)
  let older = $state(false);
  async function earlier() {
    haptic.tap(); older = true;
    try { await loadOlder(); } catch (e) { fail(e); } finally { older = false; }
  }

  $effect(() => { if (here) untrack(() => { void refreshChannel(); void loadResearch(); }); });
  $effect(() => { if (here && channel.focus != null) untrack(() => { void seek(); }); });
  // Keep the divider at this visit's starting point. Prefetches, covered tabs and posts behind
  // the "N new" pill do not advance the server cursor.
  const top = $derived(latestMsg(matched));
  $effect(() => {
    const visit = channel.visit;
    if (!here) { since = null; return; }
    if (!visible || !visit) return;
    since ??= visit.seen;
    if (top > visit.seen) untrack(() => { void markChannelSeen(top); });
  });

  // the feed itself is kept live by wire.ts (a new post fades in at the top, the rest glide down: flip); a post shown
  // from outside the loaded pages is this screen's own, so it is asked again when it changes
  $effect(() => {
    if (!here) return;
    return hear((news) => {
      const id = focusedPost?.id;
      if (id == null || !(news.reset || news.gone?.includes(id) || news.posts?.some((p) => p.id === id))) return;
      const request = ++focusRequest, at = stamp();
      void api.channelPost(id).then((post) => {
        if (request === focusRequest && at === stamp() && !pendingReactions[id] && !pendingVotes[id] && focusedPost?.id === id) focusedPost = post;
      }).catch((e) => {
        if (request === focusRequest && focusedPost?.id === id && e instanceof ApiErr && e.code === 'not_found') focusedPost = null;
      });
    });
  });

  // A shared post can sit anywhere in the ranked feed. Open it directly if its page isn't loaded.
  let lit = $state<number | null>(null);
  async function seek() {
    const id = channel.focus;
    if (id == null) return;
    channel.focus = null;
    const request = ++focusRequest;
    focusedPost = null;
    if (!channel.feed?.some((p) => p.id === id)) {
      try {
        const post = await api.channelPost(id);
        if (request !== focusRequest || !here) return;
        focusedPost = post;
      } catch (e) {
        if (request === focusRequest && here) {
          if (e instanceof ApiErr && e.code === 'not_found') say(t('fc.gone'), 'thinking_face_3d');
          else fail(e);
        }
        return;
      }
    }
    showAll(); open[id] = true;
    await tick();
    document.querySelector(`[data-post="${id}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' });
    lit = id;
    setTimeout(() => { if (lit === id) lit = null; }, 1800);
  }

  // the comments in Telegram: opened at the newest comment, the bot's first with none yet (?comment=, Telegram's link into a post's comments);
  // an older post without one: the post itself, its Comments bar under it
  const comments = (p: ChannelFeedPost) => `${CHANNEL}/${p.msg}${p.thread ? `?comment=${p.thread}` : ''}`;
  // a reaction as plain text (the heart's label): a custom emoji (only its id comes) and a paid star as their nearest
  const glyph = (e: string) => e.startsWith('custom:') ? '✨' : e === 'paid' ? '⭐' : e;

  // my own post's mark beside the time while only I see it: on its way (the AI looking), under review, removed, being
  // published (out, the channel's message not back yet). Once in the channel: none, a card like anyone's
  // ("Mine" by a mask outs its author to whoever looks at the screen)
  const mark = (p: ChannelFeedPost) => unsent[p.id] ? { tone: 'warning', key: 'fc.unsent' } as const
    : p.id < 0 ? { tone: 'quiet', key: 'fc.checking' } as const
    : p.status === 'held' ? (p.human ? { tone: 'warning', key: 'fc.human' } as const : { tone: 'quiet', key: 'fc.checking' } as const)
    : p.status === 'hidden' ? { tone: 'quiet', key: 'fc.hidden' } as const : !p.msg && !session.me?.demo ? { tone: 'quiet', key: 'fc.publishing' } as const
    : p.edit === 'held' ? { tone: 'warning', key: 'fc.editHeld' } as const : p.edit === 'declined' ? { tone: 'quiet', key: 'fc.editDeclined' } as const : null;
  // my held post's why, to me alone: I sent it to a moderator, it has photos and a mask, or the AI's words (kept by the
  // server: a reload keeps them; channel.why: this session's, as soon as they come)
  const heldWhy = (p: ChannelFeedPost) => p.review?.kind === 'appeal' ? { reason: t('fc.appealedWhy'), fix: null }
    : p.review?.kind === 'photo' ? { reason: t('fc.photoWhy'), fix: null }
    : p.review?.kind === 'tg' ? { reason: t('fc.tgWhy'), fix: null }
    : { reason: (channel.why[p.id] ?? p.review?.explain)?.reason ?? t('fc.humanWhy'), fix: (channel.why[p.id] ?? p.review?.explain)?.fix ?? null };

  // a long post starts at four lines and a quiet "More" right under them that opens it in place (its height glides to the
  // full one); a short one shows whole. long/full: measured while clamped, per post
  const long = $state<Record<number, boolean>>({}), open = $state<Record<number, boolean>>({}), full = $state<Record<number, number>>({});
  function measure(el: HTMLElement, id: number) {
    const check = () => { full[id] = el.scrollHeight; if (!open[id]) long[id] = el.scrollHeight > el.clientHeight + 2; };
    // no check() here: the observer's first call comes before the first paint, for all posts in one batch. A read at
    // mount forced a layout per post (each post's write dirtied it for the next): 50 layouts building the tab
    const ro = new ResizeObserver(check);
    ro.observe(el);
    return { destroy: () => ro.disconnect() };
  }

  // the channel takes posts from KBTU-confirmed students only (a typed-in ID could be anyone's): the rest sign in first
  function write() {
    haptic.tap();
    if (!me?.student) asStudent(() => compose());
    else if (me.student.manual) sheets.login();
    else compose();
  }

  // the tab's other places, behind the desk's ⋯: the reviews, the subjects' cards (study partners), research (the students' voice)
  // and the other way to speak up (to the SG alone)
  const places = $derived([
    ...(me?.subjects ? [{ label: t('rv.title'), icon: BookOpen, onselect: () => sheets.subjects(true) },
      { label: t('sj.partners'), icon: UsersRound, onselect: () => sheets.subjects() }] : []),
    { label: t('research.title'), icon: ChartNoAxesColumn, onselect: () => sheets.research() },
    ...(me?.appeals ? [{ label: t('apl.chip'), icon: Megaphone, onselect: () => sheets.appeals() }] : []),
  ]);
  // a review's subject in my language (the list came with the app); before it comes, the line the server put over the words
  const subjectName = (id: string, body: string) => {
    const s = subj.all?.subjects.find((x) => x.id === id);
    return s ? nameOf(s, i18n.lang) : /^\u{1F4DA}\s*([^\n]*)/u.exec(body)?.[1] ?? '';
  };

  // an ask for help: "I'm coming" (a confirmed student, as for writing), on at once; time left in the head
  function coming(p: ChannelFeedPost) {
    haptic.tap(); count('do.coming');
    const go = () => { void toggleComing(p).catch(fail); };
    if (!me?.student) asStudent(go);
    else if (me.student.manual) sheets.login();
    else go();
  }
  function left(until: number): string {
    const min = Math.max(1, Math.ceil((until - clock) / 60));
    return min < 60 ? t('fc.leftM', { n: min }) : t('fc.leftH', { n: Math.round(min / 60) });
  }

  // a topic, or all of them again: the loaded posts of it at once, then its own pages (refreshChannel)
  function pickTag(tag: ForumTag | null) {
    if (channel.tag === tag) return;
    haptic.select();
    channel.tag = tag;
    void refreshChannel();
  }

  function fail(e: unknown) {
    haptic.error();
    say(t(e instanceof ApiErr && e.code === 'rate_limited' ? 'fc.slow' : 'common.error'), 'pleading_face_3d');
  }

  async function drop(p: ChannelFeedPost) {
    if (!(await sheets.ask({ title: t('fc.deleteAsk'), text: t('fc.deleteText'), ok: t('fc.delete'), cancel: t('common.cancel'), danger: true }))) return;
    const undo = removeChannelPost(p.id), focused = focusedPost;
    if (focusedPost?.id === p.id) focusedPost = null;
    haptic.ok();
    try { await api.deleteChannelPost(p.id); touched(); }
    catch (e) { undo(); if (focused?.id === p.id && !focusedPost) focusedPost = focused; fail(e); }
  }

  // my live post's words (and photos) again, in the writing window: the same checks as a new post
  function edit(p: ChannelFeedPost) {
    if (p.poll) return; // votes must keep their original question and options
    haptic.tap();
    const words = p.topic?.startsWith('sj:') ? reviewText(p.body) : p.body;  // a review: its words, never the subject line
    compose({ body: words, anon: p.anon, photos: p.photos.map((x): Pic => ({ ...x })),
      edit: { id: p.id, sign: p.anon ? nickName(p.nick) ?? p.sign : p.sign, was: words, ids: p.photos.map((x) => x.id ?? 0), head: p.body.slice(0, p.body.length - words.length) } });
  }

  // Reports go to the admin queue. Authors can edit, delete and answer anonymous posts under their mask.
  const more = (p: ChannelFeedPost): MenuItem[] => [
    // All anonymous posts have the same trigger so the icon cannot reveal which were mine.
    ...(p.anon ? [{ label: t('tgc.copy'), icon: Copy, onselect: () => void copyText(p.body, t('tgc.copied')) }] : []),
    ...(p.mine ? [
      ...(p.anon ? [{ label: t('fcr.entry'), icon: MessageCircleReply, onselect: () => sheets.channelReply({ id: p.id, body: p.body }) }] : []),
      ...(!p.poll ? [{ label: t('fc.editPost'), icon: Pencil, onselect: () => edit(p) }] : []),
      { label: t('fc.delete'), icon: Trash2, destructive: true, onselect: () => drop(p) },
    ] : [{ label: t('cm.report'), icon: Flag, destructive: true, onselect: () => sheets.report('fpost', p.id, p.body.slice(0, 120)) }]),
  ];

  // pass a post on: our bot's card (its opening words, a button into it by id only: never whose), as an event's
  const share = (p: ChannelFeedPost) => {
    haptic.tap(); count('do.share');
    shareCard({ kind: 'fp', id: String(p.id) })
      .then((sent) => { if (sent) say(phrase('say.shared'), 'party_popper_3d'); })
      .catch(() => { haptic.error(); say(t('common.error'), 'warning_3d'); });
  };

  // the comments, in the app (its button or a tap on the words); Telegram's own thread a tap further, inside
  const talk = (p: ChannelFeedPost) => {
    haptic.tap();
    sheets.channelThread({ id: p.id, body: p.body, mine: p.mine, anon: p.anon, sensitive: p.sensitive, link: session.me?.demo ? '' : comments(p) });
  };
</script>

<svelte:document bind:visibilityState={visibility} />

<div class="page scroll" bind:this={scroller} onscroll={(e) => { atTop = e.currentTarget.scrollTop < TOP + 40; }}>
  <PullSearch bind:value={q} placeholder={t('fc.search')} />
  <!-- new posts from the refresh while I read further down: a floating pill, never a jump -->
  <div class="pill">{#if waiting && !atTop}<span class="pin" transition:card>
    <Button kind="glass" size="s" onclick={seeNew}>{#snippet icon()}<ArrowUp size={16} strokeWidth={2.4} />{/snippet}{tn('fc.newSince', waiting)}</Button>
  </span>{/if}</div>
  <!-- the way to write: the whole row is the tap (the prompt's button reaches over it); the ⋯ at its end, a button of
       its own above that reach, holds the tab's other places -->
  <div class="compose" data-compose>
    <button class="open" onclick={write}>
      {#if me}<Avatar person={me} size={36} tappable={false} />{:else}<span class="av anon" aria-hidden="true"><VenetianMask size={18} strokeWidth={2} /></span>{/if}
      <span class="prompt ellipsis">{t('fc.share')}</span>
    </button>
    <span class="places"><IconButton kind="plain" size="s" icon={Ellipsis} label={t('fc.places')} menu={places} /></span>
  </div>
  {#if me?.forumTags}
    <div class="tags" role="group" aria-label={t('fc.tags')}>
      <Chip selected={!channel.tag} onclick={() => pickTag(null)}>{t('fc.tag.all')}</Chip>
      {#each FORUM_TAGS as k (k)}<Chip selected={channel.tag === k} onclick={() => pickTag(k)}>{t(`fc.tag.${k}` as Key)}</Chip>{/each}
    </div>
  {/if}

  {#if feed.length}
    <div class="feed" class:settled>
      {#each rows as r, i (r === 'nw' ? r : keyOf(r))}
        <!-- one element per row (flip needs it) -->
        <div class="item" animate:flip={{ duration: calm() || !atTop ? 0 : 320, easing: cubicOut }} transition:card>
        {#if r === 'nw'}<div class="nw" role="separator"><ArrowUp size={12} strokeWidth={2.5} />{tn('fc.newSince', cut?.n ?? 0)}</div>
        {:else}
        {@const p = r}
        {@const m = p.mine ? mark(p) : null}
        {@const live = ((p.msg ?? 0) > 0 || session.me?.demo) && p.status === 'live'}
        {@const why = p.mine && p.human ? heldWhy(p) : undefined}
        {@const quote = p.mine && p.human ? (channel.why[p.id] ?? p.review?.explain)?.quote : undefined}
        {@const sid = me?.subjects && p.topic?.startsWith('sj:') ? p.topic.slice(3) : null}
        <article class="post" style:--i={Math.min(i, 8)} class:off={p.status === 'hidden'} class:lit={lit === p.id} data-post={p.id}>
          <!-- the face, the name and when, my mark; the post's one menu at the end -->
          <div class="head">
            <span class="rail">
              {#if p.person}<Avatar person={p.person} size={36} />
              {:else}
                <!-- anonymous: the mask; an author no longer here (a deleted account): the signature's initials -->
                <span class="av" class:anon={p.anon} aria-hidden="true">{#if p.anon}<VenetianMask size={18} strokeWidth={2} />{:else}{initials(p.sign)}{/if}</span>
              {/if}
              {#if fresh(p)}<span class="dot" aria-hidden="true"></span>{/if}
            </span>
            <span class="who">
              {#if p.person}<button class="name" onclick={() => { haptic.tap(); sheets.person(p.person!.id); }}><b class="ellipsis">{p.person.name}</b></button>
              {:else}<b class="ellipsis">{nickName(p.nick) ?? p.sign}</b>{/if}
              <span class="meta"><span>{ago(p.at)}{#if p.edited} · {t('fc.edited')}{/if}</span>
                {#if m}<span class="mk {m.tone}">{t(m.key)}</span>
                {:else if p.hot && live}<span class="mk hot">{t('fc.hot')}</span>{/if}</span>
            </span>
            {#if live}<span class="end"><IconButton kind="plain" size="s" icon={Ellipsis} label={t('common.more')} menu={more(p)} /></span>
            {:else if p.mine && p.id > 0}<span class="end"><IconButton kind="plain" size="s" icon={Trash2} label={t('fc.delete')} onclick={() => drop(p)} /></span>
            {:else if unsent[p.id]}<span class="end"><IconButton kind="plain" size="s" icon={Trash2} label={t('fc.delete')} onclick={() => { haptic.tap(); discardUnsent(p.id); }} /></span>{/if}
          </div>
          <!-- an ask for help: a tinted line over the words (what it is, how long it stays); the one primary "I'm coming" under them -->
          {#if p.help}<p class="flag"><LifeBuoy size={14} strokeWidth={2.4} aria-hidden="true" />{t('fc.help')} · {left(p.help.until)}</p>{/if}
          <!-- a review: its subject over the words, the way to that subject's card and its other reviews -->
          {#if sid}<button class="subj" onclick={() => { haptic.tap(); sheets.subject(sid); }}><BookOpen size={14} strokeWidth={2.2} aria-hidden="true" /><span class="ellipsis">{subjectName(sid, p.body)}</span></button>{/if}
          <!-- Threads-style: a tap on the words opens the comments; a link, a selection (long press) or a closed post stays put; the button is the keyboard way -->
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
          <p class="tx" class:open={open[p.id]} onclick={(e) => { if (live && !(e.target as Element).closest('a, button') && !getSelection()?.toString()) talk(p); }} style:--h="{full[p.id] ?? 0}px" use:measure={p.id}><Marked text={sid ? reviewText(p.body) : p.body} {quote} /></p>
          <!-- right under the words it opens, above the photos -->
          {#if long[p.id] && !open[p.id]}<span class="more"><Button kind="plain" size="s" onclick={() => { open[p.id] = true; }}>{t('common.more')}</Button></span>{/if}
          {#if p.poll}<div><ChannelPoll post={p} {clock} {fail} /></div>{/if}
          <!-- the photos (up to 4, the channel's album): a tap shows them whole -->
          {#if p.photos?.length}<div class="pics n{p.photos.length}" style:--ar={p.photos.length === 1 ? Math.min(2, Math.max(0.75, p.photos[0].w / p.photos[0].h)) : null}>{#each p.photos as ph, i (i)}<button class="ph" aria-label={t('fc.photo')}
            onclick={() => sheets.photos(p.photos.map((x, j) => ({ ...x, id: j + 1, by: null, mine: p.mine, canDelete: false })), i)}><img draggable="false" src={ph.thumb} alt="" loading="lazy" decoding="async" /></button>{/each}</div>{/if}
          <!-- my post waiting for a moderator: why, one quiet line (to me alone), the AI's tip under it -->
          {#if why}
            <div class="held">
              <p>{why.reason}</p>
              {#if why.fix}<p class="fix"><Lightbulb size={15} strokeWidth={2} aria-hidden="true" /><span>{why.fix}</span></p>{/if}
            </div>
          {/if}
          <!-- the AI looking: a running bar under the words, not just a word -->
          {#if unsent[p.id]}<span class="more"><Button kind="plain" size="s" onclick={() => { haptic.tap(); unsent[p.id]?.(); }}>{t('common.retry')}</Button></span>
          {:else if p.id < 0 || (p.mine && p.status === 'live' && !p.msg && !session.me?.demo)}<div class="chk" role="progressbar" aria-label={t(p.id < 0 ? 'fc.checking' : 'fc.publishing')}><span></span></div>{/if}
          <!-- "I'm coming" and how many; the ask's author sees who instead (to them alone, the server's rule) -->
          {#if p.help && live}
            {@const h = p.help}
            <div class="come">
              {#if p.mine}
                {#if h.who?.length}
                  <span class="who-came">{#each h.who.slice(0, 4) as w (w.id)}<span class="f"><Avatar person={w} size={28} /></span>{/each}</span>
                  <span class="cn">{t('fc.comingWho', { who: h.who.map((w) => w.name).join(', ') })}</span>
                {:else}<span class="cn quiet">{t('fc.comingNone')}</span>{/if}
              {:else}
                <Button kind="primary" size="s" on={h.me} onclick={() => coming(p)}>
                  {#snippet icon()}{#if h.me}<Check size={16} strokeWidth={2.6} />{:else}<Footprints size={16} strokeWidth={2.2} />{/if}{/snippet}{t(h.me ? 'fc.comingOn' : 'fc.coming')}
                </Button>
                {#if h.coming}<span class="cn">{tn('fc.comingN', h.coming)}</span>{/if}
              {/if}
            </div>
            <!-- said before the tap: my name goes to the author (the count is all anyone else sees) -->
            {#if !p.mine}<p class="cnote">{t('fc.comingNote')}</p>{/if}
          {/if}
          {#if live}
            <!-- App reactions are interactive; Telegram's counts stay separate and read-only. -->
            <div class="foot">
              <ChannelReactions post={p} {fail} />
              {#if p.reactions.length}<span class="rx" role="img" aria-label="{t('fc.reactions')}: {p.reactions.map((r) => `${glyph(r.emoji)} ${r.n}`).join(', ')}">
                {#each p.reactions as r (r.emoji)}<span class="r"><span class="e">{glyph(r.emoji)}</span>{compact(r.n)}</span>{/each}
              </span>{/if}
              <span class="go">
                {#if p.faces.length}<span class="faces" aria-hidden="true">{#each p.faces as f, i (i)}<span class="f" style:z-index={p.faces.length - i}><Avatar person={{ ...f, id: f.name.charCodeAt(0) }} size={20} tappable={false} /></span>{/each}</span>{/if}
                {#if !session.me?.demo}<IconButton kind="plain" size="s" icon={Share} label={t('event.share')} onclick={() => share(p)} />{/if}
                <Button kind="plain" size="s" label="{t('fc.discuss')}{p.comments ? ` ${compact(p.comments)}` : ''} · {t('fc.comments')}" onclick={() => talk(p)}>
                  {#snippet icon()}<MessageCircle size={16} strokeWidth={2.2} />{/snippet}{t('fc.discuss')}{#if p.comments}<span class="n">{' '}{compact(p.comments)}</span>{/if}
                </Button>
              </span>
            </div>
          {/if}
        </article>
        {/if}
        </div>
      {/each}
      {#if searching && !matched.length}<EmptyState inline text={t(channel.more ? 'fc.searchLoaded' : 'clubs.nothing')} />{/if}
    </div>
  {:else if !channel.feed && pages[channel.key]?.failed}
    <EmptyState title={t('common.offline')} onretry={() => refreshChannel()} />
  {:else if searching && channel.feed}
    <EmptyState inline text={t(channel.more ? 'fc.searchLoaded' : 'clubs.nothing')} />
  {:else if channel.tag && channel.feed}
    <EmptyState inline text={t('fc.tagNone')} />
  {:else if channel.feed}
    <EmptyState icon={TAB_ICON.forum} title={t('fc.emptyTitle')} text={t('fc.emptyText')} />
  {/if}

  {#if channel.more}<div class="earlier"><Button kind="plain" size="m" loading={older} onclick={earlier}>{t(searching && !matched.length ? 'fc.searchMore' : 'fc.earlier')}</Button></div>{/if}
  <div class="tail"></div>
</div>

<style>
  .page { overflow-anchor: none; /* steady() does it, in every browser */ position: absolute; inset: 0; padding: var(--page-top) var(--gutter) 0; display: flex; flex-direction: column; }
  .page > :global(*) { flex-shrink: 0; }
  .earlier { display: flex; justify-content: center; padding: var(--s-3) 0; }
  .tail { height: calc(var(--bottom) + var(--s-8)); }
  /* the "N new" pill: floats under the capsule, takes no room in the list */
  .pill { position: sticky; top: calc(var(--head-bottom) + var(--s-2) - var(--page-top)); z-index: var(--z-sticky); height: 0; display: flex; justify-content: center; }
  .pin { display: flex; height: max-content; }

  /* no cards: the way to write is a field on the ground; a post lies flat on it, the face a rail of its own, the name
     and the time one line, the words beside the face, a hairline from the words' edge between posts; the row under the
     words is bare icons and counts (no chips) */
  /* the writing row: the window's own top row (ChannelCompose .top), the same places and sizes */
  .compose { position: relative; display: flex; align-items: center; gap: var(--s-3); padding: var(--s-1) 0 var(--s-2); }
  .open { flex: 1; min-width: 0; display: flex; align-items: center; gap: var(--s-3); text-align: left; }
  .open::before { content: ''; position: absolute; inset: 0; } /* the whole row is the tap */
  .prompt { flex: 1; min-width: 0; height: 40px; padding: 0 var(--s-4); border-radius: var(--r-full); background: var(--fill); font: 450 var(--fs-body)/1.3 var(--font-text); line-height: 40px; color: var(--text-3); }
  .places { position: relative; flex: none; display: flex; --plain-ink: var(--text-3); } /* above the row's reach */
  /* the topics: one row of chips that runs to the screen's edges and scrolls sideways (4 px of block room: the chips'
     44 px reach stays whole) */
  .tags { display: flex; gap: var(--s-2); overflow-x: auto; scrollbar-width: none; scroll-snap-type: x proximity;
    margin: 0 calc(-1 * var(--gutter)); padding: var(--s-1) var(--gutter) var(--s-2); scroll-padding-inline: var(--gutter); }
  .tags::-webkit-scrollbar { display: none; }
  .tags > :global(*) { scroll-snap-align: start; }
  /* a review's subject: a quiet capsule over the words */
  .subj { justify-self: start; max-width: 100%; display: inline-flex; align-items: center; gap: 6px; min-height: 28px; margin-top: var(--s-2); padding: 0 var(--s-3) 0 10px;
    border-radius: var(--r-full); background: var(--fill); color: var(--text-2); font: 600 var(--fs-cap)/1.2 var(--font-text); position: relative; }
  .subj::before { content: ''; position: absolute; inset: -8px 0; } /* 44 to the finger */
  .subj:active { opacity: 0.6; }
  .subj :global(svg) { flex: none; }
  .subj + .tx { margin-top: var(--s-2); }

  .feed { display: flex; flex-direction: column; }
  .post { position: relative; display: grid; grid-template-columns: 36px minmax(0, 1fr) auto; column-gap: var(--s-3); padding: var(--s-4) 0; border-radius: var(--r-m); }
  .item + .item .post::before { content: ''; position: absolute; top: 0; left: calc(36px + var(--s-3)); right: 0; height: 0.5px; background: var(--separator); }
  .post > :not(.head) { grid-column: 2 / -1; }
  .feed:not(.settled) .post { animation: rise 320ms var(--ease) backwards; animation-delay: calc(var(--i) * 30ms); } /* the first screen settles top down */
  @keyframes rise { from { opacity: 0; transform: translateY(8px); } }
  .post.off { opacity: 0.6; }
  /* the post the bot's button pointed at: an accent wash that fades */
  .feed .post.lit { animation: lit 1.8s var(--ease); }
  @keyframes lit { 0%, 45% { background: var(--accent-soft); } }
  /* the line between the new and the seen: a word on a hairline in the accent, its arrow up at the new ones */
  .nw { display: flex; align-items: center; gap: var(--s-1); margin: var(--s-1) var(--s-2) 0; font: 600 var(--fs-cap)/1 var(--font-text); color: var(--accent-text); letter-spacing: 0.02em; }
  .nw::before, .nw::after { content: ''; flex: 1; height: 1px; margin: 0 var(--s-1); background: currentColor; opacity: 0.35; }

  .head { display: contents; }
  .rail { grid-area: 1 / 1 / span 2; align-self: start; position: relative; display: flex; }
  .av { flex: none; width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center; background: var(--surface-2);
    color: var(--text-2); font: 600 var(--fs-cap)/1 var(--font-text); letter-spacing: 0.02em; }
  .av.anon { background: var(--fill-2); color: var(--text); }
  /* new since my last visit: a small accent dot on the face's shoulder, cut out of it by the ground */
  .dot { position: absolute; top: 0; right: -1px; width: 10px; height: 10px; border-radius: 50%; background: var(--accent); box-shadow: 0 0 0 2px var(--bg); }
  .who { grid-column: 2; min-width: 0; display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 6px; }
  .who b { font: 600 var(--fs-body)/1.25 var(--font-text); color: var(--text); letter-spacing: -0.01em; }
  .name { display: flex; min-width: 0; max-width: 100%; padding: 0; text-align: left; }
  .name:active { opacity: 0.6; }
  .meta { display: flex; flex-wrap: wrap; gap: 0 6px; min-width: 0; font: 450 var(--fs-cap)/1.3 var(--font-text); color: var(--text-3); white-space: nowrap; }
  .mk { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
  .mk::before { content: '·'; margin-right: 6px; color: var(--text-3); }
  .mk.warning { color: var(--warning-text); }
  .mk.hot { color: var(--warning-text); text-transform: lowercase; } /* being discussed: a quiet tinted word by the time (no emoji: it shouted) */
  .end { grid-area: 1 / 3; align-self: start; display: flex; margin: -7px -8px -7px 0; --plain-ink: var(--text-3); }
  .flag { display: flex; align-items: center; gap: 5px; margin-top: var(--s-1); color: var(--warning-text); font: 600 var(--fs-cap)/1.2 var(--font-text); letter-spacing: 0.01em; }

  /* the words: four whole lines ending in an ellipsis while closed (no fade: it read as a rendering fault); open, the
     height glides to the whole and then lets go (max-height: none: right whatever was measured) */
  .tx { margin-top: 2px; font: 450 var(--fs-body)/1.47 var(--font-text); letter-spacing: -0.006em; color: var(--text); white-space: pre-line; overflow-wrap: break-word;
    max-height: 5.9em; display: -webkit-box; -webkit-line-clamp: 4; line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; }
  .tx.open { display: block; max-height: none; animation: unfold 420ms var(--ease); }
  @keyframes unfold { from { max-height: 5.9em; } to { max-height: var(--h); } }
  .more { display: flex; margin: 0 0 0 calc(-1 * var(--s-2)); --plain-ink: var(--text-2); }
  .more + .pics { margin-top: var(--s-1); } /* the button's own air is the gap */
  .pics { display: grid; gap: 2px; margin-top: var(--s-3); border-radius: var(--r-m); overflow: hidden; box-shadow: 0 0 0 0.5px var(--line-2); }
  .pics.n2, .pics.n4 { grid-template-columns: 1fr 1fr; }
  .pics.n3 { grid-template-columns: 2fr 1fr; grid-template-rows: 1fr 1fr; }
  .pics.n3 .ph:first-child { grid-row: span 2; }
  .ph { display: block; aspect-ratio: 4 / 3; background: var(--surface-2); overflow: hidden; }
  .pics.n1 .ph { aspect-ratio: var(--ar, 4 / 3); } /* one: whole, its own shape (between 3:4 and 2:1) */
  .pics.n3 .ph { aspect-ratio: auto; min-height: 90px; }
  .ph img { width: 100%; height: 100%; object-fit: cover; display: block; }
  /* my held post's why: a quiet line under the words, the tip's bulb in the mark's tone */
  .held { margin-top: var(--s-2); font: 450 var(--fs-sub)/1.4 var(--font-text); color: var(--text-2); }
  .held .fix { display: flex; gap: 6px; margin-top: var(--s-2); color: var(--text); }
  .held .fix :global(svg) { flex: none; margin-top: 1px; color: var(--warning-text); }
  .chk { position: relative; height: 3px; margin-top: var(--s-3); border-radius: var(--r-full); background: var(--surface-2); overflow: hidden; }
  .chk span { position: absolute; inset: 0 auto 0 0; width: 40%; border-radius: inherit; background: var(--accent); animation: chk 1.1s ease-in-out infinite; }
  @keyframes chk { from { transform: translateX(-100%); } to { transform: translateX(250%); } }
  @media (prefers-reduced-motion: reduce) { .chk span { animation: none; width: 100%; opacity: 0.5; } .feed .post { animation: none; } }

  .come { display: flex; align-items: center; gap: var(--s-3); min-height: 36px; margin-top: var(--s-3); }
  .cn { min-width: 0; font: 500 var(--fs-sub)/1.35 var(--font-text); color: var(--text-2);
    display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .cn.quiet { color: var(--text-3); }
  .cnote { margin-top: var(--s-1); font: 450 var(--fs-cap)/1.35 var(--font-text); color: var(--text-3); }
  .who-came { flex: none; display: flex; }
  .who-came .f + .f { margin-left: -8px; }

  .foot { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s-2) var(--s-4); margin: var(--s-2) 0 calc(-1 * var(--s-2)); }
  .rx { display: flex; flex-wrap: wrap; gap: var(--s-1) var(--s-3); }
  .r { display: inline-flex; align-items: center; gap: 4px; color: var(--text-2); font: 500 var(--fs-sub)/1 var(--font-text); font-variant-numeric: tabular-nums; }
  .e { font-size: var(--fs-body); line-height: 1; }
  /* the row's second half keeps to the right and takes what room is left, the faces first */
  .go { flex: 1 0 auto; max-width: 100%; display: flex; align-items: center; justify-content: flex-end; gap: var(--s-1); margin-right: calc(-1 * var(--s-3)); --plain-ink: var(--text-2); }
  .go > :global(.btn) { padding-inline: var(--s-3); }
  .n { margin-left: 5px; opacity: 0.6; font-variant-numeric: tabular-nums; }
  /* as many faces as that room holds, the newest first and on top: the ones that don't fit wrap to a second line, out
     of sight (whole faces only, never a cut one); of no width of their own, so they never push the row to wrap */
  .faces { flex: 1 1 0; width: 0; min-width: 0; display: flex; flex-wrap: wrap; justify-content: flex-end; row-gap: 8px; height: 24px; padding: 2px; overflow: hidden; }
  .faces::before { content: ''; height: 20px; } /* line 1's first item, so even the first face wraps away when there is no room for it */
  .f { display: flex; }
  .f + .f { margin-left: -6px; }
  .faces :global(.av), .who-came :global(.av) { box-shadow: 0 0 0 1.5px var(--bg); }
</style>
