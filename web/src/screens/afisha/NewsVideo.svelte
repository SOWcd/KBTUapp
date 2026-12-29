<script lang="ts">
  // A club's YouTube or TikTok video in News and in the Feed (`full`), played in its place. Before the tap only our own
  // copy of its cover is on screen: nothing is asked of YouTube or TikTok, so neither learns who scrolled past. The tap loads the network's
  // player over the cover and starts it (the tap is the user's play, so with sound; nothing ever plays by itself). A
  // player that hasn't loaded in WAIT gives the cover back (onfail); the network's button under the post opens the
  // video outside, as before.
  import Play from '@lucide/svelte/icons/play';
  import SocialIcon from '../../ui/SocialIcon.svelte';
  import type { Post } from '../../lib/api';
  import type { Player } from '../../lib/embed';
  import { focusPos, whole } from '../../lib/photo';
  import { t } from '../../lib/i18n/index.svelte';

  let { title, label, photo, player, on, full = false, onplay, onfail }: { title: string; label: string; photo: Post['photo']; player: Player;
    /** this one is the feed's playing video (one at a time: starting another takes this one's player away) */
    on: boolean;
    /** it fills its slide; the player stands above the slide's words (--foot), where a swipe still moves the Feed */
    full?: boolean; onplay: () => void; onfail: () => void } = $props();
  const WAIT = 12000; // ms for the player's page on a slow network before the cover and the link are all there is
  let ready = $state(false);
  $effect(() => {
    if (!on) { ready = false; return; }
    const timer = setTimeout(() => { if (!ready) onfail(); }, WAIT);
    return () => clearTimeout(timer);
  });
</script>

<div class="nv" class:tall={player.tall} class:on class:full class:ready={on && ready}>
  {#if photo}<img draggable="false" src={photo.url} alt="" loading="lazy" decoding="async" style:object-position={focusPos(photo)} class:whole={full && whole(photo)} />{/if}
  {#if on}
    <!-- the referrer is our origin alone: YouTube's player refuses a page that sends none -->
    <iframe class:ready src={player.src} {title} onload={() => (ready = true)} allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
      referrerpolicy="strict-origin" sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-presentation"></iframe>
    {#if !ready}<span class="wait" aria-busy="true"></span>{/if}
  {:else}
    <button class="go" aria-label="{t('tg.video')}: {title}" onclick={onplay}>
      <span class="disc"><Play size={24} fill="currentColor" /></span>
      {#if !full}<span class="net chip"><SocialIcon kind={player.kind} size={14} />{label}</span>{/if}
    </button>
  {/if}
</div>

<style>
  /* the frame: the cover's shape at rest, the video's own once it plays (an upright one stops at most of the screen) */
  .nv { position: relative; overflow: hidden; width: 100%; aspect-ratio: 16 / 10; border-radius: var(--r-m); background: var(--surface-2); }
  .nv.on { aspect-ratio: 16 / 9; background: var(--media); }
  .nv.on.tall { aspect-ratio: 9 / 16; max-height: 70vh; }
  /* it keeps its place and its picture through the tap, only the player comes */
  .nv.full, .nv.full.on { position: absolute; inset: 0; width: auto; aspect-ratio: auto; max-height: none; border-radius: 0; background: none; }
  img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  img.whole { object-fit: contain; }
  /* the player comes over the cover once its page is in: no white flash, no empty box on a slow network */
  iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; opacity: 0; color-scheme: normal; }
  iframe.ready { opacity: 1; transition: opacity 200ms ease-out; }
  .on img { opacity: 0.45; }
  .full.ready img { opacity: 0; }
  .full iframe, .full img.whole { bottom: auto; height: calc(100% - var(--foot)); }
  .wait { position: absolute; inset: 0; margin: auto; width: 28px; height: 28px; border-radius: 50%; border: 2.5px solid var(--media-line); border-top-color: white; animation: turn 0.8s linear infinite; }

  .go { position: absolute; inset: 0; display: grid; place-items: center; width: 100%; color: white; text-align: left; }
  .full .go { padding-bottom: var(--foot); }
  .full .wait { bottom: var(--foot); }
  .go:focus-visible { outline: 2px solid white; outline-offset: -4px; border-radius: inherit; }
  /* a solid dark disc (no blur: the feed scrolls under it), the network named in the corner */
  .disc { display: grid; place-items: center; width: 56px; height: 56px; padding-left: 3px; border-radius: 50%; background: var(--media-pill); box-shadow: inset 0 0 0 1px var(--media-line);
    transition: transform 120ms ease-out; }
  .go:active .disc { transform: scale(0.94); }
  .net { display: inline-flex; align-items: center; gap: 5px; font: var(--type-cap); color: white; }
  .chip { position: absolute; left: 10px; bottom: 10px; height: 24px; padding: 0 9px 0 7px; border-radius: var(--r-full); background: var(--media-pill); }
  @keyframes turn { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .disc, iframe.ready { transition: none; } }
</style>
