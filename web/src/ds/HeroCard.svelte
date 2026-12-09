<script lang="ts">
  import type { Snippet } from 'svelte';
  import Cover from './Cover.svelte';

  // The Today screen's lead (DESIGN.md §10.8): one card, the picture on top with two lines over its foot (when, then
  // the title), and a solid foot under it for whose it is and the one action. The words on the picture stay inside
  // --scrim-today's dark half; everything else is on a solid surface. No picture: the same words on the surface.
  let { src, position, eyebrow, title, meta, monogram, onclick, onpointerdown, action }: {
    src?: string; position?: string; eyebrow?: string; title: string; meta?: string; monogram?: string;
    onclick?: (e: MouseEvent) => void; onpointerdown?: (e: PointerEvent) => void; action?: Snippet;
  } = $props();
</script>

<article class="hc" class:bare={!src}>
  <button type="button" class="hit" aria-label={title} {onclick} {onpointerdown}></button>
  <div class="pic">
    {#if src}<Cover {src} alt="" ratio="today" scrim="today" round="none" {monogram} {position} />{/if}
    <div class="words">
      {#if eyebrow}<span class="eye">{eyebrow}</span>{/if}
      <span class="title">{title}</span>
    </div>
  </div>
  {#if meta || action}
    <div class="foot">
      <span class="meta">{meta}</span>
      {#if action}<span class="action">{@render action()}</span>{/if}
    </div>
  {/if}
</article>

<style>
  .hc { position: relative; overflow: hidden; border-radius: var(--radius-lg); background: var(--color-surface-1);
    transition: transform var(--dur-instant) var(--ease-standard); }
  .hc::after { content: ''; position: absolute; inset: 0; border-radius: inherit; pointer-events: none; border: var(--hairline) solid var(--color-separator); }
  .hc:has(.hit:active) { transform: scale(var(--press-scale-card)); }
  /* the whole card is one button; the action sits above it */
  .hit { position: absolute; inset: 0; z-index: var(--z-sticky); border: 0; margin: 0; padding: 0; border-radius: inherit; background: transparent; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  .hit:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  .pic { position: relative; }
  .words { position: absolute; left: 0; right: 0; bottom: 0; display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-4); pointer-events: none; color: var(--color-on-media); }
  .eye { font: var(--type-caption-strong); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-variant-numeric: tabular-nums; }
  .eye::first-letter { text-transform: uppercase; }
  .title { font: var(--type-hero); letter-spacing: var(--tracking-display); text-wrap: balance; overflow-wrap: anywhere;
    display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .bare .words { position: static; padding-top: var(--space-5); color: var(--color-text-1); }
  .bare .eye { color: var(--color-text-2); }
  .bare .title { -webkit-line-clamp: 3; line-clamp: 3; }
  .foot { display: flex; align-items: center; gap: var(--space-3); min-height: var(--row-h); padding: var(--space-2) var(--space-3) var(--space-2) var(--space-4); }
  .bare .foot { border-top: var(--hairline) solid var(--color-separator); }
  .meta { flex: 1; min-width: 0; font: var(--type-callout); color: var(--color-text-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .action { position: relative; z-index: var(--z-island); flex: none; display: inline-flex; }
</style>
