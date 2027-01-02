<script lang="ts">
  // The Forum tab: the public channel's posts in the server's order, one column under thin lines and nothing else: no
  // filters, no rows of other things. The idea: the Forum has no windows. A post rises out of its own row to become the
  // screen (Thread), and every word is written in one glass field with my face on it (Field): a tap on the face flips
  // it to a mask. The round "+" is the way to write; the tab's other places (reviews, study partners, research) wait behind the dots by the title, and beside them Telegram's plane opens the Forum's channel
  // for those who read it there (no such button for a store reviewer's made-up account, or in a client's build: there
  // is no channel of theirs to open); the search is a pull down, as on every tab.
  // Live (lib/state/wire.ts), and nothing jumps: new posts never come above the one I'm reading, they wait behind an
  // "N new" pill; a line stands where I stopped reading last time; the feed pages by itself near its end.
  // It looks the same for every viewer, staff too: the channel's moderation lives in Admin alone.
  import { flushSync, tick, untrack } from 'svelte';
  import Plus from '@lucide/svelte/icons/plus';
  import ArrowUp from '@lucide/svelte/icons/arrow-up';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import ChartNoAxesColumn from '@lucide/svelte/icons/chart-no-axes-column';
  import BookOpen from '@lucide/svelte/icons/book-open';
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import { fitTitle, largeTitle } from '../../ui/title';
  import { glass } from '../../ui/glass';
  import { menuAction, type MenuItem } from '../../ui/menu';
  import PullSearch, { PULL } from '../../ui/PullSearch.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import { api, ApiErr, type ChannelFeedPost } from '../../lib/api';
  import { fw as t } from '../../lib/i18n/forumb';
  import { tn } from '../../lib/i18n/index.svelte';
  import { hit } from '../../lib/search';
  import type { ForumRoad } from '../../lib/stats';
  import { steady } from '../../lib/steady';
  import { haptic, openLink } from '../../lib/tg';
  import { nowTs } from '../../lib/time';
  import { moment, open, overlays, say, ui } from '../../lib/state/ui.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { data, loadResearch } from '../../lib/state/data.svelte';
  import { channel, latestChannelMsg, loadChannel, markChannelSeen, pages } from '../../lib/state/channel.svelte';
  import { loadOlder, refreshChannel } from '../../lib/state/channelActions.svelte';
  import { withTerms } from '../../lib/state/terms';
  import { CHANNEL, gate, keyOf, type PostTranslation } from './shared.svelte';
  import { joinAsk } from '../../lib/state/join.svelte';
  import { openJoinAsk } from '../join/said';
  import { compose } from './Write.svelte';
  import { channelReadFrom } from './read';
  import Post from './Post.svelte';
  import Thread from './Thread.svelte';

  let page = $state<HTMLElement>();
  channel.tag = null; // the whole feed, always: the Forum has no filters
  const me = $derived(session.me);
  const here = $derived(ui.tab === 'forum');
  const TOP = $derived(ui.pills ? 0 : PULL); // the pull-down search field above the feed: not where the bar has the search
  let atTop = $state(true);
  const nearTop = (node?: HTMLElement) => (node?.scrollTop ?? 0) < TOP + 40;
  let visibility = $state<DocumentVisibilityState>();

  // fresh each time the tab comes into view (between, the live wire keeps it)
  $effect(() => { if (here) untrack(() => { void loadChannel('new'); void loadResearch(); }); });

  // look B: the same offer as a sheet, one of the launch's moments, the first time the tab is in sight
  $effect(() => {
    if (!here || joinAsk.look !== 'b' || !joinAsk.forum || me?.demo || !CHANNEL) return;
    untrack(() => moment(() => (joinAsk.forum ? openJoinAsk('forum') : undefined)));
  });

  // an ask for help leaves on its minute, before the next refresh says so
  let clock = $state(nowTs());
  $effect(() => { if (!here) return; clock = nowTs(); const every = setInterval(() => { clock = nowTs(); }, 60_000); return () => clearInterval(every); });
  const up = (p: ChannelFeedPost) => !p.help || p.help.until > clock;

  // A held post may be published much later. New public messages are let in by the channel's order, whoever wrote
  // them, and only while I am at the top: further down they wait behind the pill, nothing moves under the eye.
  let through = $state(0);
  // a build on the Minecraft server lives in that server's own place (Smp): mine on its way is not shown here either
  const feed = $derived(pages.new.posts?.some((p) => p.topic === 'mc') ? pages.new.posts.filter((p) => p.topic !== 'mc') : pages.new.posts);
  const latest = $derived(latestChannelMsg(feed ?? []));
  const admitted = (p: ChannelFeedPost) => up(p) && (p.status !== 'live' || (p.msg ?? 0) <= through);
  const list = $derived((feed ?? []).filter(admitted));
  const waiting = $derived((feed ?? []).filter((p) => up(p) && !admitted(p)).length);
  // A publication can land after the offset changes and before the browser delivers the scroll event.
  $effect(() => {
    if (latest <= through) return;
    if (through && atTop) atTop = nearTop(page);
    if (!through || atTop) through = latest;
  });
  let going = false; // a tap is taking me up: the scroll is its, not steady()'s
  function seeNew() {
    haptic.tap(); going = true; through = latest;
    void tick().then(() => { going = false; });
    page?.scrollTo({ top: TOP, behavior: 'smooth' });
  }

  // the pull-down search, over the posts held, by their words only (never a signature: an anonymous post has none to match)
  // shortcut: the loaded pages only; a server search when the channel outgrows them
  let q = $state('');
  const searching = $derived(!!q.trim());
  const rows = $derived(searching ? list.filter((p) => hit(q, [p.body])) : list);
  // a change above what I'm reading (a post edited, deleted, grown by a row) leaves the text where it is
  $effect.pre(() => {
    const stays = new Set(rows.map((p) => String(p.id)));
    untrack(() => { if (page && !atTop && !going) void tick().then(steady(page, 'data-post', stays)); });
  });

  // where I stopped last time: taken once a visit, before this visit moves the mark. Only rows that enter the viewport
  // move it: a lifted older post must not mark newer posts below the fold. Prefetches, a covered tab and the pill do not count. A mask's post
  // counts as new even when it is mine: the line must not tell whose it is.
  let seen = $state<number | null>(null);
  let reader = $state.raw<IntersectionObserver>();
  const messages = new Map<Element, number>();
  // Register when the row actually mounts, including pages and pill admissions. An effect's one-time DOM scan
  // can run before the each block has drawn its new rows. Attachments also follow an observer replaced meanwhile.
  function readRow(node: HTMLElement, post: ChannelFeedPost) {
    const io = reader, msg = post.status === 'live' ? post.msg : null;
    if (!io || !msg) return;
    messages.set(node, msg);
    io.observe(node);
    return () => { io.unobserve(node); messages.delete(node); };
  }
  $effect(() => {
    const visit = channel.visit;
    if (!here) { seen = null; return; }
    if (visibility !== 'visible' || overlays.length || ui.gate || session.banned || !visit || !page) return;
    seen ??= visit.seen;
    const io = new IntersectionObserver((entries) => {
      if (reader !== io) return;
      const msg = entries.reduce((max, e) => e.isIntersecting ? Math.max(max, messages.get(e.target) ?? 0) : max, 0);
      if (msg) void markChannelSeen(msg);
    }, { root: page });
    reader = io;
    return () => { reader = undefined; io.disconnect(); };
  });
  const readFrom = $derived(searching ? null : channelReadFrom(rows, seen));

  // road: asked for by the row's answer button or empty field: the screen is there before the tap ends, so its field
  // can take the focus in that same tap (or a phone won't bring its keyboard up)
  const thread = (post: ChannelFeedPost, from: HTMLElement | null, road?: ForumRoad, postTranslation?: PostTranslation) => {
    const id = open(Thread, { post, from, road, postTranslation }, 'sheet.comments', `forum:${post.id}`);
    if (road) flushSync();
    return id;
  };
  // a post asked for from outside (a shared link, the Afisha's card, the search, the bot's button): its screen, out of
  // its row if it is here
  $effect(() => {
    const id = channel.focus;
    if (!here || id == null) return;
    untrack(() => {
      channel.focus = null;
      const post = feed?.find((p) => p.id === id);
      if (post) thread(post, page?.querySelector<HTMLElement>(`[data-post="${id}"] article`) ?? null);
      else void api.channelPost(id).then((p) => { if (ui.tab === 'forum') thread(p, null); },
        (e) => say(t(e instanceof ApiErr && e.code === 'not_found' ? 'fc.gone' : 'common.error'), 'thinking_face_3d'));
    });
  });

  // the next page comes by itself as the end nears; one that did not come waits behind "Show earlier"
  let paging = $state(false), stuck = $state(false);
  async function older() {
    if (paging) return;
    paging = true;
    try { await loadOlder(); stuck = false; } catch { stuck = true; } finally { paging = false; }
  }
  const near = (node: HTMLElement) => {
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting && !stuck) void older().finally(() => { io.unobserve(node); io.observe(node); }); }, { root: page, rootMargin: '600px' });
    io.observe(node);
    return () => io.disconnect();
  };

  // the tab's other places: the subjects' and teachers' reviews, study partners, research (the students' voice);
  // and my old appeals to the Student Government, for their author alone (=== true: a copy kept from before has an object here for everyone)
  const places = $derived<MenuItem[]>([
    ...(me?.subjects ? [{ label: t('rv.title'), icon: BookOpen, onselect: () => sheets.subjects(true) },
      { label: t('sj.partners'), icon: UsersRound, onselect: () => sheets.subjects() }] : []),
    { label: t('research.title'), icon: ChartNoAxesColumn, onselect: () => sheets.research() },
    ...(me?.appeals === true && data.appeals?.length !== 0 ? [{ label: t('apl.mine'), icon: Megaphone, onselect: () => sheets.appeals() }] : []),
  ]);
  const tg = $derived(me?.demo ? null : CHANNEL);
  const more = $derived(menuAction(places, { label: t('fc.places'), align: 'end' })!);

  // the round "+" floats beside the tab bar: it lives next to the bar, outside the tab's own edge fade
  const beside = (node: HTMLElement) => { page?.closest('.tab')?.parentElement?.append(node); return () => node.remove(); };
  function write() { haptic.tap(); withTerms(() => gate(() => compose())); }
  // under the writing window the plus steps out of sight, and is back in the frame the window starts to leave (it came
  // back only once the window was gone: after the tab bar, on a fade of its own)
  const writing = $derived(overlays.some((o) => !o.closing && typeof o.key === 'string' && /^forum:(new|edit:)/.test(o.key)));
</script>

<svelte:document bind:visibilityState={visibility} />

<div class="page scroll" bind:this={page} onscroll={(e) => { atTop = nearTop(e.currentTarget); }}>
  <PullSearch bind:value={q} placeholder={t('fc.search')} />
  <!-- new posts while I read further down: a floating pill, never a jump -->
  <div class="pill">{#if waiting && !atTop}<button onclick={seeNew}><ArrowUp size={16} strokeWidth={2.4} />{tn('fc.newSince', waiting)}</button>{/if}</div>
  <div class="top">
    <h1 class="ttl" class:two={!!tg} use:fitTitle use:largeTitle={'forum'}>{t('tab.forum')}</h1>
    {#if tg}<button class="places tg" aria-label={t('fct.tg')} onclick={() => { haptic.tap(); openLink(tg); }}><TelegramMark size={22} /></button>{/if}
    <button class="places" aria-label={more.label} aria-haspopup={more.haspopup} onclick={(e) => { haptic.tap(); more.run(e); }}>{#if more.icon}<more.icon size={22} />{/if}</button>
  </div>
  <!-- the Forum's own channel, offered once, look A: a card in the feed's flow, its own chunk (lib/state/join.svelte.ts) -->
  {#if joinAsk.look === 'a' && joinAsk.forum && tg}<div class="ask">{#await import('../join/JoinCard.svelte') then m}<m.default kind="forum" />{/await}</div>{/if}
  <!-- the students' Minecraft server: its builds and talk have a place of their own, one tap from here, and stay out
       of this feed -->
  {#if me?.forumMc && !searching}
    <button class="smp" onclick={() => { haptic.tap(); void sheets.smp(); }}>
      <span class="ic" aria-hidden="true"><Gamepad2 size={20} /></span>
      <span class="tx"><b>KBTU SMP</b><small>{t('forumb.mc.row')}</small></span>
      <ChevronRight size={18} aria-hidden="true" />
    </button>
  {/if}
  {#if !feed && pages.new.failed}
    <EmptyState title={t('common.offline')} onretry={() => refreshChannel('new')} />
  {:else if !feed}
    {#each { length: 5 } as _, i (i)}
      <div class="sk" aria-hidden="true"><span class="dot"></span><span class="lines"><i></i><i></i><i></i></span></div>
    {/each}
  {:else if !rows.length && searching}
    <EmptyState inline text={t(channel.more ? 'fc.searchLoaded' : 'clubs.nothing')} />
  {:else if !rows.length}
    <div class="empty"><h2>{t('forumb.empty')}</h2><p>{t('forumb.emptyText')}</p></div>
  {:else}
    {#each rows as p (keyOf(p))}
      {#if p.id === readFrom}<p class="read" role="separator"><span>{t('forumb.read')}</span></p>{/if}
      <div data-post={p.id} {@attach (node) => readRow(node, p)}><Post post={p} {clock} onopen={(row, road, translation) => thread(p, row, road, translation)} /></div>
    {/each}
  {/if}
  {#if feed && channel.more}
    {#if stuck || (searching && !rows.length)}
      <div class="more"><button class="earlier" disabled={paging} onclick={() => { haptic.tap(); stuck = false; void older(); }}>{t(searching ? 'fc.searchMore' : 'fc.earlier')}</button></div>
    {:else}
      <div class="more" {@attach near}><span class="spin"></span></div>
    {/if}
  {/if}
  <div class="plusroom"></div>
</div>
<div class="plus" class:off={!here || ui.gate} class:under={writing} {@attach beside}>
  <button class="fab glass glass-pill" data-compose aria-label={t('fc.new')} use:glass={{ bloom: true }} onclick={write}><Plus size={26} strokeWidth={2.2} /></button>
</div>

<style>
  /* relative: the search's spacer (PullSearch .hold) is measured in the page. Static, a page shorter than the screen (the
     grey rows before the posts, no network, no posts) could not scroll past the hidden search: the title stood 56 px low
     over an empty strip, and stayed there once the posts were in */
  .page { position: relative; overflow-anchor: none; /* steady() does it, in every browser */ height: 100%; padding-top: var(--page-top); }
  .top { position: relative; }
  .ask { margin: var(--s-2) var(--gutter) 0; }
  .ttl { margin: 8px var(--gutter) 6px; padding: 0 var(--s-10) 0 4px; font: 700 var(--fs-title)/1.05 var(--font-display); letter-spacing: -0.04em; overflow-wrap: break-word; }
  /* the tab's other places: quiet dots at the title's end */
  .places { position: absolute; right: calc(var(--gutter) - 6px); bottom: 2px; width: var(--tap); height: var(--tap); display: grid; place-items: center; padding: 0; border: 0; border-radius: var(--r-full);
    background: none; color: var(--text-2); }
  .places:active { background: var(--fill); }
  .tg { right: calc(var(--gutter) - 6px + var(--tap)); }
  .ttl.two { padding-right: calc(var(--s-10) + var(--tap)); }

  /* the Minecraft server's place: one quiet row over the posts, closed by the same hairline as they are */
  .smp { width: 100%; display: flex; align-items: center; gap: var(--s-3); padding: var(--s-3) var(--gutter); border: 0; border-radius: 0; border-bottom: 0.5px solid var(--separator); background: none; color: var(--text-3); text-align: start; }
  .smp:active { background: var(--fill); }
  .smp .ic { flex: none; width: 36px; height: 36px; display: grid; place-items: center; border-radius: var(--r-full); background: var(--fill); color: var(--text); }
  .smp .tx { flex: 1; min-width: 0; display: grid; }
  .smp b { font: 600 var(--fs-body)/1.3 var(--font-text); color: var(--text); }
  .smp small { font: var(--type-sub); color: var(--text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

  /* the "N new" pill: floats under the capsule, takes no room in the list */
  .pill { position: sticky; top: calc(var(--head-bottom) + var(--s-2) - var(--page-top)); z-index: var(--z-sticky); height: 0; display: flex; justify-content: center; }
  .pill button { height: 36px; display: inline-flex; align-items: center; gap: var(--s-2); padding: 0 var(--s-4); border: 0; border-radius: var(--r-full); color: var(--text); font: var(--type-label);
    background: var(--glass-solid); box-shadow: var(--elev-3), inset 0 0 0 0.5px var(--separator); /* solid: no blur over the list */
    font-variant-numeric: tabular-nums; animation: drop var(--t-base) var(--ease) backwards; }
  @keyframes drop { from { opacity: 0; transform: translateY(-8px); } }

  /* where I stopped last time: a hairline with a few words in it */
  .read { display: flex; align-items: center; gap: var(--s-3); margin: 0; padding: var(--s-3) var(--gutter); font: var(--type-sub); color: var(--text-3); border-bottom: 0.5px solid var(--separator); }
  .read::before, .read::after { content: ''; flex: 1; height: 0.5px; background: var(--separator); }

  .empty { display: grid; gap: var(--s-2); justify-items: center; padding: 22vh var(--s-8) 0; text-align: center; }
  .empty h2 { margin: 0; font: var(--type-section); letter-spacing: -0.02em; }
  .empty p { margin: 0; font: var(--type-body); color: var(--text-2); }

  .sk { display: flex; gap: var(--s-3); padding: var(--s-4) var(--gutter) var(--s-5); border-bottom: 0.5px solid var(--separator); animation: sk 1.6s ease-in-out infinite; }
  .dot { flex: none; width: 36px; height: 36px; border-radius: var(--r-full); background: var(--fill); }
  .lines { flex: 1; display: grid; gap: var(--s-2); padding-top: 3px; }
  .lines i { height: 11px; border-radius: var(--r-full); background: var(--fill); }
  .lines i:nth-child(1) { width: 38%; }
  .lines i:nth-child(2) { width: 92%; }
  .lines i:nth-child(3) { width: 64%; }
  @keyframes sk { 50% { opacity: 0.45; } }

  .more { display: grid; place-items: center; height: 72px; }
  .earlier { height: 36px; padding: 0 var(--s-4); border: 0; border-radius: var(--r-full); background: var(--fill); color: var(--text); font: var(--type-label); }
  .spin { width: 20px; height: 20px; border-radius: var(--r-full); border: 2px solid var(--fill-2); border-top-color: var(--text-2); animation: spin 0.8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  /* the last post rests whole above the "+" (the bar's own room is the tab shell's padding) */
  .plusroom { height: calc(56px + var(--s-4)); }

  /* the round "+": in the middle above the bar: the corners belong to the menu button, which the student moves along
     either edge. The bar's twin: the same glass, read by its own rim and light, nothing drawn round it (the owner,
     Dec 24: a dark pool under it ate the posts' words). Under a sheet it leaves with the bar, the same way on the
     same clock; under the writing window (the bar stays, the keyboard covers both) it only steps out of sight. */
  .plus { position: absolute; left: calc(50% - 28px); bottom: calc(var(--nav-bottom) + var(--nav-h) + var(--s-3)); z-index: var(--z-nav); width: 56px; height: 56px;
    transition: transform var(--glide-back), opacity var(--t-fast), visibility 0s; }
  .fab { position: relative; width: 100%; height: 100%; display: grid; place-items: center; padding: 0; border: 0; border-radius: var(--r-full); color: var(--text); overflow: hidden;
    transition: transform var(--t-spring) var(--ease-bounce); }
  .fab:active { transform: scale(var(--swell)); opacity: 1; transition-duration: var(--t-press); } /* a glass island under the finger, as the bar's round buttons */
  /* off with its page: the Forum is gone in the tap's frame, so the plus is out within a press's blink, never left over another tab's page */
  .plus.off { opacity: 0; visibility: hidden; transform: scale(0.6); pointer-events: none; transition: transform var(--t-fast) var(--ease-in), opacity var(--t-fast), visibility 0s var(--t-fast); }
  :global(html[data-navoff]) .plus { transform: translateY(calc(100% + var(--nav-bottom) + var(--nav-h) + var(--s-3) + 40px)); visibility: hidden; pointer-events: none;
    transition: transform var(--t-slow) var(--ease-spring), visibility 0s var(--t-slow); }
  .plus.under { opacity: 0; pointer-events: none; }
  @media (min-width: 800px) { .plus { left: auto; right: max(var(--gutter), calc(50% - 284px)); bottom: var(--s-6); } }
  @media (prefers-reduced-motion: reduce) { .sk, .spin, .pill button { animation: none; } }
</style>
