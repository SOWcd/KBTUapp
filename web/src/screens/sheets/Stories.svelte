<script lang="ts">
  import { statusLayer } from '../../lib/statusColor';
  import { nameOf } from '../../lib/short';
  // News as stories: a club's posts full screen, one at a time. A tap on the right goes on, on the
  // left back; past a club's last post the next club follows, past the last club it closes; a pull down, Back or the
  // cross closes. No timer: posts are read, not glanced at. Seen posts are marked read (the circle's ring and the dot go).
  // No reactions or comments on a club's own post (two reactions were thin; talk lives in the forum). In ⋯: edit, pin, show on
  // List, take down, report. A club's new event is a story of its own: its cover, when and where, and a tap to open it.
  import { onMount } from 'svelte';
  import X from '@lucide/svelte/icons/x';
  import Flag from '@lucide/svelte/icons/flag';
  import EyeOff from '@lucide/svelte/icons/eye-off';
  import Pin from '@lucide/svelte/icons/pin';
  import Eye from '@lucide/svelte/icons/eye';
  import Newspaper from '@lucide/svelte/icons/newspaper';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import { api, type Post } from '../../lib/api';
  import Poster from '../../ui/Poster.svelte';
  import { close, removeOverlay, hideChrome, say, ui, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { session, loadMe } from '../../lib/state/session.svelte';
  import { cancelCasting } from '../../lib/state/castingCancel';
  import { data, loadNews, phrase } from '../../lib/state/data.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { ago, dayMonth, relDay, time } from '../../lib/time';
  import { inApp } from '../../lib/native';
  import { haptic, onAndroid, openLink } from '../../lib/tg';
  import { compact } from '../../lib/chats';
  import { coverFor, focusPos } from '../../lib/photo';
  import { castingOn, tagName, storyStart, seenEv, markSeen, type StoryGroup } from '../../lib/posts';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import CastingBlock from '../../ui/CastingBlock.svelte';
  import Linked from '../../ui/Linked.svelte';
  import RichText from '../../ui/RichText.svelte';
  import { linkButtons } from '../../lib/social';
  import { menuAction } from '../../ui/menu';
  import { calm } from '../../ui/fold';

  // at: open on that post of the first club (a club page's news list), else its first unread
  let { overlay, groups, start = 0, at }: { overlay: Overlay; groups: StoryGroup[]; start?: number; at?: number } = $props();

  let gi = $state(0);
  let pi = $state(0);
  const g = $derived(groups[gi]);
  const p = $derived(g?.items[pi]?.post);
  const ev = $derived(g?.items[pi]?.ev);
  let root: HTMLDivElement;
  let gone = false;

  onMount(() => {
    gi = start; pi = at ?? storyStart(groups[start], seenEv);
    root.animate([{ opacity: 0, transform: 'scale(0.96)' }, { opacity: 1, transform: 'none' }], { duration: 260, easing: 'cubic-bezier(.2,.8,.2,1)' });
    haptic.soft();
    return hideChrome(false, true);
  });
  function leave() {
    if (gone) return;
    gone = true;
    // from where it is: under the finger that let it go (it went back to the top and came down again), or part-way in
    // its opening; a pull goes on down the way the finger went, Back and the cross shrink it where it stands
    // (reduced motion, power saving: it fades where it is)
    const now = getComputedStyle(root), to = calm() ? now.transform : pull ? `translate3d(0,${pull + 160}px,0) scale(0.9)` : 'scale(0.94)';
    const a = root.animate([{ opacity: now.opacity, transform: now.transform }, { opacity: 0, transform: to }], { duration: 220, easing: pull ? 'ease-out' : 'ease-in', fill: 'forwards' });
    a.onfinish = () => removeOverlay(overlay.id);
    clearTimeout(timer); // the marks land before the Afisha dot is asked again
    if (read.size) void api.readPosts([...read]).catch(() => {}).then(() => loadMe());
  }
  $effect(() => { if (overlay.closing) leave(); });
  $effect(() => { overlay.title = t('page.news'); overlay.icon = Newspaper; overlay.theme = 'dark'; });

  // read once on screen; sent in one go a moment later
  const read = new Set<number>();
  let timer: ReturnType<typeof setTimeout> | undefined;
  $effect(() => { if (ev) { markSeen(ev.id); if (g) g.unread = g.items.some((s) => (s.post ? !s.post.read : !seenEv.has(s.ev!.id))); } });
  $effect(() => {
    if (!p || p.read || !session.me?.student) return;
    p.read = true; read.add(p.id);
    if (g) g.unread = g.items.some((s) => (s.post ? !s.post.read : !seenEv.has(s.ev!.id)));
    clearTimeout(timer);
    timer = setTimeout(() => api.readPosts([...read]).catch(() => {}), 600);
  });
  $effect(() => () => { clearTimeout(timer); if (!gone && read.size) api.readPosts([...read]).catch(() => {}); });

  function step(d: 1 | -1) {
    if (d > 0 ? pi < g.items.length - 1 : pi > 0) { pi += d; haptic.select(); return; }
    if (d > 0 ? gi < groups.length - 1 : gi > 0) { gi += d; pi = d > 0 ? storyStart(groups[gi], seenEv) : groups[gi].items.length - 1; haptic.select(); return; }
    if (d > 0) close(overlay.id);
  }
  function tap(e: MouseEvent) {
    if (moved) return;
    step(e.clientX > innerWidth * 0.33 ? 1 : -1);
  }

  // pull down to close
  let pull = $state(0), dragging = $state(false), y0 = 0, moved = false;
  function down(e: PointerEvent) { y0 = e.clientY; moved = false; dragging = true; }
  function move(e: PointerEvent) { if (!dragging) return; const d = e.clientY - y0; if (d > 8) moved = true; pull = Math.max(0, d); }
  function up() { if (!dragging) return; dragging = false; if (pull > 110) close(overlay.id); else pull = 0; setTimeout(() => (moved = false)); }


  async function pin() {
    if (!p) return;
    try {
      await api.updatePost(p.id, { pinned: !p.pinned }); haptic.ok(); say(phrase(p.pinned ? 'news.unpinSay' : 'news.pinSay'), 'sparkles_3d');
      p.pinned = !p.pinned;
      // one pin per club: the server unpinned the one before, and the open stories hold their own copies of the posts
      if (p.pinned) for (const x of groups.flatMap((gr) => gr.items)) if (x.post && x.post.org.id === p.org.id && x.post.id !== p.id) x.post.pinned = false;
      void loadNews();
    }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  // a post taken down or reported leaves the stories at once
  function drop(q: Post) {
    g.items.splice(g.items.findIndex((s) => s.post === q), 1);
    if (data.news) data.news = { casts: data.news.casts.filter((x) => x.id !== q.id), posts: data.news.posts.filter((x) => x.id !== q.id) };
    data.posts = data.posts.filter((x) => x.id !== q.id); // the News and the Feed
    data.castings = data.castings.filter((x) => x.id !== q.id);
    if (!g.items.length) { groups.splice(gi, 1); if (!groups.length) { close(overlay.id); return; } gi = Math.min(gi, groups.length - 1); pi = 0; return; }
    pi = Math.min(pi, g.items.length - 1);
  }
  async function takeDown() {
    if (!p) return;
    const q = p;
    if (!(await sheets.ask({ title: t('news.hideAsk'), text: t('news.hideText'), ok: t('news.hide'), cancel: t('common.cancel'), danger: true }))) return;
    try { await api.hidePost(q.id); haptic.ok(); say(t('news.hidden'), 'waving_hand_3d_default'); drop(q); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  // ⋯: the shared menu at the button (a tap outside, Escape or Back closes it, never the stories)
  const more = $derived.by(() => {
    const q = p;
    return q ? menuAction([
      ...(q.canEdit ? [{ label: t('news.edit'), onselect: () => sheets.composer(q.org.id, q) },
        { label: q.pinned ? t('news.unpin') : t('news.pin'), onselect: () => void pin() }] : []),
      ...(q.canEdit && q.casting && castingOn(q.casting) ? [{ label: t('casting.cancel'), destructive: true, onselect: () => void cancelCasting(q) }] : []),
      ...(!q.canEdit && (session.me?.student || inApp) ? [{ label: t('cm.report'), icon: Flag, onselect: report }] : []),
      ...(q.canDelete ? [{ label: t('news.hide'), icon: EyeOff, destructive: true, onselect: () => void takeDown() }] : []),
    ], { align: 'end' }) : null;
  });
  // with the side pills (ui.pills): ⋯ is the top pill (Overlay.action); on a phone inside Telegram it stays in the story's header
  $effect(() => { overlay.action = ui.pills ? more : undefined; });
  function report() { if (!p) return; const q = p; sheets.report('post', q.id, q.title, () => drop(q)); }
</script>

<div class="st" use:statusLayer={'page'} class:flat={onAndroid} bind:this={root} style:transform={pull ? `translate3d(0,${pull}px,0) scale(${1 - Math.min(pull, 300) / 2000})` : ''} class:back={!dragging}
  onpointerdown={down} onpointermove={move} onpointerup={up} onpointercancel={up} role="dialog" aria-modal="true" tabindex="-1" aria-label={g?.org.name}>
  {#if g && ev}
    {#key ev.id}<div class="bg ev" style="--c:{ev.tint}">{#if ev.cover}{@const c = coverFor(ev.cover, 'feed')!}<img draggable="false" class="haze" src={c.thumb} alt="" aria-hidden="true" /><img draggable="false" class="whole" src={c.url} alt="" decoding="async" style:aspect-ratio="{c.w} / {c.h}" />{:else}<Poster item={ev} size={180} radius={36} />{/if}</div>{/key}
    <button class="tapzone" onclick={tap} aria-label={t('story.next')}></button>
    <div class="top">
      <div class="bars">{#each g.items as _, i (i)}<i class:done={i < pi} class:now={i === pi}></i>{/each}</div>
      <div class="who">
        <button class="org" onclick={() => sheets.club(g.org.id)}><OrgLogo org={g.org} size={36} /><span><b class="ellipsis">{nameOf(g.org)}</b><small>{t('news.newEvent')}{ev.publishedAt ? ' · ' + ago(ev.publishedAt) : ''}</small></span></button>
        <button class="ib" onclick={() => close(overlay.id)} aria-label={t('common.close')}><X size={20} /></button>
      </div>
    </div>
    {#key ev.id}
      <div class="txt">
        <h2>{ev.title}</h2>
        <p>{relDay(ev.startsAt)}, {time(ev.startsAt)}{ev.place ? ' · ' + ev.place : ''}</p>
      </div>
    {/key}
    <div class="acts"><button class="open" onclick={() => sheets.event(ev.id)}>{t('story.openEvent')}</button></div>
  {:else if g && p}
    {#key p.id}
      <div class="bg" class:pic={!!p.photo}>
        {#if p.photo}<img draggable="false" src={p.photo.url} alt="" decoding="async" style:object-position={focusPos(p.photo)} />{/if}
      </div>
    {/key}
    <button class="tapzone" onclick={tap} aria-label={t('story.next')}></button>

    <div class="top">
      <div class="bars">{#each g.items as _, i (i)}<i class:done={i < pi} class:now={i === pi}></i>{/each}</div>
      <div class="who">
        <button class="org" onclick={() => sheets.club(g.org.id)}><OrgLogo org={g.org} size={36} />
          <span><b class="ellipsis">{nameOf(g.org)}</b><small>{ago(p.createdAt)}{#if p.tag}{' · ' + tagName(p.tag)}{/if}{#if p.editedAt}{' · ' + t('news.edited')}{/if}</small></span></button>
        {#if p.pinned}<span class="pinned" aria-label={t('news.pinned')}><Pin size={15} /></span>{/if}
        {#if more && !ui.pills}<button class="ib" onclick={more.run} aria-label={more.label} aria-haspopup={more.haspopup}>{#if more.icon}<more.icon size={20} />{/if}</button>{/if}
        <button class="ib" onclick={() => close(overlay.id)} aria-label={t('common.close')}><X size={20} /></button>
      </div>
    </div>

    {#key p.id}
      <!-- a post with text: on frosted glass, a busy poster behind it made it unreadable -->
      <!-- App-written links become buttons; Telegram ranges need the original text. -->
      {@const rich = p.titleFmt || p.fmt}
      {@const lt = rich ? { rest: p.title, buttons: [] } : linkButtons(p.title)}
      {@const lb = rich ? { rest: p.body, buttons: [] } : linkButtons(p.body)}
      {@const btns = [...lt.buttons, ...lb.buttons.filter((b) => !lt.buttons.some((x) => x.url === b.url))].slice(0, 2)}
      {@const card = !!((lb.rest || btns.length) && p.photo)}
      <div class="txt" class:card class:glass={card} class:theme-dark={card} class:plain={!p.photo}>
        {#if p.casting}<CastingBlock casting={p.casting} onphoto />{/if}
        {#if lt.rest}<h2>{#if rich}<RichText text={lt.rest} entities={p.titleFmt} />{:else}{lt.rest}{/if}</h2>{/if}
        {#if p.importantUntil}<p>{t('news.lastDay', { day: dayMonth(p.importantUntil) })}</p>{/if}
        {#if lb.rest}<p class="scroll">{#if rich}<RichText text={lb.rest} entities={p.fmt} />{:else}<Linked text={lb.rest} />{/if}</p>{/if}
        {#if btns.length}<div class="links">{#each btns as b (b.url)}<button class="lk" onclick={() => openLink(b.url)}>{#if b.kind === 'telegram'}<TelegramMark size={17} />{/if}{b.join ? t('story.join') : b.kind === 'telegram' ? t('tg.open') : t('story.link')}</button>{/each}</div>{/if}
      </div>
    {/key}

    {#if p.tg}
      <!-- a Telegram channel's post: its counts there, a tap opens it -->
      {@const tg = p.tg}
      <div class="acts">
        {#each tg.reactions.slice(0, 2) as [e, n] (e)}<button onclick={() => openLink(tg.url)}><span class="tge">{e}</span><b class="num">{compact(n)}</b></button>{/each}
        {#if tg.views}<span class="tgv"><Eye size={16} />{compact(tg.views)}</span>{/if}
        <button class="tgo" onclick={() => openLink(tg.url)}><TelegramMark size={17} />{t(tg.media === 'video' ? 'tg.video' : tg.media === 'file' ? 'tg.file' : 'tg.open')}</button>
      </div>
    {/if}
  {/if}
</div>

<style>
  .st { position: absolute; inset: 0; z-index: var(--z-sheet); background: #000; color: #fff; overflow: hidden; touch-action: none; user-select: none; }
  .st.back { transition: transform 260ms cubic-bezier(.32,.72,0,1); }
  .bg { position: absolute; inset: 0; background: #0E0F14; animation: in 220ms ease-out both; }
  .bg img { width: 100%; height: 100%; object-fit: cover; }
  .bg::after { content: ''; position: absolute; inset: 0; background: linear-gradient(180deg, rgba(0, 0, 0, 0.55), transparent 22%, transparent 45%, rgba(0, 0, 0, 0.85)); }
  .tapzone { position: absolute; inset: 0; }
  /* an event: its poster centred on its own tint */
  /* an event's poster whole, never cut (a wide poster lost its title and date in a square) */
  /* behind it the same picture out of focus fills the screen: a wide poster never sits in an empty field */
  .bg.ev .haze { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; filter: blur(36px) saturate(1.2); transform: scale(1.25); opacity: 0.55; }
  .bg.ev .whole { width: auto; height: auto; max-width: calc(100% - 32px); max-height: 46vh; object-fit: contain; position: relative; border-radius: var(--r-l); box-shadow: var(--shadow-card); }
  .bg.ev { overflow: hidden; display: grid; place-items: center; padding-bottom: 18vh; background: radial-gradient(90% 60% at 50% 35%, color-mix(in srgb, var(--c) 55%, transparent), #0E0F14 75%); }
  .acts .open, .lk { flex: 1; justify-content: center; background: #fff; color: #0B0D14; font: 700 15.5px/1 var(--font-text); }
  .top { position: absolute; left: 12px; right: 12px; top: calc(var(--head-bottom) + 8px); display: flex; flex-direction: column; gap: 10px; }
  .bars { display: flex; gap: 4px; }
  .bars i { flex: 1; height: 3px; border-radius: 2px; background: rgba(255, 255, 255, 0.3); transition: background 200ms; }
  .bars i.done, .bars i.now { background: #fff; }
  .who { position: relative; display: flex; align-items: center; gap: 6px; }
  .org { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; text-align: left; color: #fff; }
  .org span { display: flex; flex-direction: column; min-width: 0; }
  .org small { font: 500 12px/1.3 var(--font-text); color: rgba(255, 255, 255, 0.7); }
  .pinned { display: inline-flex; color: rgba(255, 255, 255, 0.7); }
  .ib { position: relative; width: 40px; height: 40px; flex: none; border-radius: 50%; display: grid; place-items: center; color: #fff; background: rgba(255, 255, 255, 0.12); }
  .ib:active { transform: scale(0.92); }
  .txt { position: absolute; left: 18px; right: 18px; bottom: calc(var(--safe-bottom) + 84px); display: flex; flex-direction: column; gap: 10px; pointer-events: none; animation: in 240ms ease-out both; }
  .txt h2 { margin: 0; font: 760 26px/1.12 var(--font-display); letter-spacing: -0.02em; text-wrap: balance; }
  .txt p { margin: 0; max-height: 34vh; overflow-y: auto; pointer-events: auto; white-space: pre-line; font: 450 15.5px/1.45 var(--font-text); color: rgba(255, 255, 255, 0.88); touch-action: pan-y; }
  /* no photo: the words are the story, in the middle of the screen, not a caption over nothing */
  .links { display: flex; flex-wrap: wrap; gap: 8px; pointer-events: auto; }
  .plain .links { justify-content: center; }
  .lk { height: 44px; padding: 0 18px; display: inline-flex; align-items: center; gap: 8px; border-radius: var(--r-full); }
  .txt.plain { top: calc(var(--safe-top) + 120px); bottom: calc(var(--safe-bottom) + 96px); left: 28px; right: 28px; justify-content: center; align-items: center; text-align: center; gap: 14px; }
  .txt.plain h2 { font-size: var(--fs-title); }
  .txt.plain p { font-size: var(--fs-card); }
  .txt.card { left: 12px; right: 12px; padding: 16px 16px 14px; gap: 8px; border-radius: 22px; } /* the app's glass, dark over any photo (base.css .glass) */
  .txt.card h2 { font-size: 21px; }
  .txt.card p { max-height: 30vh; color: rgba(255, 255, 255, 0.92); }
  /* Android: no blur on a full-screen layer over the stacked sheets (after a few posts opened from
     a club's page and closed, the club's sheet under them came back an empty dimmed panel with old tiles showing through:
     the blur re-rasters everything under it and overran the GPU, as the sheets' and the award's did, a4098232, 582802e5) */
  .flat .txt.card { -webkit-backdrop-filter: none; backdrop-filter: none; background-color: var(--glass-solid); }
  .flat .bg.ev .haze { display: none; }
  .acts { position: absolute; left: 14px; right: 14px; bottom: calc(var(--safe-bottom) + 22px); display: flex; gap: 8px; }
  .acts button { height: 44px; padding: 0 14px; display: inline-flex; align-items: center; gap: 7px; border-radius: var(--r-full); background: rgba(255, 255, 255, 0.12); color: #fff; font: 650 14px/1 var(--font-text); }
  .acts button:active { transform: scale(0.95); }
  .tge { font-size: 18px; line-height: 1; }
  .tgv { display: inline-flex; align-items: center; gap: 5px; padding: 0 4px; font: 650 14px/1 var(--font-text); color: rgba(255, 255, 255, 0.75); }
  .acts .tgo { margin-left: auto; background: #fff; color: #0B0D14; }
  @keyframes in { from { opacity: 0; } }
</style>
