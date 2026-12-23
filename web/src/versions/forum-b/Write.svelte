<script lang="ts">
  // A new post is written without leaving the feed: the round "+" opens into the glass field over the dimmed feed, and
  // the post lands on top of the feed in the tap's frame (a stand-in until the server answers; "Not sent" with a way to
  // try again if it never does). Back, or a tap on the dimmed feed, puts the field away; the words stay as a draft.
  import { onMount } from 'svelte';
  import { calm } from '../../ui/fold';
  import { wrapTab } from '../../ui/tabWrap';
  import { api, type ChannelFeedPost } from '../../lib/api';
  import { fw as t } from '../../lib/i18n/forumb';
  import { close, hideChrome, removeOverlay, say, type Overlay } from '../../lib/state/ui.svelte';
  import { keyboard, KB_MS } from '../../lib/state/keyboard.svelte';
  import { refreshChannel, touched, updateChannelPosts } from '../../lib/state/channel.svelte';
  import { unsent } from '../../lib/state/channelActions.svelte';
  import { me } from './shared.svelte';
  import Field, { type Message } from './Field.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  let root: HTMLElement, scrim: HTMLElement, card: HTMLElement;
  let gone = false;
  const EASE = 'cubic-bezier(.32,.72,0,1)';

  onMount(() => {
    const undo = hideChrome();
    scrim.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 220, easing: 'ease-out' });
    card.animate(calm() ? [{ opacity: 0 }, { opacity: 1 }] : [{ transform: 'scale(0.2)', opacity: 0 }, { transform: 'scale(1)', opacity: 1 }], { duration: calm() ? 160 : 380, easing: EASE });
    const wrap = (e: KeyboardEvent) => wrapTab(e, root);
    root.addEventListener('keydown', wrap);
    return undo;
  });
  function leave() {
    if (gone) return;
    gone = true;
    (document.activeElement as HTMLElement | null)?.blur?.();
    scrim.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200, fill: 'forwards' });
    card.animate(calm() ? [{ opacity: 1 }, { opacity: 0 }] : [{ transform: 'scale(1)', opacity: 1 }, { transform: 'scale(0.2)', opacity: 0 }], { duration: calm() ? 140 : 240, easing: 'ease-in', fill: 'forwards' })
      .onfinish = () => removeOverlay(overlay.id);
  }
  $effect(() => { if (overlay.closing) leave(); });

  async function send(m: Message) {
    const stand: ChannelFeedPost = {
      id: -Date.now(), body: m.body, status: 'live', at: Math.floor(Date.now() / 1000), msg: null, anon: m.anon, nick: null, sign: m.anon ? t('forumb.anon') : me().name,
      mine: true, person: m.anon ? null : me(), comments: 0, thread: null, faces: [], reactions: [], hot: false, hearts: 0, hearted: false,
      photos: m.photos.map((p) => p.media), poll: m.poll ? { ...m.poll, closes: null, closed: false, voted: false, total: 0, counts: null } : undefined,
    };
    updateChannelPosts((posts) => [stand, ...posts]);
    close(overlay.id, false);
    const go = async () => {
      delete unsent[stand.id];
      try {
        await api.newChannelPost(m.body, m.anon, m.photos.map((p) => p.id as number), m.help, null, m.poll);
        touched();
        await refreshChannel('new'); // the real card (live, or waiting for a moderator), then the stand-in goes
        updateChannelPosts((posts) => posts.filter((p) => p.id !== stand.id));
      } catch {
        unsent[stand.id] = () => void go();
        say(t('common.error'), 'warning_3d');
      }
    };
    void go();
  }
</script>

<div class="write" role="dialog" aria-modal="true" aria-label={t('forumb.new')} bind:this={root} style:--kb="{keyboard.h}px" style:--up={keyboard.h ? 1 : 0} style:--kb-ms="{KB_MS}ms">
  <button class="scrim" bind:this={scrim} aria-label={t('common.close')} tabindex="-1" onclick={() => close(overlay.id, true)}></button>
  <div class="bar"><div class="card" bind:this={card}><Field mode="post" id={0} onsend={send} autofocus /></div></div>
</div>

<style>
  .write { position: fixed; inset: 0; bottom: auto; height: var(--app-h, 100%); z-index: var(--z-sheet); }
  :global(:root[data-web]) .write { bottom: 0; height: auto; }
  .scrim { position: absolute; inset: 0; width: 100%; padding: 0; border: 0; border-radius: 0; background: var(--scrim); }
  .bar { position: absolute; left: var(--s-2); right: var(--s-2); bottom: max(var(--safe-bottom), 10px);
    transform: translate3d(0, calc(var(--up) * (max(var(--safe-bottom), 10px) - 8px) - var(--kb)), 0); transition: transform var(--kb-ms) var(--ease); }
  /* it grows out of the round "+" it was opened by: the feed's bottom right corner */
  .card { transform-origin: calc(100% - 28px) calc(100% + 40px); }
  @media (min-width: 800px) { .bar { width: min(100% - 32px, 600px); margin-inline: auto; left: 0; right: 0; } }
  @media (prefers-reduced-motion: reduce) { .bar { transition-duration: 1ms; } }
</style>
