<script lang="ts" generics="F extends EventMediaForm">
  import X from '@lucide/svelte/icons/x';
  import ImagePlus from '@lucide/svelte/icons/image-plus';
  import Clapperboard from '@lucide/svelte/icons/clapperboard';
  import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
  import ImageIcon from '@lucide/svelte/icons/image';
  import type { CoverFormat, Media } from '../../lib/api';
  import { coverFor } from '../../lib/photo';
  import { sw } from '../../lib/i18n/staff';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Poster from '../../ui/Poster.svelte';
  import LookPick from '../../ui/LookPick.svelte';
  import CoverCrop from './CoverCrop.svelte';
  import { COLORS, FORMATS, FMT_NAME, SLIDES, type EventMedia, type EventMediaForm } from './eventMedia.svelte';

  // Only input references belong to this page; form changes bind back to the editor.
  let { f = $bindable(), media, page, open }: {
    f: F; media: EventMedia; page: 'cover' | 'video' | CoverFormat;
    open: (page: `cover.${CoverFormat}`) => void;
  } = $props();
  let photoIn = $state<HTMLInputElement>(), ownIn = $state<HTMLInputElement>();
  const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;
</script>

{#snippet tintPhoto()}<button class="tp" class:on={f.color === media.photoColor} style="--c:{media.photoColor}" onclick={() => (f.color = media.photoColor!)} aria-label={sw('ed.tintPhoto')}><ImageIcon size={15} strokeWidth={2.4} /></button>{/snippet}

{#if page === 'cover'}
  <!-- one photo, three formats: each as it will look, each a tap from its own crop or its own photo -->
  <div class="fmts">
    {#each FORMATS as k (k)}
      <button class="fm f-{k}" onclick={() => (f.cover ? open(`cover.${k}`) : photoIn?.click())}>
        <span class="fr"><Poster item={media.art} big radius={0} fmt={k} /></span>
        <b>{sw(FMT_NAME[k])}</b>
        <i class:set={!!media.fmtTag(k)}>{media.fmtTag(k) || ' '}</i>
      </button>
    {/each}
  </div>
  <p class="hint">{sw(f.cover ? 'ed.fmtTip' : 'ed.coverTip')}</p>
  <div class="btns">
    <Button kind="tinted" full loading={media.uploading === 'cover'} onclick={() => photoIn?.click()}>{#snippet icon()}<ImagePlus size={18} />{/snippet}{f.cover ? sw('ed.photoChange') : sw('ed.photo')}</Button>
    {#if f.cover}<Button kind="gray" onclick={media.dropPhoto}>{#snippet icon()}<X size={16} />{/snippet}{sw('ed.photoRemove')}</Button>{/if}
  </div>
  {#if f.cover}
    <div class="slides">
      {#each f.slides as p, k (p.id)}
        <!-- engine: IconButton xs, a remove mark on a thumbnail -->
        <span class="sl"><img draggable="false" src={p.thumb} alt="" /><button class="rmx" onclick={() => (f.slides = f.slides.filter((_, n) => n !== k))} aria-label={sw('ed.photoRemove')}><X size={14} strokeWidth={2.6} /></button></span>
      {/each}
      {#each { length: media.slidesUp } as _, k (k)}<span class="sl wait"></span>{/each}
      {#if f.slides.length + media.slidesUp < SLIDES}
        <label class="sl add" aria-label={sw('ed.slidesAdd')}><ImagePlus size={20} /><input type="file" accept="image/*" multiple aria-label={sw('ed.slidesAdd')} onchange={media.pickSlides} disabled={media.slidesUp > 0} /></label>
      {/if}
    </div>
    <p class="hint">{sw('ed.slidesHint')}</p>
    <LookPick bind:color={f.color} colors={COLORS} lead={media.photoColor ? tintPhoto : undefined} />
    <p class="hint">{sw('ed.tint')}</p>
  {:else}
    <LookPick bind:emoji={f.emoji} bind:color={f.color} colors={COLORS} />
  {/if}

{:else if page !== 'video' && f.cover}
  <!-- one format at its real shape: drag the photo, or give this format a photo of its own -->
  {@const k = page}
  <CoverCrop photo={coverFor(media.art.cover, k) as Media} fmt={k} onpick={(p) => media.setCrop(k, p)} />
  <Group>
    <Row icon={ImagePlus} title={sw(media.uploading === k ? 'ed.docUp' : 'ed.fmtOwn')} accessory="chevron" onclick={() => ownIn?.click()} />
    {#if f.formats[k]}<Row icon={RotateCcw} title={sw('ed.fmtReset')} onclick={() => media.resetFormat(k)} />{/if}
  </Group>
  <input bind:this={ownIn} type="file" accept="image/*" onchange={(ev) => media.pickOwn(ev, k)} hidden />

{:else if page === 'video'}
  <!-- two real tiles shaped like their videos -->
  <div class="vslots">
    {#each ['tall', 'wide'] as const as slot (slot)}
      {@const x = media.vids[slot]}
      <div class="vslot {slot}">
        {#if x}
          <span class="vframe">{#if x.poster}<img draggable="false" src={x.poster.thumb} alt="" />{:else}<Clapperboard size={22} />{/if}
            <!-- engine: IconButton xs over a picture -->
            <button class="rmx vx" onclick={() => media.dropVideo(slot)} aria-label={sw('ed.photoRemove')}><X size={16} strokeWidth={2.6} /></button></span>
          <b>{x.status === 'ready' ? sw('ed.videoReady') : sw('ed.videoWork')}{#if x.duration} · {mmss(x.duration)}{/if}</b>
        {:else}
          <label class="vframe add" class:busy={media.vUp[slot] >= 0}><Clapperboard size={22} />
            {#if media.vUp[slot] >= 0}<i class="prog" style:width="{media.vUp[slot] * 100}%"></i>{/if}
            <input type="file" accept="video/*" aria-label={sw(slot === 'tall' ? 'ed.videoTall' : 'ed.videoWide')} onchange={(ev) => media.pickVideo(ev, slot)} disabled={media.vUp[slot] >= 0} /></label>
          <b>{media.vUp[slot] >= 0 ? sw('ed.videoUp', { n: Math.round(media.vUp[slot] * 100) }) : sw(slot === 'tall' ? 'ed.videoTall' : 'ed.videoWide')}</b>
        {/if}
        <i class="hint">{sw(slot === 'tall' ? 'ed.videoHint' : 'ed.videoWideHint')}</i>
      </div>
    {/each}
  </div>

{/if}
<input bind:this={photoIn} type="file" accept="image/*" onchange={media.pickPhoto} hidden />

<style>
  @keyframes pulse { 50% { opacity: 0.5; } }
  .btns { display: flex; gap: var(--s-2); }
  .hint { margin: 0 var(--s-4); font: 450 var(--fs-sub)/1.4 var(--font-text); font-style: normal; color: var(--text-3); }
  /* the cover's three formats, each at its own shape and all on one baseline */
  .fmts { display: flex; align-items: flex-end; justify-content: center; gap: var(--s-3); padding: var(--s-2) 0; }
  .fm { display: flex; flex-direction: column; align-items: center; gap: 6px; min-width: 0; }
  .fm:active .fr { transform: scale(0.96); }
  .fr { position: relative; display: block; overflow: hidden; border-radius: var(--r-s); background: var(--surface-2); box-shadow: var(--shadow-card), var(--card-rim); transition: transform var(--t-fast) var(--ease); }
  .f-feed .fr { width: 84px; aspect-ratio: 9 / 16; }
  .f-card .fr { width: 148px; aspect-ratio: 16 / 10; }
  .f-list .fr { width: 64px; aspect-ratio: 1; }
  .fm b { font: 600 var(--fs-sub)/1 var(--font-text); color: var(--text); }
  .fm i { font: 500 var(--fs-cap)/1 var(--font-text); font-style: normal; color: var(--text-3); }
  .fm i.set { color: var(--accent-text); }

  .slides { display: flex; flex-wrap: wrap; gap: var(--s-2); }
  .sl { position: relative; width: 58px; height: 58px; border-radius: var(--r-s); overflow: hidden; background: var(--fill); flex: none; }
  .sl img { width: 100%; height: 100%; object-fit: cover; }
  .sl.add input, .vframe input { position: absolute; inset: 0; opacity: 0; }
  .rmx { position: absolute; right: 3px; top: 3px; width: 22px; height: 22px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
    background: rgba(20, 22, 32, 0.6); color: var(--on-accent); }
  .rmx::after { content: ''; position: absolute; inset: -11px; } /* 44 to the finger */
  .sl.add { display: flex; align-items: center; justify-content: center; background: var(--accent-soft); color: var(--accent-text); }
  .sl.wait { animation: pulse 1.1s ease-in-out infinite; }
  .tp { display: flex; align-items: center; justify-content: center; color: var(--on-accent); animation: dot 420ms cubic-bezier(.2, 1.4, .4, 1) backwards; }
  @keyframes dot { from { transform: scale(0.3); opacity: 0; } }
  .vslots { display: grid; grid-template-columns: 1fr 1.6fr; gap: 10px; align-items: end; }
  .vslot { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
  .vslot b { font: 600 var(--fs-sub)/1.2 var(--font-text); }
  .vslot .hint { margin: 0; line-height: 1.3; }
  .vframe { position: relative; overflow: hidden; display: flex; align-items: center; justify-content: center; border-radius: var(--r-m);
    background: var(--accent-soft); color: var(--accent-text); transition: transform var(--t-fast) var(--ease); }
  .tall .vframe { aspect-ratio: 9 / 14; }
  .wide .vframe { aspect-ratio: 16 / 10; }
  .vframe.add:active { transform: scale(0.97); }
  .vframe.busy { opacity: 0.7; }
  .vframe img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .prog { position: absolute; left: 0; bottom: 0; height: 4px; background: var(--accent); transition: width 300ms linear; }
  .vx { right: 6px; top: 6px; width: 28px; height: 28px; }
  .vx::after { inset: -8px; }
</style>
