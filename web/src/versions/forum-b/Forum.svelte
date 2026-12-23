<script lang="ts">
  // The Forum's second look, for the owner to compare (the address ?forum=b, kept for the session; lib/state/tabs.svelte.ts
  // picks the chunk). One column of posts under thin lines and nothing else: no filters, no rows of other things. The
  // idea: the Forum has no windows. A post rises out of its own row to become the screen (Thread), and every word is
  // written in one glass field with my face on it (Field): a tap on the face flips it to a mask.
  // Also here: a line where I stopped reading last time; the feed pages by itself near its end.
  // The data, its paging, reactions, polls and live news are the app's own (lib/state/channel*.ts).
  import { untrack } from 'svelte';
  import Plus from '@lucide/svelte/icons/plus';
  import { fitTitle, largeTitle } from '../../ui/title';
  import { api, type ChannelFeedPost } from '../../lib/api';
  import { fw as t } from '../../lib/i18n/forumb';
  import { open, ui } from '../../lib/state/ui.svelte';
  import { channel, markChannelSeen, pages, refreshChannel } from '../../lib/state/channel.svelte';
  import { loadOlder } from '../../lib/state/channelActions.svelte';
  import Post from './Post.svelte';
  import Thread from './Thread.svelte';
  import Write from './Write.svelte';

  let page: HTMLElement, kb: HTMLInputElement;
  channel.tag = null; // the whole feed, always: this look has no filters
  const feed = $derived(pages.new.posts);
  const shown = $derived(ui.tab === 'forum');

  // fresh each time the tab comes into view (between, the live wire keeps it)
  $effect(() => { if (shown) untrack(() => void refreshChannel('new')); });

  // where I stopped last time: taken once, before this visit moves the mark; the line stands above the first post I had seen
  let seen = $state<number | null>(null);
  $effect(() => { if (shown && seen === null && channel.visit) seen = channel.visit.seen; });
  $effect(() => {
    if (!shown || seen === null) return;
    const top = Math.max(0, ...(feed ?? []).map((p) => p.msg ?? 0));
    if (top) void markChannelSeen(top);
  });
  const readFrom = $derived.by(() => {
    if (!seen || !feed) return null;
    const i = feed.findIndex((p) => p.msg != null && p.msg <= seen!);
    return i > 0 && feed.slice(0, i).some((p) => p.msg != null && !p.mine) ? feed[i].id : null;
  });

  const thread = (post: ChannelFeedPost, from: HTMLElement | null) => open(Thread, { post, from }, undefined, `forum-b:${post.id}`);
  // a post asked for from outside (a shared link, the Afisha's card, the search): its screen, out of its row if it is here
  $effect(() => {
    const id = channel.focus;
    if (!shown || id == null) return;
    untrack(() => {
      channel.focus = null;
      const post = feed?.find((p) => p.id === id);
      if (post) thread(post, page.querySelector<HTMLElement>(`[data-post="${id}"] article`));
      else void api.channelPost(id).then((p) => thread(p, null), () => {});
    });
  });

  // the next page comes by itself as the end nears
  let paging = false;
  const near = (node: HTMLElement) => {
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting || paging) return;
      paging = true;
      void loadOlder().catch(() => {}).finally(() => { paging = false; io.unobserve(node); io.observe(node); });
    }, { root: page, rootMargin: '600px' });
    io.observe(node);
    return () => io.disconnect();
  };

  // the round "+" floats over the feed beside the tab bar: it lives next to the bar, outside the tab's own edge fade
  const beside = (node: HTMLElement) => { page.closest('.tab')?.parentElement?.append(node); return () => node.remove(); };
  function write() {
    kb.focus({ preventScroll: true }); // inside the tap: a phone opens its keyboard only for a field focused by the finger; the real field takes it over
    open(Write, {}, undefined, 'forum-b:new');
  }
</script>

<div class="page scroll" bind:this={page}>
  <h1 class="ttl" use:fitTitle use:largeTitle={'forum'}>{t('tab.forum')}</h1>
  {#if !feed}
    {#each { length: 5 } as _, i (i)}
      <div class="sk" aria-hidden="true"><span class="dot"></span><span class="lines"><i></i><i></i><i></i></span></div>
    {/each}
  {:else if !feed.length}
    <div class="empty"><h2>{t('forumb.empty')}</h2><p>{t('forumb.emptyText')}</p></div>
  {:else}
    {#each feed as p (p.id)}
      {#if p.id === readFrom}<p class="read"><span>{t('forumb.read')}</span></p>{/if}
      <div data-post={p.id}><Post post={p} onopen={p.id > 0 ? (row) => thread(p, row) : undefined} /></div>
    {/each}
    {#if channel.more}<div class="more" {@attach near}><span class="spin"></span></div>{/if}
  {/if}
  <input class="kb" bind:this={kb} tabindex="-1" aria-hidden="true" />
</div>
<button class="fab glass glass-pill" class:off={!shown || ui.gate} aria-label={t('forumb.new')} {@attach beside} onclick={write}><Plus size={26} strokeWidth={2.2} /></button>

<style>
  .page { height: 100%; padding-top: var(--page-top); }
  .ttl { margin: 8px var(--gutter) 6px; padding: 0 4px; font: 700 var(--fs-title)/1.05 var(--font-display); letter-spacing: -0.04em; overflow-wrap: break-word; }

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
  .spin { width: 20px; height: 20px; border-radius: var(--r-full); border: 2px solid var(--fill-2); border-top-color: var(--text-2); animation: spin 0.8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .kb { position: absolute; width: 1px; height: 1px; padding: 0; border: 0; opacity: 0; pointer-events: none; }

  /* the round "+": glass, the tab bar's own, above its right end */
  /* in the middle above the bar: the corners belong to the menu button, which the student moves along either edge */
  .fab { position: absolute; left: calc(50% - 28px); bottom: calc(var(--nav-bottom) + var(--nav-h) + var(--s-3)); z-index: var(--z-nav); width: 56px; height: 56px;
    display: grid; place-items: center; padding: 0; border: 0; border-radius: var(--r-full); color: var(--text);
    transition: transform var(--t-base) var(--ease-bounce), opacity var(--t-fast), visibility 0s; }
  .fab:active { transform: scale(0.92); }
  .fab.off, :global(html[data-sheet]) .fab { opacity: 0; visibility: hidden; transform: scale(0.6); pointer-events: none; transition: transform var(--t-base) var(--ease-in), opacity var(--t-base), visibility 0s var(--t-base); }
  @media (min-width: 800px) { .fab { left: auto; right: max(var(--gutter), calc(50% - 284px)); bottom: var(--s-6); } }
  @media (prefers-reduced-motion: reduce) { .sk, .spin { animation: none; } }
</style>
