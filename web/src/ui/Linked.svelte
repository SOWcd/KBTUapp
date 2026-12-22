<script lang="ts">
  // A text with its addresses tappable, opened by Telegram (a t.me link stays inside it); the parent's tap (a story's
  // next) doesn't fire.
  import { linked } from '../lib/social';
  import { openLink } from '../lib/tg';
  let { text, compact = false }: { text: string; compact?: boolean } = $props();
  const parts = $derived(linked(text));
  const go = (e: MouseEvent, url: string) => { e.preventDefault(); e.stopPropagation(); openLink(url); };
</script>

{#each parts as p, i (i)}{#if p.url}<a href={p.url} class:compact title={compact ? p.url : undefined} aria-label={compact ? p.url : undefined} onclick={(e) => go(e, p.url!)}>{compact && p.s.length > 48 ? p.s.slice(0, 47) + '\u2026' : p.s}</a>{:else}{p.s}{/if}{/each}

<style>
  a { color: var(--accent-text); text-decoration: none; overflow-wrap: anywhere; }
  /* Event prose keeps a long address on one line; its full destination stays available to assistive technology. */
  a.compact { display: inline-block; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; vertical-align: bottom; color: inherit; text-decoration: underline; }
</style>
