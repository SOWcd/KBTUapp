<script lang="ts">
  // A post as the whole screen. It is not a window over the feed: the post rises out of its own row to the top (the
  // rest of the feed fades away under it), its answers come in below, the field waits at the screen's end; Back lets it
  // fall into its row again. Only the post's place and two opacities move: transform and opacity, nothing is laid out.
  // An answer is one tap from being answered itself: the field then says whom.
  import { onMount, tick } from 'svelte';
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import Copy from '@lucide/svelte/icons/copy';
  import Flag from '@lucide/svelte/icons/flag';
  import Reply from '@lucide/svelte/icons/reply';
  import Trash2 from '@lucide/svelte/icons/trash-2';
  import Linked from '../../ui/Linked.svelte';
  import { menu, type MenuItem } from '../../ui/menu';
  import { calm } from '../../ui/fold';
  import { wrapTab } from '../../ui/tabWrap';
  import { api, type ChannelComment, type ChannelFeedPost, type Media } from '../../lib/api';
  import { fw as t } from '../../lib/i18n/forumb';
  import { ago } from '../../lib/time';
  import { close, hideChrome, removeOverlay, say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { keyboard, KB_MS } from '../../lib/state/keyboard.svelte';
  import { pages } from '../../lib/state/channel.svelte';
  import { hear } from '../../lib/state/wire';
  import { me, nameOf, privatePhoto, showPhotos, threads } from './shared.svelte';
  import Field, { type Message } from './Field.svelte';
  import Post from './Post.svelte';
  import Who from './Who.svelte';

  let { overlay, post: first, from = null }: { overlay: Overlay; post: ChannelFeedPost; from?: HTMLElement | null } = $props();

  // the feed's own card while it holds one (live news lands on it), else the one this screen was opened with
  const post = $derived(pages.new.posts?.find((p) => p.id === first.id) ?? first);
  const id = $derived(first.id);
  let sending = $state<ChannelComment[]>([]);
  const list = $derived(threads[id] ? [...threads[id], ...sending] : sending.length ? sending : null);
  let to = $state<ChannelComment | null>(null);
  const failed = () => say(t('common.error'), 'warning_3d');

  let root: HTMLElement, bg: HTMLElement, sc: HTMLElement, head: HTMLElement, rest: HTMLElement, bar: HTMLElement;
  let field: Field;
  let gone = false;
  const EASE = 'cubic-bezier(.32,.72,0,1)';
  /** how far the post's row in the feed is from the post here; null: no row to rise from or fall into */
  const gap = () => (from?.isConnected ? from.getBoundingClientRect().top - head.getBoundingClientRect().top : null);

  async function load() {
    try { threads[id] = await api.channelThread(id); } catch { threads[id] ??= []; }
  }

  onMount(() => {
    const undo = hideChrome();
    const dy = gap();
    if (calm() || dy == null) root.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 160 });
    else {
      from!.style.visibility = 'hidden'; // the row itself is what moves: no second copy left behind
      bg.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 260, easing: 'ease-out' });
      sc.animate([{ transform: `translate3d(0,${dy}px,0)` }, { transform: 'translate3d(0,0,0)' }], { duration: 440, easing: EASE });
      rest.animate([{ opacity: 0 }, { opacity: 0, offset: 0.4 }, { opacity: 1 }], { duration: 440 });
      bar.animate([{ transform: 'translate3d(0,140%,0)' }, { transform: 'translate3d(0,0,0)' }], { duration: 440, easing: EASE });
    }
    void load();
    const deaf = hear((news) => { if (news.reset || news.topics?.fc?.includes(id)) void load(); });
    const wrap = (e: KeyboardEvent) => wrapTab(e, root);
    root.addEventListener('keydown', wrap);
    root.focus({ preventScroll: true });
    return () => { undo(); deaf(); if (from) from.style.visibility = ''; };
  });

  function leave() {
    if (gone) return;
    gone = true;
    (document.activeElement as HTMLElement | null)?.blur?.();
    const dy = gap();
    let last: Animation;
    if (calm() || dy == null || Math.abs(dy) > innerHeight) last = root.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 160, fill: 'forwards' });
    else {
      bg.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 300, easing: 'ease-in', fill: 'forwards' });
      rest.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 120, fill: 'forwards' });
      bar.animate([{ transform: 'translate3d(0,0,0)' }, { transform: 'translate3d(0,140%,0)' }], { duration: 300, easing: 'ease-in', fill: 'forwards' });
      last = sc.animate([{ transform: 'translate3d(0,0,0)' }, { transform: `translate3d(0,${dy}px,0)` }], { duration: 320, easing: EASE, fill: 'forwards' });
    }
    last.onfinish = () => removeOverlay(overlay.id);
  }
  $effect(() => { if (overlay.closing) leave(); });

  async function send(m: Message) {
    const target = to, now = Math.floor(Date.now() / 1000);
    const mine: ChannelComment = {
      id: -Date.now(), body: m.body, at: now, state: 'checking', mine: true, anon: m.anon, nick: null, name: m.anon ? null : me().name,
      person: m.anon ? null : me(), tg: false, photos: m.photos.map((p) => p.media),
      to: target ? { id: target.id, tg: target.tg, body: target.body, mine: target.mine, anon: target.anon, nick: target.nick, name: target.name } : null,
    };
    sending.push(mine);
    to = null;
    void tick().then(() => sc.scrollTo({ top: sc.scrollHeight, behavior: calm() ? 'auto' : 'smooth' }));
    try {
      await api.newChannelComment(id, m.body, m.anon, target ? { id: target.id, tg: target.tg } : undefined, m.photos.length ? m.photos.map((p) => String(p.id)) : undefined);
      await load();
    } catch (e) { failed(); throw e; }
    finally { sending = sending.filter((c) => c.id !== mine.id); }
  }

  function answer(c: ChannelComment) { if (c.id > 0 && !c.private) { to = c; field.focus(); } }
  async function remove(c: ChannelComment) {
    if (!await sheets.ask({ title: t('forumb.delete') + '?', ok: t('forumb.delete'), cancel: t('common.cancel'), danger: true })) return;
    threads[id] = (threads[id] ?? []).filter((x) => x !== c && !(x.id === c.id && x.tg === c.tg));
    if (to?.id === c.id) to = null;
    try { await api.deleteChannelComment(id, c); } catch { failed(); void load(); }
  }
  function more(e: MouseEvent, c: ChannelComment) {
    const items: MenuItem[] = [];
    if (!c.private) items.push({ label: t('forumb.reply'), icon: Reply, onselect: () => answer(c) });
    items.push({ label: t('forumb.copy'), icon: Copy, onselect: () => void navigator.clipboard?.writeText(c.body).catch(() => {}) });
    if (c.mine) items.push({ label: t('forumb.delete'), icon: Trash2, destructive: true, onselect: () => void remove(c) });
    else items.push({ label: t('forumb.report'), icon: Flag, onselect: () => void api.reportChannelComment(id, c).then(() => say(t('forumb.reported')), failed) });
    menu(e.currentTarget as Element, items, 'end');
  }
  async function photos(c: ChannelComment, i: number, el: Element) {
    const all: Media[] = await Promise.all((c.photos ?? []).map(async (m) => ({ ...m, url: await privatePhoto(m.url), thumb: await privatePhoto(m.thumb) })));
    showPhotos(all, i, el);
  }
  const status = (c: ChannelComment) => (!c.mine || c.state === 'sent' ? '' : c.state === 'removed' || c.state === 'missing' ? t('forumb.hidden') : c.id < 0 ? '' : t('forumb.checking'));
  const quoted = (c: ChannelComment) => (c.to && !('gone' in c.to) ? nameOf({ ...c.to, person: null }) : '');
</script>

<div class="thread" role="region" aria-label={t('forumb.post')} tabindex="-1" bind:this={root} style:--kb="{keyboard.h}px" style:--up={keyboard.h ? 1 : 0} style:--kb-ms="{KB_MS}ms">
  <div class="bg" bind:this={bg}></div>
  <div class="sc scroll" bind:this={sc}>
    <div class="edge" aria-hidden="true"></div>
    <div bind:this={head}><Post {post} full onanswer={() => field.focus()} ongone={() => close(overlay.id, false)} /></div>
    <div class="rest" bind:this={rest}>
      {#if !list}
        {#each { length: Math.min(4, Math.max(1, post.comments)) } as _, i (i)}
          <div class="row sk" aria-hidden="true"><span class="dot"></span><span class="lines"><i></i><i></i></span></div>
        {/each}
      {:else if !list.length}
        <p class="none">{t('forumb.noAnswers')}</p>
      {:else}
        {#each list as c (`${c.tg ? 't' : c.private ? 'p' : 'a'}${c.id}`)}
          <article class="row" class:pending={c.id < 0} class:picked={to === c}>
            {#if c.id > 0 && !c.private}<button class="open" aria-label="{t('forumb.reply')}: {nameOf(c)}" onclick={() => answer(c)}></button>{/if}
            <div class="face"><Who person={c.person} name={c.anon ? '' : c.name ?? ''} size={28} /></div>
            <div class="main">
              <header>
                <span class="name">{nameOf(c)}</span>
                <span class="when">{ago(c.at)}</span>
                {#if c.id > 0}<button class="dots" aria-label={t('common.more')} aria-haspopup="menu" onclick={(e) => more(e, c)}><Ellipsis size={16} /></button>{/if}
              </header>
              {#if c.private}<p class="mark">{t('forumb.private')}</p>{/if}
              {#if quoted(c)}<p class="mark">↳ {quoted(c)}</p>{/if}
              {#if c.body}<div class="body"><Linked text={c.body} /></div>{/if}
              {#if c.photos?.length}
                <div class="shots">
                  {#each c.photos as m, i (m.url)}
                    <button class="shot" aria-label={t('forumb.photo')} onclick={(e) => photos(c, i, e.currentTarget)}>
                      {#await privatePhoto(m.thumb) then src}<img {src} alt="" loading="lazy" decoding="async" />{:catch}{/await}
                    </button>
                  {/each}
                </div>
              {/if}
              {#if status(c)}<p class="mark">{status(c)}</p>{/if}
            </div>
          </article>
        {/each}
      {/if}
    </div>
  </div>
  <div class="bar" bind:this={bar}>
    <Field bind:this={field} mode="answer" {id} to={to ? { name: nameOf(to), body: to.body } : null} onclearto={() => (to = null)} onsend={send} />
  </div>
</div>

<style>
  .thread { position: fixed; inset: 0; bottom: auto; height: var(--app-h, 100%); z-index: var(--z-sheet); overflow: hidden; }
  :global(:root[data-web]) .thread { bottom: 0; height: auto; }
  .thread:focus { outline: none; }
  .bg { position: absolute; inset: 0; background: var(--bg); }
  .sc { position: absolute; inset: 0; padding: var(--page-top) 0 calc(var(--safe-bottom) + 96px + var(--kb)); }
  /* the scroll edge: the words fade out under the capsule instead of running into it (a strip of the ground, no mask
     on the scroller) */
  .edge { position: sticky; top: calc(-1 * var(--page-top)); z-index: var(--z-sticky); height: var(--page-top); margin-top: calc(-1 * var(--page-top)); background: var(--bg);
    pointer-events: none; -webkit-mask-image: linear-gradient(black var(--edge-from), transparent var(--edge-to)); mask-image: linear-gradient(black var(--edge-from), transparent var(--edge-to)); }
  .rest { border-top: 0.5px solid var(--separator); margin-top: var(--s-1); padding-top: var(--s-2); }

  .row { position: relative; display: flex; gap: var(--s-3); padding: var(--s-3) var(--gutter); transition: opacity var(--t-base); }
  .row.pending { opacity: 0.55; }
  .row.picked::before { content: ''; position: absolute; inset: 2px var(--s-2); border-radius: var(--r-m); background: var(--fill); }
  .open { position: absolute; inset: 0; background: none; border: 0; padding: 0; border-radius: 0; }
  .face { position: relative; flex: none; width: 36px; display: flex; justify-content: center; pointer-events: none; }
  .main { position: relative; flex: 1; min-width: 0; pointer-events: none; }
  .face :global(button), .main :global(:is(button, a)) { pointer-events: auto; }
  header { display: flex; align-items: baseline; gap: var(--s-2); }
  .name { font: 600 var(--fs-body)/1.3 var(--font-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .when { flex: none; font: var(--type-sub); color: var(--text-3); font-variant-numeric: tabular-nums; }
  .dots { position: relative; flex: none; align-self: center; margin-left: auto; width: 28px; height: 20px; display: grid; place-items: center; background: none; border: 0; padding: 0; color: var(--text-3); }
  .dots::after { content: ''; position: absolute; inset: -12px -8px; }
  .body { margin-top: 1px; font: 450 var(--fs-body)/1.42 var(--font-text); white-space: pre-wrap; overflow-wrap: anywhere; }
  .mark { margin: 1px 0 0; font: var(--type-sub); color: var(--text-3); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .shots { display: flex; gap: var(--s-2); margin-top: var(--s-2); flex-wrap: wrap; }
  .shot { width: 120px; height: 120px; padding: 0; border: 0; border-radius: var(--r-s); overflow: hidden; background: var(--fill); }
  .shot img { display: block; width: 100%; height: 100%; object-fit: cover; }
  .none { margin: var(--s-10) 0; text-align: center; font: var(--type-body); color: var(--text-3); }

  .sk .dot { flex: none; width: 28px; height: 28px; margin: 0 4px; border-radius: var(--r-full); background: var(--fill); }
  .lines { flex: 1; display: grid; gap: var(--s-2); padding-top: 4px; }
  .lines i { height: 10px; border-radius: var(--r-full); background: var(--fill); }
  .lines i:first-child { width: 34%; }
  .lines i:last-child { width: 78%; }
  .sk { animation: sk 1.6s ease-in-out infinite; }
  @keyframes sk { 50% { opacity: 0.45; } }

  /* the field: at the screen's end, and above the keyboard while it is up (it rides with it: transform only) */
  .bar { position: absolute; left: var(--s-2); right: var(--s-2); bottom: max(var(--safe-bottom), 10px);
    transform: translate3d(0, calc(var(--up) * (max(var(--safe-bottom), 10px) - 8px) - var(--kb)), 0); transition: transform var(--kb-ms) var(--ease); }
  @media (min-width: 800px) { .sc, .bar { width: min(100% - 32px, 600px); margin-inline: auto; left: 0; right: 0; } }
  @media (prefers-reduced-motion: reduce) { .sk { animation: none; } .bar { transition-duration: 1ms; } }
</style>
