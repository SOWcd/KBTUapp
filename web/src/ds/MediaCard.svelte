<script lang="ts">
  import type { Snippet } from 'svelte';
  import Cover from './Cover.svelte';

  let { variant = 'wide', src, alt, title, meta, monogram, position, lazy = false, href, onclick, badges, action }: {
    variant?: 'hero' | 'wide' | 'compact'; src?: string; alt: string; title: string; meta?: string; monogram?: string; position?: string; lazy?: boolean;
    href?: string; onclick?: () => void; badges?: Snippet; action?: Snippet;
  } = $props();
</script>

<div class="card {variant}">
  {#if href}<a class="hit" {href} aria-label={title}></a>{:else}<button type="button" class="hit" aria-label={title} {onclick}></button>{/if}
  <Cover {src} {alt} ratio={variant} scrim="bottom" {monogram} {position} {lazy} />
  {#if badges}<div class="badges">{@render badges()}</div>{/if}
  {#if action}<div class="action">{@render action()}</div>{/if}
  <div class="text">
    <span class="title">{title}</span>
    {#if meta}<span class="meta">{meta}</span>{/if}
  </div>
</div>

<style>
  .card { position: relative; border-radius: var(--radius-lg); transition: transform var(--dur-instant) var(--ease-standard); }
  .card:has(.hit:active) { transform: scale(var(--press-scale-card)); }
  .compact { width: var(--card-compact-w); flex: none; }
  /* the whole card is one link; the save button sits above it */
  .hit { position: absolute; inset: 0; z-index: var(--z-sticky); border: 0; margin: 0; padding: 0; border-radius: inherit; background: transparent; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  .hit:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  .badges { position: absolute; top: var(--space-4); left: var(--space-4); display: flex; gap: var(--space-1); pointer-events: none; }
  .action { position: absolute; z-index: var(--z-island); right: var(--space-3); bottom: var(--space-3); color: var(--color-on-media); }
  .text { position: absolute; left: 0; right: 0; bottom: 0; display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-4); pointer-events: none; }
  .card:has(.action) .text { padding-right: calc(var(--space-4) + var(--control-s)); }
  .title { font: var(--type-title-2); letter-spacing: var(--tracking-title); color: var(--color-on-media); text-wrap: balance;
    display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .compact .title { font: var(--type-headline); letter-spacing: var(--tracking-body); }
  .compact .text { padding: var(--space-3); }
  .meta { font: var(--type-callout); color: var(--color-on-media-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-variant-numeric: tabular-nums; }
</style>
