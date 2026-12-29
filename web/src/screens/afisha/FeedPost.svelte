<script lang="ts">
  // A club's post as a slide of the Feed: its YouTube or TikTok video (the player of News, NewsVideo) or its picture. The
  // club's name opens the club, the picture opens the whole post, the round button its place on its network.
  import NewsVideo from './NewsVideo.svelte';
  import type { Post } from '../../lib/api';
  import { clip, whole } from '../../lib/embed';
  import { videoLinks } from '../../lib/social';
  import { sourceName } from '../../lib/posts';
  import { focusPos } from '../../lib/photo';
  import { sheets } from '../../lib/state/sheets';
  import { openLink } from '../../lib/tg';
  import { ago } from '../../lib/time';
  import { t } from '../../lib/i18n/index.svelte';
  import OrgTag from '../../ui/OrgTag.svelte';
  import SocialIcon from '../../ui/SocialIcon.svelte';

  let { p, near, on, failed, onplay, onfail }: { p: Post;
    /** on screen or a swipe or two away: farther slides hold no picture (an old iPhone's memory) */
    near: boolean; on: boolean; failed: boolean; onplay: () => void; onfail: () => void } = $props();
  const vid = $derived(clip(p));
  const link = $derived(p.tg ? { url: p.tg.url, kind: 'telegram' as const, label: 'Telegram' } : videoLinks(p.body)[0]);
  let foot = $state(0); // the words' height: the player stands above them
</script>

<div class="fp" class:on style:--foot="{foot}px">
  {#if vid}<NewsVideo full title={p.title} label={vid.label} photo={near ? p.photo : null} player={vid.player} {on} {onplay} {onfail} />
  {:else if p.photo && near}<button class="pic" aria-label={p.title} onclick={() => sheets.stories([{ org: p.org, items: [{ post: p }], unread: false, cast: false }], 0)}>
    <img draggable="false" src={p.photo.url} alt="" decoding="async" class:whole={whole(p.photo)} style:object-position={focusPos(p.photo)} /></button>{/if}
  <div class="shade"></div>
  <div class="foot" bind:clientHeight={foot}>
    <div class="words">
      <button class="org" onclick={() => sheets.club(p.org.id)}><OrgTag org={p.org} /></button>
      <h2>{p.title}</h2>
      <p role={failed ? 'alert' : undefined}>{#if failed}{t('feed.noPlay')}{:else}{ago(p.createdAt)}{sourceName(p) ? ' · ' + sourceName(p) : ''}{/if}</p>
    </div>
    {#if link}<button class="out" class:lit={failed} aria-label={link.label} onclick={() => openLink(link.url)}><SocialIcon kind={link.kind} size={22} /></button>{/if}
  </div>
</div>

<style>
  .fp { position: absolute; inset: 0; }
  .fp.on { background: var(--media); }
  .pic { position: absolute; inset: 0; width: 100%; }
  .pic:active { transform: none; opacity: 1; }
  img { width: 100%; height: 100%; object-fit: cover; }
  img.whole { height: calc(100% - var(--foot)); margin-bottom: var(--foot); object-fit: contain; } /* over the words, not under them */
  .shade { position: absolute; inset: auto 0 0; height: calc(var(--foot) * 2); background: var(--media-scrim); pointer-events: none; }
  .on .shade { display: none; } /* the player is above the words, nothing under them */

  /* a tap on the words is the slide's; only the club and the round button are their own */
  .foot { position: absolute; inset: auto 0 0; display: flex; align-items: flex-end; gap: var(--s-4); padding: var(--s-2) 12px calc(var(--safe-bottom) + 24px) var(--gutter); pointer-events: none; }
  .foot button { pointer-events: auto; }
  .words { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: var(--s-1); }
  .org { align-self: flex-start; display: flex; align-items: center; max-width: 100%; min-height: var(--ctl-m); }
  h2 { font: var(--type-heading); text-wrap: balance; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; }
  p { font: var(--type-body); opacity: 0.86; }
  .out { flex: none; width: 48px; height: 48px; border-radius: 50%; display: grid; place-items: center; color: var(--on-accent); background: var(--media-pill); box-shadow: inset 0 0 0 1px var(--media-line); }
  .out.lit { color: var(--ink); background: var(--on-accent); }
</style>
