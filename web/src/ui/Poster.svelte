<script lang="ts">
  // Event or club picture: the uploaded photo, or a video's poster, or a 3D emoji on the organizer's colour. `play` (the
  // event sheet's header) with a video: the video plays over its poster, muted, with a sound button
  // (with less motion asked for, only after a tap on Play).
  import Emoji from './Emoji.svelte';
  import { coverFor, focusPos } from '../lib/photo';
  import type { CoverFormat } from '../lib/api/types';
  import { t } from '../lib/i18n/index.svelte';
  import Volume2 from '@lucide/svelte/icons/volume-2';
  import VolumeX from '@lucide/svelte/icons/volume-x';
  import Play from '@lucide/svelte/icons/play';
  import Pause from '@lucide/svelte/icons/pause';
  import { lessMotion } from './fold';
  type Pic = { url: string; thumb: string; focus?: [number, number] | null; formats?: Partial<Record<CoverFormat, Partial<Pic>>> };
  type P = { cover: Pic | null; video?: { url: string | null; poster: Pic | null } | null; emoji: string | null; color: string | null; tint?: string };
  // fmt: which of an event cover's formats this is (its own crop or photo, lib/photo coverFor): a big one is the card, a small one a list's thumbnail
  let { item, size = 64, radius = 14, big = false, dim = false, play = false, fmt = big ? 'card' : 'list' }:
    { item: P; size?: number; radius?: number; big?: boolean; dim?: boolean; play?: boolean; fmt?: CoverFormat } = $props();
  const pic = $derived(coverFor(item.cover, fmt) ?? item.video?.poster ?? null);
  const clip = $derived(play && !dim ? item.video?.url : null);
  let sound = $state(false);
  const asks = lessMotion();
  let on = $state(!asks);
</script>

<div class="poster" class:dim style="width:{big ? '100%' : size + 'px'};height:{big ? '100%' : size + 'px'};border-radius:{radius}px;--c:{item.color ?? item.tint ?? '#3B6BFF'}">
  {#if pic}
    <!-- the big cover over the thumb the lists already loaded: the header is never empty while it comes -->
    {#if big}<img draggable="false" src={pic.thumb} alt="" decoding="async" style:object-position={focusPos(pic)} />{/if}
    <img draggable="false" src={big ? pic.url : pic.thumb} alt="" decoding="async" loading="lazy" style:object-position={focusPos(pic)} />
  {:else}
    <Emoji name={item.emoji ?? 'sparkles_3d'} size={big ? 120 : Math.round(size * 0.56)} />
  {/if}
  {#if clip && asks}
    <button class="snd play" onclick={(ev) => { ev.stopPropagation(); on = !on; }} aria-label={t('video.play')} aria-pressed={on}>
      {#if on}<Pause size={18} />{:else}<Play size={18} />{/if}</button>
  {/if}
  {#if clip && on}
    <video src={clip} poster={item.video?.poster?.url} autoplay muted={!sound} loop playsinline></video>
    <button class="snd" onclick={(ev) => { ev.stopPropagation(); sound = !sound; }} aria-label={t('feed.sound')} aria-pressed={sound}>
      {#if sound}<Volume2 size={18} />{:else}<VolumeX size={18} />{/if}</button>
  {/if}
</div>

<style>
  .poster {
    position: relative; flex: none; overflow: hidden; display: flex; align-items: center; justify-content: center;
    background: radial-gradient(120% 90% at 30% 15%, rgba(255, 255, 255, 0.28), transparent 55%), var(--c);
  }
  .poster img, .poster video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .snd { position: absolute; right: 12px; bottom: 12px; width: 36px; height: 36px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
    background: rgba(20, 22, 32, 0.5); color: #fff; box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.16); }
  .play { right: 56px; z-index: 1; } /* beside the sound, over the video */
  .dim { filter: grayscale(1); opacity: 0.6; }
</style>
