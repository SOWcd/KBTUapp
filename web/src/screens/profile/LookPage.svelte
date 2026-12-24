<script lang="ts">
  // The badge's editor: Settings' first row opens it in place under my badge (Me), which stays in sight while this list
  // scrolls under it. One side at a time, by Me's switch under the card (`part`): the lanyards in their groups, or the
  // frames, each a grid with whole names. A tap puts it on the badge above at once as a draft (ui.look); Me's Save keeps
  // it, Back drops it.
  import Lock from '@lucide/svelte/icons/lock';
  import { onDestroy } from 'svelte';
  import { session } from '../../lib/state/session.svelte';
  import { ui } from '../../lib/state/ui.svelte';
  import { lookData } from '../../lib/state/looks.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { banded, clubLook, isArchived, lookVars, type Look } from '../../lib/awards';
  import { nextSower } from '../../ui/SowerArt.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Frame from '../../ui/Frame.svelte';
  import type { Archived } from '../../lib/api';
  // each lanyard's card art at the swatch's size, one small picture (tools/scene-rasters.mjs draws them from LanyardBand)
  const MINI = import.meta.glob('../../assets/lanyards/minis/*.webp', { eager: true, query: '?url', import: 'default' }) as Record<string, string>;

  let { part = 'skin' }: { part?: 'skin' | 'frame' } = $props();
  const me = $derived(session.me);
  const L = $derived(lookData());
  const frame = $derived(ui.look ? ui.look.frame : me?.frame ?? null);
  // my own photo under every frame: the choice is seen on my face before the tap (no seal, no birthday ring)
  const face = $derived(me ? { id: me.id, name: me.name, avatar: me.avatar } : null);
  onDestroy(() => { ui.tryOn = null; });

  const pickSkin = (id: number | 'sower' | Archived | null) => { if (ui.look) ui.look = { ...ui.look, skin: id }; };
  const pickFrame = (f: string | null) => { if (ui.look) ui.look = { ...ui.look, frame: f }; };
  const FRAMES = [null, 'flowers', 'space', 'hearts', 'sparkles', 'laurel', 'leaves', 'snow', 'notes', 'neon', 'blossom', 'gold'] as const;
</script>

{#if me && face}
  {#if part === 'skin'}
    <div class="side">
      <!-- each lanyard drawn small, as it hangs above (names alone said nothing): mine first, the rest under a lock -->
      {#each L.rows as [label, ks], r (label)}
        <h3 class="sub" class:first={r === 0}>{t(label)}</h3>
        <div class="grid" role="radiogroup" aria-label={t(label)}>
          {#each ks as k (k.id ?? 'kbtu')}
            <button class="ly {k.kind}" class:club={!!clubLook(k.kind as Look)} style={lookVars(k.kind as Look)} role="radio" aria-checked={L.worn === k.id} class:on={L.worn === k.id} class:locked={'locked' in k && k.locked} class:arc={isArchived(k.id)}
                    onclick={() => { haptic.select(); if ('locked' in k && k.locked) ui.tryOn = { id: k.id as number | Archived, name: k.name, school: L.kindOf(k) === 'school' }; else { ui.tryOn = null; if (k.id === 'sower' && L.worn === 'sower') nextSower(); /* worn already: its next look (ui/SowerArt) */ pickSkin(k.id); } }}>
              <span class="st"><i>{k.word}</i></span><span class="cl"></span>
              <!-- a scene for mine only: every club's full scene at once (20+) left the whole list unpainted on iPhones;
                   now a picture each (perf round 3), the locked ones keep their plain colours as before; the archive's
                   show theirs to everyone (seeing them is the point) -->
              <span class="cd">{#if banded(k.kind as Look) && (!('locked' in k && k.locked) || isArchived(k.id))}<img class="mini" src={MINI[`../../assets/lanyards/minis/${k.kind}.webp`]} alt="" loading="lazy" decoding="async" />{/if}<span class="ph"></span><span class="ln"></span><span class="ln s"></span><span class="hl"></span></span>
              {#if 'locked' in k && k.locked}<span class="lk"><Lock size={12} strokeWidth={2.4} /></span>{/if}
              <b>{k.name}</b>
            </button>
          {/each}
        </div>
      {/each}
    </div>
  {:else}
    <!-- a frame over the photo, apart from the lanyard: any frame with any lanyard; drawn here as on the card -->
    <div class="side">
      <div class="grid frames" role="radiogroup" aria-label={t('look.frame')}>
        {#each FRAMES as f (f ?? 'none')}
          <button class="fr" role="radio" aria-checked={frame === f} class:on={frame === f} onclick={() => { haptic.select(); pickFrame(f); }}>
            <span class="fp"><Avatar person={face} size={40} tappable={false} /><Frame id={f} /></span>
            <b>{t(f ? `look.frame.${f}` : 'look.frameNone')}</b>
          </button>
        {/each}
      </div>
    </div>
  {/if}
{/if}

<style>
  /* one side at a time; the new one comes up a little (transform and opacity only) */
  .side { isolation: isolate; animation: side var(--t-base) var(--ease) backwards; } /* a frame's own layer stays under the card's block (Me) */
  @keyframes side { from { opacity: 0; transform: translateY(8px); } }
  :global(html.lowfx) .side { animation: none; }
  .sub { margin: var(--s-5) 0 var(--s-2); font: var(--type-cap); color: var(--text-3); }
  .sub.first { margin-top: 0; }
  /* a grid, not a row cut off at the screen's side: everything is found by scrolling one way, under the card */
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(84px, 1fr)); gap: var(--s-2); }
  .grid.frames { grid-template-columns: repeat(auto-fill, minmax(72px, 1fr)); }
  /* a tile: plain surface; the picked one wears an ink ring and its name turns to full ink */
  .ly, .fr { position: relative; min-width: 0; display: flex; flex-direction: column; align-items: center; border-radius: var(--r-m); background: var(--surface); color: var(--text-2);
    box-shadow: inset 0 0 0 2px transparent; transition: box-shadow var(--t-fast), transform var(--t-fast) var(--ease); }
  .ly { padding: var(--s-2) 6px; }
  .fr { padding: 18px var(--s-1) var(--s-2); }
  .ly:active, .fr:active { transform: scale(0.95); }
  .ly.on, .fr.on { box-shadow: inset 0 0 0 2px var(--text); color: var(--text); }
  /* whole names on two lines, never "Big City Lig..." */
  .ly b, .fr b { max-width: 100%; font: 600 var(--fs-cap)/1.2 var(--font-text); text-align: center; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; }
  .ly b { margin-top: 7px; }
  .fr b { margin-top: 18px; } /* clear of the frame, drawn a quarter past the photo */
  /* my photo, the card's shape, the frame over it as the card draws it (ui/Frame) */
  .fp { position: relative; display: flex; }
  .fp :global(.av), .fp :global(.av img), .fp :global(.ini) { border-radius: var(--r-s); }
  /* the lanyards, small: strap, clip and card in each one's colours (Hero.svelte's, scaled down) */
  /* someone else's club: seen, not worn; a small lock on the card's corner */
  .ly.locked .st, .ly.locked .cl, .ly.locked .cd { opacity: 0.45; filter: saturate(0.4); }
  .ly.locked.arc .st, .ly.locked.arc .cl, .ly.locked.arc .cd { opacity: 1; filter: none; } /* the archive: seen in full, the lock says whose */
  .ly .lk { position: absolute; top: 6px; right: 6px; width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; background: var(--text); color: var(--bg); }
  .ly .st { width: 12px; height: 26px; display: flex; justify-content: center; overflow: hidden; background: linear-gradient(90deg, #1B36A0, #3B6BFF 50%, #1B36A0); }
  .ly .st i { writing-mode: vertical-rl; transform: rotate(180deg); font: 800 4.5px/12px var(--font-text); font-style: normal; letter-spacing: 0.2em; color: rgba(255, 255, 255, 0.85); white-space: nowrap; }
  .ly .cl { width: 18px; height: 7px; margin-bottom: -4px; z-index: 1; border-radius: 3px; background: linear-gradient(180deg, #F4F6FB, #9AA4B8); }
  .ly .cd { position: relative; width: 74px; height: 48px; padding: 9px 7px 6px; border-radius: 9px; display: grid; grid-template-columns: 16px 1fr; grid-template-rows: 6px 6px 1fr; gap: 3px 5px; overflow: hidden;
    background: radial-gradient(110% 90% at 0% 0%, rgba(124, 77, 255, 0.6), transparent 55%), linear-gradient(155deg, #2A4FD6, #121A3D 72%); }
  .ly .ph { grid-row: 1 / 3; width: 16px; height: 16px; border-radius: 5px; background: rgba(255, 255, 255, 0.85); }
  .ly .ln { height: 4px; border-radius: 2px; background: rgba(255, 255, 255, 0.85); }
  .ly .ln.s { width: 60%; opacity: 0.6; }
  .ly .hl { grid-column: 1 / 3; align-self: end; height: 7px; border-radius: 3px; background: linear-gradient(100deg, #FFA6DA, #B9A3FF, #86E3FF, #A6FFD6, #FFE69A); }
  .ly .ph { z-index: 1; }
  .ly .ln, .ly .hl { position: relative; z-index: 1; }
  /* the club's real card art, the profile's (LanyardBand wide) shrunk to the swatch, still and flat: its picture */
  .mini { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
  .ly.studex .st { background: linear-gradient(90deg, #A9271E, #CF3428 50%, #A9271E); }
  .ly.studex .hl { background: #fff; }
  .ly.cheer .st { background: linear-gradient(90deg, rgb(20, 22, 44), rgb(46, 50, 88) 50%, rgb(20, 22, 44)); }
  .ly.cheer .hl { background: linear-gradient(100deg, rgb(196, 154, 64), rgb(236, 204, 128), rgb(190, 148, 60)); }
  .ly.knights .st { background: linear-gradient(90deg, #163E7C, #2F6BD0 50%, #163E7C); }
  .ly.knights .hl { background: linear-gradient(90deg, #1C4C94, #2F6BD0); box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.35); }
  .ly.moments .st { background: linear-gradient(90deg, #7A321F, #B5603F 50%, #7A321F); }
  .ly.moments .st i { color: #F4D9BE; }
  .ly.moments .hl { background: linear-gradient(100deg, #F2DEC8, #E3A985, #C9C391); }
  .ly.faces .st { background: linear-gradient(90deg, rgba(0, 0, 0, 0.3), transparent 35% 65%, rgba(0, 0, 0, 0.3)), linear-gradient(180deg, #6E7BFF, #C04BFF 55%, #FF4F9A); } /* shaded round like the others */
  .ly.faces .hl { background: linear-gradient(100deg, #6E7BFF, #C04BFF, #FF4F9A, #FFA43D); }
  /* SOWER: black, a white stitch, a throw of white grains (ui/SowerArt) */
  .ly.sower .st { background: linear-gradient(rgb(140, 140, 142), rgb(140, 140, 142)) 1.5px 0 / 1px 100% no-repeat, linear-gradient(90deg, rgb(17, 17, 17), rgb(29, 29, 31) 50%, rgb(12, 12, 12)); }
  .ly.sower .st i { color: rgb(161, 161, 166); }
  .ly.sower .cl { background: linear-gradient(180deg, rgb(58, 58, 60), rgb(28, 28, 30)); }
  .ly.sower .cd { background: radial-gradient(120% 100% at 88% 0%, rgb(32, 32, 34), transparent 58%), rgb(5, 5, 6); box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.09); }
  .ly.sower .cd::before { content: ''; position: absolute; inset: 0; background: white; -webkit-mask: url('../../assets/sower/near.svg') 100% 0 / 220% 220% no-repeat; mask: url('../../assets/sower/near.svg') 100% 0 / 220% 220% no-repeat; } /* its corner, large enough to see */
  .ly.sower .ph { background: rgb(44, 44, 46); box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.14); }
  .ly.sower .hl { background: rgba(255, 255, 255, 0.1); box-shadow: inset 0 0 0 0.5px rgba(255, 255, 255, 0.14); }
  .ly.locked .cd { background: linear-gradient(135deg, var(--c1, rgb(58, 66, 110)), var(--c2, rgb(22, 26, 48))); }
  .ly.club .st { background: linear-gradient(90deg, var(--s1), var(--s2) 50%, var(--s1)); }
  .ly.club .st i { color: var(--s3); font-size: calc(var(--sf) * 0.6); font-weight: var(--sfw); letter-spacing: var(--sl); line-height: calc(var(--slh) * 0.6); white-space: pre; text-align: center; }
  .ly.club .hl { background: linear-gradient(100deg, var(--h1), var(--h2)); }
</style>
