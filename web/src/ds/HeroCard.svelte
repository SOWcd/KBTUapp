<script lang="ts">
  import type { Snippet } from 'svelte';
  import Emoji from '../ui/Emoji.svelte';
  import Avatar from './Avatar.svelte';
  import Badge from './Badge.svelte';
  import Cover from './Cover.svelte';
  import Icon, { type IconName } from './Icon.svelte';

  // A Today card (DESIGN.md §10.8): the screen's one big thing. Three looks for the owner to pick from (lib/ux.ts):
  //   fit    no box at all: the poster stands whole on the page itself, as large as its room lets it, nothing cut and
  //          nothing over it; the words right under it on the page, in its ink, on the poster's left edge (the
  //          default). A wide poster (`shape` 1.2 and up) makes its card as short as it is
  //   bleed  the poster edge to edge; the words on a glass island over its foot
  //   stage  the poster whole on a plain surface in the page's theme, the words under it: no glass
  // No picture: the item's own colour, pale or deep with the theme, and its 3D mark standing large. The words: when, the title,
  // then a lockup under a hairline (whose it is, where, the one action). A badge at the top says what is mine.
  // The glass is paint over a picture blurred once (Cover's frost): no live backdrop filter in a list that scrolls.
  // `shape`: the poster's own width over its height: a wide poster's room takes that shape, so it stands with no empty
  // bands and the card ends under its words.
  // `long`: a person's words instead of a title (a forum post): a step smaller, up to four lines. A title too long
  // for two lines of the big type (a Kazakh one easily is) goes a step smaller too, on three.
  const LENGTHY = 40;
  let { src, thumb, shape, look = 'fit', position, lazy = false, emoji, color, badge, eyebrow, title, long = false, meta, sub, face, icon, onclick, onpointerdown, action }: {
    src?: string; thumb?: string; shape?: number; look?: 'fit' | 'bleed' | 'stage'; position?: string; lazy?: boolean; emoji?: string | null; color?: string; badge?: string; eyebrow?: string; title: string;
    long?: boolean; meta?: string; sub?: string; face?: { name: string; src?: string }; icon?: IconName;
    onclick?: (e: MouseEvent) => void; onpointerdown?: (e: PointerEvent) => void; action?: Snippet;
  } = $props();
  const wide = $derived(!!src && look === 'fit' && (shape ?? 0) >= 1.2);
</script>

<!-- a div, not an article: the forum's own posts are the articles, and a card repeats one's words -->
<div class="hc {look}" class:long class:lengthy={!long && title.length > LENGTHY} class:pic={!!src} class:wide class:shaped={!!src && !!shape && look === 'stage'} style:--shape={shape} data-theme={look === 'bleed' ? 'dark' : undefined} style:--c={color}>
  <div class="back" class:drawn={!src}>
    {#if src && look === 'bleed'}<Cover {src} alt="" ratio="fill" round="none" {position} {lazy} depth />{/if}
  </div>
  <button type="button" class="hit" aria-label={title} {onclick} {onpointerdown}></button>
  <div class="top">
    {#if src && look === 'fit'}<Cover {src} alt="" ratio="fill" round="none" {lazy} print />
    {:else if src && look === 'stage'}<Cover {src} alt="" ratio="fill" round="none" {lazy} whole depth />
    {:else if !src}<span class="mark"><Emoji name={emoji ?? 'sparkles_3d'} size={168} /></span>{/if}
    {#if badge && look !== 'fit'}<span class="flag"><Badge variant="on-media" label={badge} /></span>{/if}
  </div>
  <div class="words">
    {#if src && look === 'bleed'}<span class="lens"><Cover src={thumb ?? src} alt="" ratio="fill" round="none" position="bottom" {lazy} frost /></span>{/if}
    <!-- fit: what is mine stands beside the date, never on the poster -->
    {#if badge && look === 'fit'}<span class="row">{#if eyebrow}<span class="eye">{eyebrow}</span>{/if}<span class="tag"><Badge label={badge} /></span></span>
    {:else if eyebrow}<span class="eye">{eyebrow}</span>{/if}
    <span class="title">{title}</span>
    {#if meta || action}
      <div class="lock">
        {#if face}<Avatar name={face.name} src={face.src} size="s" />{:else if icon}<Icon name={icon} size="m" />{/if}
        <span class="who"><span class="meta">{meta}</span>{#if sub}<span class="sub">{sub}</span>{/if}</span>
        {#if action}<span class="action">{@render action()}</span>{/if}
      </div>
    {/if}
  </div>
</div>

<style>
  /* The words paint with the card, independent of its image. Art yields to them within half a screen. */
  .hc { position: relative; display: flex; flex-direction: column; width: 100%; aspect-ratio: var(--ratio-today); border-radius: var(--radius-lg);
    max-height: calc(var(--app-height) * 0.55); color: var(--color-on-media); transition: transform var(--dur-instant) var(--ease-standard); }
  .hc:has(.hit:active) { transform: scale(var(--press-scale-card)); }
  .back { position: absolute; inset: 0; overflow: hidden; border-radius: inherit; background: var(--color-surface-1); }
  .back::after { content: ''; position: absolute; inset: 0; border-radius: inherit; pointer-events: none; border: var(--hairline) solid var(--color-separator); }
  .drawn { background: var(--scrim-field), var(--c, var(--color-surface-2)); }
  /* the whole card is one button; the action sits above it */
  .hit { position: absolute; inset: 0; z-index: var(--z-sticky); border: 0; margin: 0; padding: 0; border-radius: inherit; background: transparent; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  .hit:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  /* the poster's room: what the words leave */
  .top { position: relative; flex: 1; min-height: 0; display: flex; pointer-events: none; }
  /* a poster of a known shape: the room inside its padding has the poster's shape at full width (it shrinks under the
     card's cap), the picture's frame reaches back over the padding so its own inset lands on that box */
  .shaped { aspect-ratio: auto; }
  .shaped .top { flex: 1 1 auto; box-sizing: content-box; padding: var(--space-3); aspect-ratio: var(--shape); }
  .shaped .top :global(.cover) { flex: 1; height: auto; margin: calc(-1 * var(--space-3)); }
  .flag { position: absolute; z-index: var(--z-base); top: var(--space-5); left: var(--space-5); display: flex; }
  /* the mark fills the room the words leave, so it never runs under them */
  .mark { position: relative; flex: 1; margin: var(--space-6) var(--space-8) var(--space-1); }
  .mark :global(.emoji) { position: absolute; inset: 0; width: 100%; height: 100%; }
  /* the words on glass: a plate lit from above, its nested radius. Under it the picture is frosted already (fit: the
     whole card's backdrop; bleed: the plate's own lens), dim enough for white words on a white poster */
  .words { position: relative; z-index: var(--z-island); display: flex; flex: none; flex-direction: column; gap: var(--space-1); min-width: 0; margin: 0 var(--space-2) var(--space-2);
    padding: var(--space-3) var(--space-4) var(--space-4); border-radius: var(--radius-md); pointer-events: none;
    background: var(--glass-plate-bg); border: var(--hairline) solid var(--glass-border); box-shadow: var(--glass-highlight); }
  /* the plate is its own layer over the card's button (taps fall through it; its action takes its own) */
  .lens { position: absolute; inset: 0; z-index: calc(var(--z-base) - 1); overflow: hidden; border-radius: inherit; }
  .lens::after { content: ''; position: absolute; inset: 0; background: var(--glass-plate-bg); } /* the plate's light, over its lens */
  /* fit: no plate, no scrim and no ground. The poster's room has the poster's shape and yields to the words; the
     words follow it. With no picture the room is the item's colour under the page's own veil */
  .fit { color: var(--color-text-1); }
  .fit .back { background: none; }
  .fit .back::after { content: none; }
  .fit .words { margin: 0; padding: var(--space-4) 0; border: 0; background: none; box-shadow: none; }
  .fit.pic .top { flex: 0 1 auto; aspect-ratio: var(--shape); }
  .fit .top :global(.cover) { flex: 1; height: auto; }
  .fit:not(.pic) .top { border-radius: var(--radius-lg); background: var(--tone-veil), var(--c, var(--color-surface-2)); }
  .wide { aspect-ratio: auto; }
  /* enlarged text: the badge goes under the date whole, never cut */
  .row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-1) var(--space-2); min-width: 0; }
  .row .eye { flex: none; max-width: 100%; margin-right: auto; }
  /* the badge is taller than the line: it hangs over it, so the words are as tall with it as without */
  .tag { display: flex; margin: calc(-1 * var(--space-0-5)) 0; }
  /* stage: no glass, the page's own surface and ink; a drawn card keeps its colour in the poster's room */
  .stage { color: var(--color-text-1); }
  .stage .words { margin: 0; background: none; border: 0; box-shadow: none; padding-top: var(--space-1); }
  .stage .drawn { background: var(--color-surface-1); }
  .stage:not(.pic) .top { margin: var(--space-3); border-radius: var(--radius-sm); background: var(--scrim-field), var(--c, var(--color-surface-2)); }
  .stage .eye, .stage .sub, .fit .eye, .fit .sub { color: var(--color-text-2); }
  .eye { font: var(--type-caption-strong); color: var(--color-on-media-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-variant-numeric: tabular-nums; }
  .title { font: var(--type-hero); letter-spacing: var(--tracking-display); text-wrap: balance; overflow-wrap: anywhere;
    display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .long .title { font: var(--type-title-2); text-wrap: pretty; -webkit-line-clamp: 4; line-clamp: 4; }
  .lengthy .title { font: var(--type-title-2); text-wrap: pretty; -webkit-line-clamp: 3; line-clamp: 3; }
  .lock { display: flex; align-items: center; gap: var(--space-3); min-height: var(--control-s); margin-top: var(--space-2); padding-top: var(--space-3);
    border-top: var(--hairline) solid var(--color-separator); }
  .who { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .meta, .sub { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .meta { font: var(--type-callout-strong); }
  .sub { font: var(--type-caption); color: var(--color-on-media-2); }
  .action { position: relative; z-index: var(--z-island); flex: none; display: inline-flex; pointer-events: auto; }
  /* the mark drifts a little against the swipe (the browser's own scroll timeline: no script, off under reduced motion) */
  @supports (animation-timeline: view()) {
    @media (prefers-reduced-motion: no-preference) {
      .mark { animation: drift linear both; animation-timeline: view(inline); }
    }
  }
  @keyframes drift { from { transform: translateX(var(--space-6)); } to { transform: translateX(calc(-1 * var(--space-6))); } }
</style>
